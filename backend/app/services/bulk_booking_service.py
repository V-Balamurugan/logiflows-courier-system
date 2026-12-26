"""Bulk parcel CSV/Excel booking service: template generation, row-by-row preview, and atomic per-row booking."""
from __future__ import annotations

import csv
from datetime import datetime, timezone
import io
import json
import secrets
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.branch import Branch
from app.models.enums import PaymentStatus, ServiceType, UserRole
from app.models.operations_extended import BulkBookingJob, BulkBookingRow
from app.models.parcel import Parcel
from app.models.user import User
from app.schemas.parcel import PROHIBITED_CARGO_KEYWORDS, ParcelCreate
from app.services.parcel_service import ParcelService
from app.services.pricing_service import PricingEngine
from app.services.regional_service import RegionalActivationService
from app.utils.pdf_label import generate_bulk_shipping_labels_pdf
from app.utils.xlsx_helper import read_xlsx_rows, write_xlsx_bytes


TEMPLATE_HEADERS: Tuple[str, ...] = (
    "external_ref",
    "origin_branch_code",
    "dest_branch_code",
    "sender_name",
    "sender_phone",
    "sender_address",
    "sender_city",
    "sender_state",
    "sender_pincode",
    "receiver_name",
    "receiver_phone",
    "receiver_address",
    "receiver_city",
    "receiver_state",
    "receiver_pincode",
    "weight_kg",
    "length_cm",
    "width_cm",
    "height_cm",
    "service_type",
    "parcel_category",
    "payment_method",
    "cod_amount",
    "is_fragile",
    "special_instructions",
)

TEMPLATE_SAMPLE_ROW: Tuple[Any, ...] = (
    "BULK-VNR-001",
    "EXP-SVK-BR01",
    "EXP-APK-BR01",
    "Karthik Raja",
    "+91-9842100111",
    "24 Kamarajar Road, Sivakasi",
    "Sivakasi",
    "Tamil Nadu",
    "626123",
    "Meenakshi Sundaram",
    "+91-9842100222",
    "18 Madurai Main Road, Aruppukkottai",
    "Aruppukkottai",
    "Tamil Nadu",
    "626101",
    2.5,
    25,
    20,
    15,
    "STANDARD",
    "DOCUMENTS",
    "ONLINE",
    0,
    "false",
    "Handle dry",
)


def _parse_bool(raw: Any) -> bool:
    return str(raw or "").strip().lower() in {"1", "true", "yes", "y"}


def _parse_float(raw: Any, field_name: str, default: Optional[float] = None) -> float:
    s = str(raw or "").strip()
    if not s:
        if default is not None:
            return default
        raise ValueError(f"{field_name} is required")
    val = float(s)
    if val < 0:
        raise ValueError(f"{field_name} must be non-negative")
    return val


class BulkBookingService:
    """Validates and executes bulk CSV / Excel parcel bookings safely."""

    MAX_ROWS = 200

    @staticmethod
    def build_template(fmt: str = "csv") -> Tuple[bytes, str, str]:
        f = (fmt or "csv").strip().lower()
        if f in {"xlsx", "excel"}:
            data = write_xlsx_bytes(TEMPLATE_HEADERS, [TEMPLATE_SAMPLE_ROW], sheet_name="BulkBookingTemplate")
            return (
                data,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                "logiflows_bulk_booking_template.xlsx",
            )
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(TEMPLATE_HEADERS)
        writer.writerow(TEMPLATE_SAMPLE_ROW)
        return buf.getvalue().encode("utf-8"), "text/csv; charset=utf-8", "logiflows_bulk_booking_template.csv"

    @staticmethod
    def parse_uploaded_file(file_name: str, raw_bytes: bytes) -> List[Dict[str, str]]:
        lower = (file_name or "").strip().lower()
        if lower.endswith(".xlsx"):
            rows = read_xlsx_rows(raw_bytes)
        else:
            text = raw_bytes.decode("utf-8-sig", errors="replace")
            reader = csv.DictReader(io.StringIO(text))
            rows = [
                {str(k or "").strip(): str(v or "").strip() for k, v in r.items() if k}
                for r in reader
                if any(str(v or "").strip() for v in r.values())
            ]
        if not rows:
            raise HTTPException(status_code=422, detail="Uploaded bulk file contains no parcel rows.")
        if len(rows) > BulkBookingService.MAX_ROWS:
            raise HTTPException(
                status_code=422,
                detail=f"Bulk upload exceeds limit of {BulkBookingService.MAX_ROWS} rows per batch.",
            )
        return rows

    @classmethod
    def _validate_and_quote_row(
        cls,
        db: Session,
        actor: User,
        raw: Dict[str, str],
        seen_refs: set,
        scoped_org_id: Optional[int],
    ) -> Tuple[Optional[ParcelCreate], float, List[str]]:
        errors: List[str] = []
        ext_ref = (raw.get("external_ref") or "").strip()
        if ext_ref:
            if ext_ref in seen_refs:
                errors.append(f"Duplicate external_ref '{ext_ref}' in file")
            seen_refs.add(ext_ref)

        orig_code = (raw.get("origin_branch_code") or "").strip()
        dest_code = (raw.get("dest_branch_code") or "").strip()
        orig_br = db.query(Branch).filter(Branch.branch_code == orig_code, Branch.is_active == True).first() if orig_code else None
        dest_br = db.query(Branch).filter(Branch.branch_code == dest_code, Branch.is_active == True).first() if dest_code else None
        if not orig_br:
            errors.append(f"Unknown or inactive origin_branch_code '{orig_code}'")
        if not dest_br:
            errors.append(f"Unknown or inactive dest_branch_code '{dest_code}'")
        if orig_br and dest_br and orig_br.organization_id != dest_br.organization_id:
            errors.append("Origin and destination branches must belong to the same courier organization")
        if orig_br and scoped_org_id and orig_br.organization_id != scoped_org_id:
            errors.append("Origin branch is outside authorized organization scope")

        for req_f in ("sender_name", "sender_phone", "sender_address", "sender_city", "sender_pincode", "receiver_name", "receiver_phone", "receiver_address", "receiver_city", "receiver_pincode"):
            if not (raw.get(req_f) or "").strip():
                errors.append(f"Missing required field '{req_f}'")

        text_blob = f"{raw.get('parcel_category', '')} {raw.get('special_instructions', '')}".lower()
        for kw in PROHIBITED_CARGO_KEYWORDS:
            if kw in text_blob:
                errors.append(f"Restricted/prohibited item keyword detected: '{kw}'")

        try:
            wt = _parse_float(raw.get("weight_kg"), "weight_kg")
            ln = _parse_float(raw.get("length_cm"), "length_cm", 20.0)
            wd = _parse_float(raw.get("width_cm"), "width_cm", 15.0)
            ht = _parse_float(raw.get("height_cm"), "height_cm", 10.0)
            cod_amt = _parse_float(raw.get("cod_amount"), "cod_amount", 0.0)
            if wt <= 0:
                errors.append("weight_kg must be > 0")
        except ValueError as ve:
            errors.append(str(ve))
            wt, ln, wd, ht, cod_amt = 1.0, 20.0, 15.0, 10.0, 0.0

        svc_raw = (raw.get("service_type") or "STANDARD").strip().upper()
        try:
            svc = ServiceType(svc_raw)
        except ValueError:
            errors.append(f"Invalid service_type '{svc_raw}'")
            svc = ServiceType.STANDARD

        pay_pref = (raw.get("payment_method") or "ONLINE").strip().upper()
        is_cod = pay_pref == "COD" or cod_amt > 0

        quoted_total = 0.0
        if not errors and orig_br and dest_br:
            try:
                RegionalActivationService.validate_shipment_serviceability(
                    db,
                    organization_id=orig_br.organization_id,
                    origin_branch=orig_br,
                    dest_branch=dest_br,
                    sender_lat=orig_br.latitude,
                    sender_lng=orig_br.longitude,
                    receiver_lat=dest_br.latitude,
                    receiver_lng=dest_br.longitude,
                    sender_district=orig_br.district or "Virudhunagar",
                    receiver_district=dest_br.district or "Virudhunagar",
                )
            except HTTPException as he:
                errors.append(str(he.detail))

            quote = PricingEngine.calculate_quote(wt, ln, wd, ht, svc)
            quoted_total = float(quote.total_charge)

        if errors or not orig_br or not dest_br:
            return None, quoted_total, errors

        payload = ParcelCreate(
            origin_branch_id=orig_br.id,
            dest_branch_id=dest_br.id,
            sender_name=raw["sender_name"].strip(),
            sender_phone=raw["sender_phone"].strip(),
            sender_address=raw["sender_address"].strip(),
            sender_city=raw["sender_city"].strip(),
            sender_state=(raw.get("sender_state") or "Tamil Nadu").strip(),
            sender_pincode=raw["sender_pincode"].strip(),
            receiver_name=raw["receiver_name"].strip(),
            receiver_phone=raw["receiver_phone"].strip(),
            receiver_address=raw["receiver_address"].strip(),
            receiver_city=raw["receiver_city"].strip(),
            receiver_state=(raw.get("receiver_state") or "Tamil Nadu").strip(),
            receiver_pincode=raw["receiver_pincode"].strip(),
            origin_latitude=orig_br.latitude,
            origin_longitude=orig_br.longitude,
            dest_latitude=dest_br.latitude,
            dest_longitude=dest_br.longitude,
            weight_kg=wt,
            length_cm=ln,
            width_cm=wd,
            height_cm=ht,
            service_type=svc,
            parcel_category=(raw.get("parcel_category") or "GENERAL").strip()[:50],
            payment_method_preference="COD" if is_cod else pay_pref,
            is_cod=is_cod,
            cod_amount=cod_amt if is_cod else 0.0,
            is_fragile=_parse_bool(raw.get("is_fragile")),
            special_instructions=(raw.get("special_instructions") or "").strip()[:500] or None,
        )
        return payload, quoted_total, []

    @classmethod
    def preview_bulk_upload(
        cls,
        db: Session,
        actor: User,
        *,
        file_name: str,
        raw_bytes: bytes,
        scoped_org_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        rows = cls.parse_uploaded_file(file_name, raw_bytes)
        first_br_org = db.query(Branch.organization_id).filter(Branch.is_active == True).order_by(Branch.id.asc()).first()
        eff_org = scoped_org_id or actor.organization_id or (first_br_org[0] if first_br_org else None)
        if not eff_org:
            raise HTTPException(status_code=422, detail="No active courier organization available for bulk import.")

        seen_refs: set = set()
        now = datetime.now(timezone.utc)
        job = BulkBookingJob(
            job_code=f"BULK-{now.strftime('%Y%m%d%H%M%S')}-{secrets.token_hex(3).upper()}",
            organization_id=int(eff_org),
            uploaded_by_id=actor.id,
            file_name=(file_name or "bulk_upload.csv")[:200],
            status="PREVIEWED",
            total_rows=len(rows),
            valid_rows=0,
            created_count=0,
            failed_count=0,
        )
        db.add(job)
        db.flush()

        valid_cnt = 0
        failed_cnt = 0
        preview_rows: List[Dict[str, Any]] = []
        for idx, raw in enumerate(rows, start=1):
            payload, quoted_total, errs = cls._validate_and_quote_row(db, actor, raw, seen_refs, scoped_org_id)
            row_status = "VALID" if not errs and payload is not None else "INVALID"
            if row_status == "VALID":
                valid_cnt += 1
            else:
                failed_cnt += 1
            row_rec = BulkBookingRow(
                job_id=job.id,
                row_number=idx,
                status=row_status,
                quoted_total_inr=round(quoted_total, 2),
                error_message="; ".join(errs) if errs else None,
                payload_json=json.dumps(raw, default=str),
            )
            db.add(row_rec)
            preview_rows.append(
                {
                    "row_number": idx,
                    "status": row_status,
                    "external_ref": raw.get("external_ref"),
                    "receiver_name": raw.get("receiver_name"),
                    "receiver_city": raw.get("receiver_city"),
                    "quoted_total_inr": round(quoted_total, 2),
                    "error_message": row_rec.error_message,
                }
            )

        job.valid_rows = valid_cnt
        job.failed_count = failed_cnt
        db.commit()
        db.refresh(job)
        return {
            "job_code": job.job_code,
            "file_name": job.file_name,
            "status": job.status,
            "total_rows": job.total_rows,
            "valid_rows": job.valid_rows,
            "invalid_rows": job.failed_count,
            "rows": preview_rows,
        }

    @classmethod
    def commit_bulk_job(
        cls,
        db: Session,
        actor: User,
        job_code: str,
        scoped_org_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        job = db.query(BulkBookingJob).filter(BulkBookingJob.job_code == job_code).first()
        if not job:
            raise HTTPException(status_code=404, detail="Bulk booking job not found.")
        if actor.role != UserRole.SUPER_ADMIN and job.uploaded_by_id != actor.id and job.organization_id != actor.organization_id:
            raise HTTPException(status_code=403, detail="Unauthorized access to bulk job.")
        if job.status == "COMPLETED":
            return cls.get_job_detail(db, actor, job_code)

        seen_refs: set = set()
        created_cnt = 0
        failed_cnt = 0
        for row_rec in job.rows:
            if row_rec.status != "VALID":
                failed_cnt += 1
                continue
            raw = json.loads(row_rec.payload_json)
            payload, _, errs = cls._validate_and_quote_row(db, actor, raw, seen_refs, scoped_org_id)
            if errs or payload is None:
                row_rec.status = "FAILED"
                row_rec.error_message = "; ".join(errs) or "Validation failed on commit"
                failed_cnt += 1
                continue
            try:
                parcel = ParcelService.create_parcel(db, actor, payload)
                row_rec.status = "BOOKED"
                row_rec.parcel_id = parcel.id
                row_rec.tracking_number = parcel.tracking_number
                created_cnt += 1
            except Exception as exc:
                row_rec.status = "FAILED"
                row_rec.error_message = str(getattr(exc, "detail", exc))[:500]
                failed_cnt += 1

        job.created_count = created_cnt
        job.failed_count = failed_cnt
        job.status = "COMPLETED" if failed_cnt == 0 else ("PARTIAL_FAILURE" if created_cnt > 0 else "FAILED")
        db.commit()
        return cls.get_job_detail(db, actor, job_code)

    @staticmethod
    def list_jobs(db: Session, actor: User, scoped_org_id: Optional[int] = None) -> List[Dict[str, Any]]:
        q = db.query(BulkBookingJob)
        if actor.role == UserRole.CUSTOMER:
            q = q.filter(BulkBookingJob.uploaded_by_id == actor.id)
        elif actor.role != UserRole.SUPER_ADMIN:
            q = q.filter(BulkBookingJob.organization_id == (scoped_org_id or actor.organization_id))
        jobs = q.order_by(BulkBookingJob.created_at.desc()).limit(50).all()
        return [
            {
                "job_code": j.job_code,
                "file_name": j.file_name,
                "status": j.status,
                "total_rows": j.total_rows,
                "valid_rows": j.valid_rows,
                "created_count": j.created_count,
                "failed_count": j.failed_count,
                "created_at": j.created_at.isoformat() if j.created_at else None,
            }
            for j in jobs
        ]

    @staticmethod
    def get_job_detail(db: Session, actor: User, job_code: str) -> Dict[str, Any]:
        job = db.query(BulkBookingJob).filter(BulkBookingJob.job_code == job_code).first()
        if not job:
            raise HTTPException(status_code=404, detail="Bulk booking job not found.")
        if actor.role != UserRole.SUPER_ADMIN and job.uploaded_by_id != actor.id and job.organization_id != actor.organization_id:
            raise HTTPException(status_code=403, detail="Unauthorized access to bulk job.")
        return {
            "job_code": job.job_code,
            "file_name": job.file_name,
            "status": job.status,
            "total_rows": job.total_rows,
            "valid_rows": job.valid_rows,
            "created_count": job.created_count,
            "failed_count": job.failed_count,
            "created_at": job.created_at.isoformat() if job.created_at else None,
            "rows": [
                {
                    "row_number": r.row_number,
                    "status": r.status,
                    "tracking_number": r.tracking_number,
                    "quoted_total_inr": float(r.quoted_total_inr or 0),
                    "error_message": r.error_message,
                }
                for r in job.rows
            ],
        }

    @staticmethod
    def generate_job_labels_pdf(db: Session, actor: User, job_code: str, label_format: str = "a4") -> bytes:
        detail = BulkBookingService.get_job_detail(db, actor, job_code)
        tracking_nums = [r["tracking_number"] for r in detail["rows"] if r.get("tracking_number")]
        parcels = (
            db.query(Parcel).filter(Parcel.tracking_number.in_(tracking_nums)).order_by(Parcel.id.asc()).all()
            if tracking_nums
            else []
        )
        items: List[dict] = []
        for p in parcels:
            items.append(
                {
                    "tracking_number": p.tracking_number,
                    "service_type": p.service_type.value,
                    "origin_branch_code": p.sender_city,
                    "dest_branch_code": p.receiver_city,
                    "is_fragile": ("FRAGILE" in (p.parcel_category or "").upper() or "FRAGILE" in (p.special_instructions or "").upper()),
                    "handling_instructions": p.special_instructions,
                    "is_cod": bool(p.is_cod),
                    "cod_amount": float(p.cod_amount or 0),
                    "sender_name": p.sender_name,
                    "sender_address": p.sender_address,
                    "sender_city": p.sender_city,
                    "sender_state": p.sender_state,
                    "sender_pincode": p.sender_pincode,
                    "sender_phone": p.sender_phone,
                    "receiver_name": p.receiver_name,
                    "receiver_address": p.receiver_address,
                    "receiver_city": p.receiver_city,
                    "receiver_state": p.receiver_state,
                    "receiver_pincode": p.receiver_pincode,
                    "receiver_phone": p.receiver_phone,
                    "weight_kg": p.weight_kg,
                    "length_cm": p.length_cm,
                    "width_cm": p.width_cm,
                    "height_cm": p.height_cm,
                    "volumetric_weight_kg": p.volumetric_weight_kg,
                    "payment_status": p.payment_status.value,
                    "booking_date": str(p.booking_date),
                    "qr_public_payload": p.tracking_number,
                }
            )
        return generate_bulk_shipping_labels_pdf(items, label_format=label_format)
