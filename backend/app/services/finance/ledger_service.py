"""Append-only double-entry accounting ledger enforcing debit == credit balance & reversal-only corrections."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
import secrets
from typing import Dict, List, Optional, Tuple
from fastapi import HTTPException, status
from sqlalchemy import case, func
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.finance import (
    CashCollection,
    CODCollection,
    Expense,
    JournalEntry,
    JournalLine,
    LedgerAccount,
    Payment,
    Refund,
)
from app.models.parcel import Parcel
from app.models.user import User


STANDARD_ACCOUNTS: List[Tuple[str, str, str]] = [
    ("1010", "Cash Clearing & Branch Drawer", "ASSET"),
    ("1020", "Payment Gateway Receivable", "ASSET"),
    ("1030", "Corporate Credit Receivable", "ASSET"),
    ("2100", "GST Tax Payable", "LIABILITY"),
    ("2200", "Customer Refund Payable", "LIABILITY"),
    ("2300", "Merchant COD Liabilities", "LIABILITY"),
    ("2400", "Partner Settlement Payable", "LIABILITY"),
    ("4010", "Courier Shipping Revenue", "REVENUE"),
    ("4020", "Platform Fee Revenue", "REVENUE"),
    ("5010", "Delivery Operating Expenses", "EXPENSE"),
    ("5020", "Discounts & Credit Notes", "EXPENSE"),
]


def _q2(val: object) -> Decimal:
    return Decimal(str(val)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class LedgerService:
    """Append-only double-entry ledger engine; mutating posted entries is forbidden."""

    @staticmethod
    def ensure_org_accounts(db: Session, organization_id: int) -> Dict[str, LedgerAccount]:
        existing = (
            db.query(LedgerAccount)
            .filter(LedgerAccount.organization_id == organization_id)
            .all()
        )
        by_code = {acct.account_code: acct for acct in existing}
        created = False
        for code, name, acct_type in STANDARD_ACCOUNTS:
            if code not in by_code:
                acct = LedgerAccount(
                    organization_id=organization_id,
                    account_code=code,
                    account_name=name,
                    account_type=acct_type,
                    currency=settings.DEFAULT_CURRENCY,
                    is_system=True,
                    is_active=True,
                )
                db.add(acct)
                by_code[code] = acct
                created = True
        if created:
            db.flush()
        return by_code

    @staticmethod
    def post_journal_entry(
        db: Session,
        *,
        organization_id: int,
        reference_type: str,
        reference_id: str,
        description: str,
        lines: List[Tuple[str, str, Decimal, str]],
        parcel_id: Optional[int] = None,
        actor: Optional[User] = None,
        idempotency_key: Optional[str] = None,
        is_demo: bool = False,
        reversed_entry_id: Optional[int] = None,
    ) -> JournalEntry:
        """
        Persist an immutable balanced double-entry journal.
        Each item in `lines`: (account_code, 'DEBIT'|'CREDIT', Decimal amount, memo)
        """
        if idempotency_key:
            existing = db.query(JournalEntry).filter(JournalEntry.idempotency_key == idempotency_key).first()
            if existing:
                return existing

        if len(lines) < 2:
            raise HTTPException(status_code=400, detail="Double-entry journal requires at least two lines.")

        debits = Decimal("0.00")
        credits = Decimal("0.00")
        normalized_lines: List[Tuple[str, str, Decimal, str]] = []
        for code, ltype, amt, memo in lines:
            q_amt = _q2(amt)
            if q_amt < Decimal("0.00"):
                raise HTTPException(status_code=400, detail="Journal line amount cannot be negative.")
            if q_amt == Decimal("0.00"):
                continue
            upper_type = ltype.strip().upper()
            if upper_type not in {"DEBIT", "CREDIT"}:
                raise HTTPException(status_code=400, detail=f"Invalid journal line type '{ltype}'.")
            if upper_type == "DEBIT":
                debits += q_amt
            else:
                credits += q_amt
            normalized_lines.append((code, upper_type, q_amt, memo))

        if _q2(debits) != _q2(credits) or debits <= Decimal("0.00"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unbalanced journal entry rejected: debits ({debits}) != credits ({credits}).",
            )

        accounts = LedgerService.ensure_org_accounts(db, organization_id)
        entry_no = f"JE-{datetime.now(timezone.utc).strftime('%Y%m%d')}-{secrets.randbelow(900000) + 100000}"
        entry = JournalEntry(
            entry_number=entry_no,
            organization_id=organization_id,
            reference_type=reference_type,
            reference_id=str(reference_id),
            parcel_id=parcel_id,
            description=description[:500],
            entry_status="POSTED",
            reversed_entry_id=reversed_entry_id,
            idempotency_key=idempotency_key,
            posted_by_id=actor.id if actor else None,
            is_demo=is_demo,
        )
        db.add(entry)
        db.flush()

        for code, ltype, q_amt, memo in normalized_lines:
            acct = accounts.get(code)
            if not acct:
                raise HTTPException(status_code=400, detail=f"Unknown ledger account code '{code}'.")
            db.add(
                JournalLine(
                    journal_entry_id=entry.id,
                    account_id=acct.id,
                    line_type=ltype,
                    amount=q_amt,
                    currency=settings.DEFAULT_CURRENCY,
                    memo=memo[:255],
                )
            )
        db.flush()
        return entry

    @staticmethod
    def _split_shipping_and_tax(parcel: Parcel, total: Decimal) -> Tuple[Decimal, Decimal]:
        tax = _q2(parcel.tax_amount)
        if tax > total:
            tax = Decimal("0.00")
        net_rev = _q2(total - tax)
        return net_rev, tax

    @staticmethod
    def post_payment_capture(
        db: Session,
        *,
        payment: Payment,
        parcel: Parcel,
        actor: Optional[User] = None,
    ) -> JournalEntry:
        total = _q2(payment.captured_amount)
        net_rev, tax = LedgerService._split_shipping_and_tax(parcel, total)
        asset_acct = "1030" if payment.provider == "CORPORATE_CREDIT" else ("1010" if payment.provider == "CASH" else "1020")
        lines = [
            (asset_acct, "DEBIT", total, f"Payment {payment.payment_ref} captured for {parcel.tracking_number}"),
            ("4010", "CREDIT", net_rev, f"Shipping revenue {parcel.tracking_number}"),
        ]
        if tax > Decimal("0.00"):
            lines.append(("2100", "CREDIT", tax, f"GST output tax {parcel.tracking_number}"))
        return LedgerService.post_journal_entry(
            db,
            organization_id=payment.organization_id,
            reference_type="PAYMENT_CAPTURE",
            reference_id=payment.payment_ref,
            parcel_id=parcel.id,
            description=f"Captured payment {payment.payment_ref} via {payment.provider}",
            lines=lines,
            actor=actor,
            idempotency_key=f"je_payment_capture:{payment.id}",
            is_demo=bool(payment.is_demo),
        )

    @staticmethod
    def post_cash_shipping_collection(
        db: Session,
        *,
        collection: CashCollection,
        parcel: Parcel,
        actor: Optional[User] = None,
    ) -> JournalEntry:
        total = _q2(collection.collected_shipping_amount)
        net_rev, tax = LedgerService._split_shipping_and_tax(parcel, total)
        lines = [
            ("1010", "DEBIT", total, f"Cash shipping collection {collection.receipt_number}"),
            ("4010", "CREDIT", net_rev, f"Shipping revenue {parcel.tracking_number}"),
        ]
        if tax > Decimal("0.00"):
            lines.append(("2100", "CREDIT", tax, f"GST tax {parcel.tracking_number}"))
        return LedgerService.post_journal_entry(
            db,
            organization_id=collection.organization_id,
            reference_type="CASH_COLLECTION",
            reference_id=collection.collection_ref,
            parcel_id=parcel.id,
            description=f"Shipping cash collected at {collection.collection_stage} for {parcel.tracking_number}",
            lines=lines,
            actor=actor,
            idempotency_key=f"je_cash_collection:{collection.id}",
            is_demo=bool(collection.is_demo),
        )

    @staticmethod
    def post_cod_collection(
        db: Session,
        *,
        cod_rec: CODCollection,
        parcel: Parcel,
        actor: Optional[User] = None,
    ) -> JournalEntry:
        """Record merchant COD liability cleanly separated from courier shipping revenue."""
        cod_amt = _q2(cod_rec.collected_merchant_cod_amount)
        ship_amt = _q2(cod_rec.collected_shipping_amount)
        total = _q2(cod_amt + ship_amt)
        lines: List[Tuple[str, str, Decimal, str]] = [
            ("1010", "DEBIT", total, f"COD handover receipt {cod_rec.receipt_number}"),
            ("2300", "CREDIT", cod_amt, f"Merchant COD payable liability {parcel.tracking_number}"),
        ]
        if ship_amt > Decimal("0.00"):
            net_rev, tax = LedgerService._split_shipping_and_tax(parcel, ship_amt)
            lines.append(("4010", "CREDIT", net_rev, f"Shipping fee collected on delivery {parcel.tracking_number}"))
            if tax > Decimal("0.00"):
                lines.append(("2100", "CREDIT", tax, f"GST tax {parcel.tracking_number}"))
        return LedgerService.post_journal_entry(
            db,
            organization_id=cod_rec.organization_id,
            reference_type="COD_COLLECTION",
            reference_id=cod_rec.cod_ref,
            parcel_id=parcel.id,
            description=f"COD collected for {parcel.tracking_number} (Merchant COD isolated in 2300)",
            lines=lines,
            actor=actor,
            idempotency_key=f"je_cod_collection:{cod_rec.id}",
            is_demo=bool(cod_rec.is_demo),
        )

    @staticmethod
    def post_refund_completion(
        db: Session,
        *,
        refund: Refund,
        payment: Payment,
        parcel: Parcel,
        actor: Optional[User] = None,
    ) -> JournalEntry:
        amt = _q2(refund.approved_amount or refund.requested_amount)
        full_total = _q2(parcel.total_charge) if _q2(parcel.total_charge) > Decimal("0.00") else amt
        ratio = amt / full_total if full_total > Decimal("0.00") else Decimal("1.00")
        tax_portion = _q2(_q2(parcel.tax_amount) * ratio)
        if tax_portion > amt:
            tax_portion = Decimal("0.00")
        rev_portion = _q2(amt - tax_portion)
        asset_acct = "1030" if payment.provider == "CORPORATE_CREDIT" else ("1010" if payment.provider == "CASH" else "1020")

        lines: List[Tuple[str, str, Decimal, str]] = [
            ("4010", "DEBIT", rev_portion, f"Refund reversal revenue {refund.refund_ref}"),
        ]
        if tax_portion > Decimal("0.00"):
            lines.append(("2100", "DEBIT", tax_portion, f"GST reversal {refund.refund_ref}"))
        lines.append((asset_acct, "CREDIT", amt, f"Refund payout {refund.refund_ref}"))

        return LedgerService.post_journal_entry(
            db,
            organization_id=refund.organization_id,
            reference_type="REFUND_COMPLETION",
            reference_id=refund.refund_ref,
            parcel_id=parcel.id,
            description=f"Refund completed for {parcel.tracking_number} ({refund.refund_ref})",
            lines=lines,
            actor=actor,
            idempotency_key=f"je_refund_complete:{refund.id}",
            is_demo=bool(refund.is_demo),
        )

    @staticmethod
    def post_expense_approval(
        db: Session,
        *,
        expense: Expense,
        actor: Optional[User] = None,
    ) -> JournalEntry:
        total = _q2(expense.total_amount)
        return LedgerService.post_journal_entry(
            db,
            organization_id=expense.organization_id,
            reference_type="OPERATING_EXPENSE",
            reference_id=expense.expense_ref,
            parcel_id=expense.parcel_id,
            description=f"Approved expense {expense.category}: {expense.description}",
            lines=[
                ("5010", "DEBIT", total, f"{expense.category} ({expense.expense_ref})"),
                ("1010", "CREDIT", total, f"Expense disbursement {expense.expense_ref}"),
            ],
            actor=actor,
            idempotency_key=f"je_expense:{expense.id}",
            is_demo=bool(expense.is_demo),
        )

    @staticmethod
    def reverse_journal_entry(
        db: Session,
        *,
        entry_id: int,
        reason: str,
        actor: Optional[User] = None,
    ) -> JournalEntry:
        orig = db.query(JournalEntry).filter(JournalEntry.id == entry_id).first()
        if not orig:
            raise HTTPException(status_code=404, detail="Journal entry not found.")
        if orig.entry_status == "REVERSED":
            raise HTTPException(status_code=409, detail="Journal entry has already been reversed.")

        rev_lines: List[Tuple[str, str, Decimal, str]] = []
        for line in orig.lines:
            swapped = "CREDIT" if line.line_type == "DEBIT" else "DEBIT"
            rev_lines.append((line.account.account_code, swapped, _q2(line.amount), f"Reversal: {line.memo or ''}"))

        rev_entry = LedgerService.post_journal_entry(
            db,
            organization_id=orig.organization_id,
            reference_type="REVERSAL",
            reference_id=orig.entry_number,
            parcel_id=orig.parcel_id,
            description=f"Reversal of {orig.entry_number}: {reason}",
            lines=rev_lines,
            actor=actor,
            idempotency_key=f"je_reverse:{orig.id}",
            is_demo=bool(orig.is_demo),
            reversed_entry_id=orig.id,
        )
        orig.entry_status = "REVERSED"
        db.commit()
        db.refresh(rev_entry)
        return rev_entry

    @staticmethod
    def get_account_balances(db: Session, organization_id: Optional[int] = None) -> List[dict]:
        q = (
            db.query(
                LedgerAccount.organization_id,
                LedgerAccount.account_code,
                LedgerAccount.account_name,
                LedgerAccount.account_type,
                func.coalesce(
                    func.sum(
                        case((JournalLine.line_type == "DEBIT", JournalLine.amount), else_=Decimal("0.00"))
                    ),
                    Decimal("0.00"),
                ).label("total_debits"),
                func.coalesce(
                    func.sum(
                        case((JournalLine.line_type == "CREDIT", JournalLine.amount), else_=Decimal("0.00"))
                    ),
                    Decimal("0.00"),
                ).label("total_credits"),
            )
            .outerjoin(JournalLine, JournalLine.account_id == LedgerAccount.id)
        )
        if organization_id is not None:
            q = q.filter(LedgerAccount.organization_id == organization_id)
        rows = q.group_by(
            LedgerAccount.id,
            LedgerAccount.organization_id,
            LedgerAccount.account_code,
            LedgerAccount.account_name,
            LedgerAccount.account_type,
        ).order_by(LedgerAccount.organization_id.asc(), LedgerAccount.account_code.asc()).all()

        output = []
        for org_id, code, name, atype, debits, credits in rows:
            d = _q2(debits or 0)
            c = _q2(credits or 0)
            bal = (d - c) if atype in {"ASSET", "EXPENSE"} else (c - d)
            output.append(
                {
                    "organization_id": org_id,
                    "account_code": code,
                    "account_name": name,
                    "account_type": atype,
                    "total_debits": str(d),
                    "total_credits": str(c),
                    "balance": str(_q2(bal)),
                }
            )
        return output
