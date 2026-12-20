"""Printable shipping label PDF generator supporting A4 and 4x6 Thermal formats with Code128 barcode & QR."""
from __future__ import annotations

import io
from typing import Any, Dict, List

import qrcode
from reportlab.graphics.barcode import code128
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import (
    Image as RLImage,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)


THERMAL_4X6 = (288.0, 432.0)  # 4 in x 6 in at 72 dpi


def _mask_phone(phone: str) -> str:
    raw = str(phone or "").strip()
    if len(raw) <= 4:
        return raw
    return f"{'*' * max(4, len(raw) - 4)}{raw[-4:]}"


def _build_label_flowables(parcel_data: dict, page_width: float, compact: bool = False) -> List[Any]:
    styles = getSampleStyleSheet()
    regular_style = ParagraphStyle(
        "LabelRegular",
        parent=styles["Normal"],
        fontSize=8 if compact else 10,
        leading=10 if compact else 13,
    )
    heading_style = ParagraphStyle(
        "LabelHeading",
        parent=styles["Heading1"],
        fontSize=12 if compact else 16,
        leading=14 if compact else 19,
        textColor=colors.HexColor("#030407"),
    )

    usable_w = max(220.0, page_width - (24.0 if compact else 72.0))
    elements: List[Any] = []

    service_type = str(parcel_data.get("service_type", "STANDARD"))
    is_fragile = bool(parcel_data.get("is_fragile", False))
    is_cod = bool(parcel_data.get("is_cod", False))
    cod_amt = parcel_data.get("cod_amount", 0) or 0
    origin_branch = parcel_data.get("origin_branch_code") or parcel_data.get("sender_city", "ORG")
    dest_branch = parcel_data.get("dest_branch_code") or parcel_data.get("receiver_city", "DST")

    flags = []
    if is_fragile:
        flags.append("FRAGILE")
    if is_cod:
        flags.append(f"COD INR {cod_amt}")
    flag_line = " · ".join(flags) if flags else "PREPAID"

    header_data = [
        [
            Paragraph(
                f"<b>LOGIFLOWS GLOBAL LIMITED</b><br/><font size={'7' if compact else '9'}>Origin: {origin_branch} -> Dest: {dest_branch}</font>",
                regular_style,
            ),
            Paragraph(
                f"<b>{service_type}</b><br/><font size={'7' if compact else '8'}>{flag_line}</font>",
                ParagraphStyle("HRight", parent=regular_style, alignment=2),
            ),
        ]
    ]
    header_table = Table(header_data, colWidths=[usable_w * 0.60, usable_w * 0.40])
    header_table.setStyle(
        TableStyle(
            [
                ("LINEBELOW", (0, 0), (-1, -1), 1.5, colors.HexColor("#030407")),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    elements.append(header_table)
    elements.append(Spacer(1, 6 if compact else 12))

    tracking_no = str(parcel_data.get("tracking_number", "LF-0000-000000"))
    trk_table = Table(
        [[Paragraph(f"TRACKING #: <b>{tracking_no}</b>", ParagraphStyle("Trk", parent=heading_style, alignment=1))]],
        colWidths=[usable_w],
    )
    trk_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f1f5f9")),
                ("BOX", (0, 0), (-1, -1), 1, colors.HexColor("#cbd5e1")),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("TOPPADDING", (0, 0), (-1, -1), 5 if compact else 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5 if compact else 8),
            ]
        )
    )
    elements.append(trk_table)
    elements.append(Spacer(1, 6 if compact else 10))

    # Linear Code128 Barcode (encodes tracking number cleanly without secrets)
    barcode_obj = code128.Code128(
        tracking_no,
        barWidth=0.95 if compact else 1.25,
        barHeight=26 if compact else 36,
        humanReadable=False,
    )
    barcode_tbl = Table([[barcode_obj]], colWidths=[usable_w])
    barcode_tbl.setStyle(
        TableStyle(
            [
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("TOPPADDING", (0, 0), (-1, -1), 2),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
            ]
        )
    )
    elements.append(barcode_tbl)
    elements.append(Spacer(1, 6 if compact else 10))

    sender_phone = _mask_phone(parcel_data.get("sender_phone", ""))
    receiver_phone = _mask_phone(parcel_data.get("receiver_phone", ""))
    sender_text = (
        f"<b>FROM:</b><br/>"
        f"{parcel_data.get('sender_name', '')}<br/>"
        f"{parcel_data.get('sender_address', '')}<br/>"
        f"{parcel_data.get('sender_city', '')}, {parcel_data.get('sender_state', '')} - {parcel_data.get('sender_pincode', '')}<br/>"
        f"Tel: {sender_phone}"
    )
    receiver_text = (
        f"<b>SHIP TO:</b><br/>"
        f"<b>{parcel_data.get('receiver_name', '')}</b><br/>"
        f"{parcel_data.get('receiver_address', '')}<br/>"
        f"<b>{parcel_data.get('receiver_city', '')}, {parcel_data.get('receiver_state', '')} - {parcel_data.get('receiver_pincode', '')}</b><br/>"
        f"Tel: {receiver_phone}"
    )

    addr_table = Table(
        [[Paragraph(sender_text, regular_style), Paragraph(receiver_text, regular_style)]],
        colWidths=[usable_w * 0.48, usable_w * 0.52],
    )
    addr_table.setStyle(
        TableStyle(
            [
                ("BOX", (0, 0), (-1, -1), 1, colors.HexColor("#94a3b8")),
                ("INNERGRID", (0, 0), (-1, -1), 1, colors.HexColor("#cbd5e1")),
                ("TOPPADDING", (0, 0), (-1, -1), 6 if compact else 9),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6 if compact else 9),
                ("LEFTPADDING", (0, 0), (-1, -1), 6 if compact else 9),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6 if compact else 9),
            ]
        )
    )
    elements.append(addr_table)
    elements.append(Spacer(1, 6 if compact else 12))

    # QR Code (contains non-secret parcel verification token / tracking identifier only)
    qr = qrcode.QRCode(box_size=3 if compact else 4, border=1)
    qr.add_data(str(parcel_data.get("qr_public_payload") or tracking_no))
    qr.make(fit=True)
    qr_img = qr.make_image(fill_color="black", back_color="white")
    qr_io = io.BytesIO()
    qr_img.save(qr_io, format="PNG")
    qr_io.seek(0)
    qr_dim = 78 if compact else 112
    rl_qr = RLImage(qr_io, width=qr_dim, height=qr_dim)

    handling = parcel_data.get("handling_instructions") or ("FRAGILE - HANDLE CAREFULLY" if is_fragile else "Standard Courier Handling")
    metrics_text = (
        f"<b>PARCEL DETAILS</b><br/>"
        f"Wt: {parcel_data.get('weight_kg', 0)} kg (Vol: {parcel_data.get('volumetric_weight_kg', 0)} kg)<br/>"
        f"Dim: {parcel_data.get('length_cm', 0)}x{parcel_data.get('width_cm', 0)}x{parcel_data.get('height_cm', 0)} cm<br/>"
        f"Pay: <b>{parcel_data.get('payment_status', 'PAID')}</b> | {flag_line}<br/>"
        f"Handling: {handling}<br/>"
        f"Date: {str(parcel_data.get('booking_date', ''))[:10]}"
    )

    qr_col_w = qr_dim + 12
    bottom_table = Table(
        [[rl_qr, Paragraph(metrics_text, regular_style)]],
        colWidths=[qr_col_w, usable_w - qr_col_w],
    )
    bottom_table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("BOX", (0, 0), (-1, -1), 1, colors.HexColor("#94a3b8")),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    elements.append(bottom_table)
    return elements


def generate_shipping_label_pdf(parcel_data: dict, label_format: str = "a4") -> bytes:
    """Generates printable shipping label PDF in A4, 4x6 Thermal, or Letter layout with Code128 + QR."""
    fmt = (label_format or "a4").strip().lower()
    if fmt == "thermal":
        pagesize = THERMAL_4X6
        margin = 12
        compact = True
    elif fmt == "letter":
        pagesize = letter
        margin = 36
        compact = False
    else:
        pagesize = A4
        margin = 36
        compact = False

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=pagesize,
        rightMargin=margin,
        leftMargin=margin,
        topMargin=margin,
        bottomMargin=margin,
    )
    elements = _build_label_flowables(parcel_data, pagesize[0], compact=compact)
    doc.build(elements)
    buffer.seek(0)
    return buffer.getvalue()


def generate_bulk_shipping_labels_pdf(parcels_data: List[dict], label_format: str = "a4") -> bytes:
    """Generates a single multi-page PDF containing labels for multiple parcels."""
    fmt = (label_format or "a4").strip().lower()
    pagesize = THERMAL_4X6 if fmt == "thermal" else (letter if fmt == "letter" else A4)
    margin = 12 if fmt == "thermal" else 36
    compact = fmt == "thermal"

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=pagesize,
        rightMargin=margin,
        leftMargin=margin,
        topMargin=margin,
        bottomMargin=margin,
    )
    elements: List[Any] = []
    for idx, pdata in enumerate(parcels_data):
        if idx > 0:
            elements.append(PageBreak())
        elements.extend(_build_label_flowables(pdata, pagesize[0], compact=compact))
    if not elements:
        elements.append(Paragraph("No parcels provided for label generation.", getSampleStyleSheet()["Normal"]))
    doc.build(elements)
    buffer.seek(0)
    return buffer.getvalue()
