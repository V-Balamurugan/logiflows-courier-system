"""GST Tax Invoice, Bill of Supply, Credit Note & ReportLab PDF generation service."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from io import BytesIO
import secrets
from typing import Optional
from fastapi import HTTPException
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.ecosystem import Invoice
from app.models.finance import (
    CreditNote,
    InvoiceLineItem,
    Quotation,
    Refund,
    TaxConfiguration,
)
from app.models.organization import Organization
from app.models.parcel import Parcel
from app.models.user import User
from app.services.finance.tariff_service import TariffService
from app.services.outbox_service import OutboxService


def _q2(val: object) -> Decimal:
    return Decimal(str(val or "0.00")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _indian_fiscal_period(dt: datetime) -> str:
    yr = dt.year
    if dt.month >= 4:
        return f"{yr}-{str(yr + 1)[-2:]}"
    return f"{yr - 1}-{str(yr)[-2:]}"


class InvoiceService:
    """Manages unique tax invoices, GST breakdown, credit notes, and downloadable PDF documents."""

    @staticmethod
    def ensure_invoice_for_parcel(
        db: Session,
        *,
        parcel: Parcel,
        payment_method: Optional[str] = None,
        payment_reference: Optional[str] = None,
        paid: bool = False,
    ) -> Invoice:
        existing = db.query(Invoice).filter(Invoice.parcel_id == parcel.id).first()
        now = datetime.now(timezone.utc)
        if existing:
            if paid and existing.status != "PAID":
                existing.status = "PAID"
                existing.paid_at = parcel.paid_at or now
            if payment_method:
                existing.payment_method = payment_method
            if payment_reference:
                existing.payment_reference = payment_reference
            db.flush()
            return existing

        org_id = parcel.booking_organization_id or 1
        org = db.query(Organization).filter(Organization.id == org_id).first()
        tax_cfg: Optional[TaxConfiguration] = TariffService.get_active_tax_config(db, org_id)

        period = _indian_fiscal_period(now)
        org_code = (org.code if org and org.code else f"ORG{org_id}").upper()[:10]
        seq = db.query(Invoice).filter(Invoice.organization_id == org_id).count() + 1
        inv_num = f"INV-{org_code}-{period}-{seq:05d}"
        if db.query(Invoice.id).filter(Invoice.invoice_number == inv_num).first():
            inv_num = f"INV-{org_code}-{period}-{secrets.randbelow(90000) + 10000}"

        total = _q2(parcel.total_charge)
        tax = _q2(parcel.tax_amount)
        subtotal = _q2(total - tax)
        cgst = _q2(parcel.cgst_amount)
        sgst = _q2(parcel.sgst_amount)
        igst = _q2(parcel.igst_amount)
        if tax > Decimal("0.00") and (cgst + sgst + igst) == Decimal("0.00"):
            same_state = (parcel.sender_state or "").strip().lower() == (parcel.receiver_state or "").strip().lower()
            if same_state:
                cgst = _q2(tax / Decimal("2"))
                sgst = _q2(tax - cgst)
            else:
                igst = tax

        inv_type = "TAX_INVOICE" if (tax > Decimal("0.00") and (not tax_cfg or tax_cfg.gst_registered)) else "BILL_OF_SUPPLY"
        legal_name = (tax_cfg.legal_entity_name if tax_cfg else (org.name if org else "LogiFlows Global Limited"))
        legal_addr = (tax_cfg.legal_entity_address if tax_cfg else (org.address if org else "Tamil Nadu, India"))
        seller_gstin = tax_cfg.seller_gstin if tax_cfg else None
        hsn = tax_cfg.hsn_sac_code if tax_cfg else "996812"
        chargeable = Decimal(str(max(parcel.weight_kg, parcel.volumetric_weight_kg))).quantize(Decimal("0.001"))

        inv = Invoice(
            invoice_number=inv_num,
            organization_id=org_id,
            parcel_id=parcel.id,
            customer_id=parcel.customer_id,
            subtotal_inr=float(subtotal),
            tax_inr=float(tax),
            total_inr=float(total),
            payment_method=payment_method or parcel.payment_method,
            status="PAID" if paid else "ISSUED",
            issued_at=now,
            paid_at=parcel.paid_at or now if paid else None,
            is_demo=bool(parcel.is_demo),
            currency=settings.DEFAULT_CURRENCY,
            invoice_type=inv_type,
            accounting_period=period,
            quotation_id=parcel.quotation_id,
            legal_entity_name=legal_name,
            legal_entity_address=legal_addr,
            seller_gstin=seller_gstin,
            place_of_supply=parcel.receiver_state or "Tamil Nadu",
            chargeable_weight_kg=chargeable,
            taxable_subtotal=subtotal,
            cgst_amount=cgst,
            sgst_amount=sgst,
            igst_amount=igst,
            discount_amount=_q2(parcel.discount_amount),
            additional_charges=_q2(parcel.cod_service_fee),
            cod_amount=_q2(parcel.cod_amount) if parcel.is_cod else Decimal("0.00"),
            payment_reference=payment_reference or parcel.transaction_reference,
        )
        db.add(inv)
        db.flush()

        # Populate line items from quotation when present, otherwise parcel components
        quotation = db.query(Quotation).filter(Quotation.id == parcel.quotation_id).first() if parcel.quotation_id else None
        tax_ratio = (tax / subtotal) if subtotal > Decimal("0.00") else Decimal("0.00")
        if quotation and quotation.line_items:
            for item in sorted(quotation.line_items, key=lambda x: x.sort_order):
                amt = _q2(item.amount)
                item_tax = _q2(amt * tax_ratio)
                ic = _q2(item_tax / Decimal("2")) if igst == Decimal("0.00") else Decimal("0.00")
                isg = _q2(item_tax - ic) if igst == Decimal("0.00") else Decimal("0.00")
                iig = item_tax if igst > Decimal("0.00") else Decimal("0.00")
                db.add(
                    InvoiceLineItem(
                        invoice_id=inv.id,
                        item_code=item.item_code,
                        description=item.description,
                        hsn_sac_code=hsn,
                        quantity=item.quantity,
                        unit_price=amt,
                        taxable_amount=amt,
                        cgst_amount=ic,
                        sgst_amount=isg,
                        igst_amount=iig,
                        total_amount=_q2(amt + ic + isg + iig),
                        sort_order=item.sort_order,
                    )
                )
        else:
            db.add(
                InvoiceLineItem(
                    invoice_id=inv.id,
                    item_code="FREIGHT",
                    description=f"Courier Delivery Service ({parcel.service_type.value}) — {parcel.sender_city} to {parcel.receiver_city}",
                    hsn_sac_code=hsn,
                    quantity=Decimal("1.000"),
                    unit_price=subtotal,
                    taxable_amount=subtotal,
                    cgst_amount=cgst,
                    sgst_amount=sgst,
                    igst_amount=igst,
                    total_amount=total,
                    sort_order=1,
                )
            )

        OutboxService.enqueue(
            db,
            event_type="INVOICE_GENERATED",
            aggregate_type="INVOICE",
            aggregate_id=str(inv.id),
            organization_id=org_id,
            branch_id=parcel.origin_branch_id,
            target_user_id=parcel.customer_id,
            tracking_number=parcel.tracking_number,
            idempotency_key=f"invoice_generated:{inv.id}",
            payload={
                "invoice_number": inv.invoice_number,
                "invoice_type": inv_type,
                "total_inr": str(total),
                "status": inv.status,
            },
            enqueue_notification_job=True,
        )
        db.flush()
        return inv

    @staticmethod
    def create_credit_note_for_refund(
        db: Session,
        *,
        refund: Refund,
        invoice: Invoice,
        parcel: Parcel,
        actor: Optional[User] = None,
    ) -> CreditNote:
        existing = db.query(CreditNote).filter(CreditNote.refund_id == refund.id).first()
        if existing:
            return existing

        amt = _q2(refund.approved_amount or refund.requested_amount)
        prior_credited = sum(
            (_q2(cn.total_amount) for cn in db.query(CreditNote).filter(CreditNote.invoice_id == invoice.id).all()),
            Decimal("0.00"),
        )
        if _q2(prior_credited + amt) > _q2(invoice.total_inr) + Decimal("0.01"):
            raise HTTPException(status_code=409, detail="Credit notes cannot exceed total invoiced amount.")

        inv_total = _q2(invoice.total_inr)
        ratio = amt / inv_total if inv_total > Decimal("0.00") else Decimal("1.00")
        tax_amt = _q2(_q2(invoice.tax_inr) * ratio)
        sub_amt = _q2(amt - tax_amt)
        period = invoice.accounting_period or _indian_fiscal_period(datetime.now(timezone.utc))
        cn = CreditNote(
            credit_note_number=f"CN-{period}-{secrets.randbelow(900000) + 100000}",
            invoice_id=invoice.id,
            refund_id=refund.id,
            organization_id=invoice.organization_id,
            parcel_id=parcel.id,
            reason=refund.reason,
            currency=invoice.currency or settings.DEFAULT_CURRENCY,
            subtotal_amount=sub_amt,
            tax_amount=tax_amt,
            total_amount=amt,
            status="ISSUED",
            issued_by_id=actor.id if actor else None,
            is_demo=bool(invoice.is_demo),
        )
        db.add(cn)
        db.flush()
        refund.credit_note_id = cn.id
        return cn

    @staticmethod
    def generate_invoice_pdf_bytes(db: Session, invoice: Invoice, parcel: Optional[Parcel]) -> bytes:
        buf = BytesIO()
        doc = SimpleDocTemplate(buf, pagesize=A4, rightMargin=36, leftMargin=36, topMargin=36, bottomMargin=36)
        styles = getSampleStyleSheet()
        elements = []

        title = "TAX INVOICE" if invoice.invoice_type == "TAX_INVOICE" else "BILL OF SUPPLY"
        elements.append(Paragraph(f"<b>{invoice.legal_entity_name or 'LogiFlows Global Limited'}</b> — {title}", styles["Title"]))
        elements.append(Spacer(1, 6))
        elements.append(
            Paragraph(
                f"Invoice No: <b>{invoice.invoice_number}</b> &nbsp;|&nbsp; Status: <b>{invoice.status}</b> &nbsp;|&nbsp; "
                f"Period: {invoice.accounting_period or '-'}",
                styles["Normal"],
            )
        )
        elements.append(
            Paragraph(
                f"Seller Address: {invoice.legal_entity_address or 'Tamil Nadu, India'} &nbsp;|&nbsp; "
                f"GSTIN: {invoice.seller_gstin or 'Not Registered'}",
                styles["Normal"],
            )
        )
        if parcel:
            elements.append(
                Paragraph(
                    f"Tracking #: <b>{parcel.tracking_number}</b> &nbsp;|&nbsp; "
                    f"From: {parcel.sender_name} ({parcel.sender_city}) &rarr; To: {parcel.receiver_name} ({parcel.receiver_city})",
                    styles["Normal"],
                )
            )
        elements.append(Paragraph(f"Place of Supply: {invoice.place_of_supply or 'Tamil Nadu'} &nbsp;|&nbsp; Payment Ref: {invoice.payment_reference or '-'}", styles["Normal"]))
        elements.append(Spacer(1, 12))

        rows = [["Code", "Description", "HSN/SAC", "Taxable (INR)", "CGST", "SGST", "IGST", "Total (INR)"]]
        for li in sorted(invoice.line_items, key=lambda x: x.sort_order):
            rows.append(
                [
                    li.item_code,
                    li.description[:45],
                    li.hsn_sac_code,
                    f"{li.taxable_amount:.2f}",
                    f"{li.cgst_amount:.2f}",
                    f"{li.sgst_amount:.2f}",
                    f"{li.igst_amount:.2f}",
                    f"{li.total_amount:.2f}",
                ]
            )
        if len(rows) == 1:
            rows.append(
                [
                    "FREIGHT",
                    "Courier Delivery Charge",
                    "996812",
                    f"{invoice.subtotal_inr:.2f}",
                    f"{invoice.cgst_amount:.2f}",
                    f"{invoice.sgst_amount:.2f}",
                    f"{invoice.igst_amount:.2f}",
                    f"{invoice.total_inr:.2f}",
                ]
            )

        tbl = Table(rows, repeatRows=1)
        tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#030407")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 8),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                    ("ALIGN", (3, 1), (-1, -1), "RIGHT"),
                    ("PADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        elements.append(tbl)
        elements.append(Spacer(1, 12))
        elements.append(
            Paragraph(
                f"<b>Subtotal:</b> INR {invoice.subtotal_inr:.2f} &nbsp;|&nbsp; "
                f"<b>CGST:</b> INR {invoice.cgst_amount:.2f} &nbsp;|&nbsp; "
                f"<b>SGST:</b> INR {invoice.sgst_amount:.2f} &nbsp;|&nbsp; "
                f"<b>IGST:</b> INR {invoice.igst_amount:.2f} &nbsp;|&nbsp; "
                f"<b>Grand Total:</b> INR {invoice.total_inr:.2f}",
                styles["Normal"],
            )
        )
        if _q2(invoice.cod_amount) > Decimal("0.00"):
            elements.append(Spacer(1, 6))
            elements.append(
                Paragraph(
                    f"<i>Note: Merchant Cash-on-Delivery amount of INR {invoice.cod_amount:.2f} is collected separately on behalf of the shipper.</i>",
                    styles["Normal"],
                )
            )
        doc.build(elements)
        invoice.pdf_generated_at = datetime.now(timezone.utc)
        db.commit()
        return buf.getvalue()
