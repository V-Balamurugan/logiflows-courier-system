from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, File, Header, Query, Response, UploadFile, status
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.schemas.parcel import (
    ParcelQuoteRequest,
    ParcelQuoteResponse,
    ParcelCreate,
    ParcelUpdate,
    ParcelCancelRequest,
    ParcelReviewRequest,
    PaymentRecordRequest,
    ParcelResponse
)
from app.models.user import User
from app.models.enums import ParcelStatus
from app.services.parcel_service import ParcelService
from app.services.pricing_service import PricingEngine
from app.services.payment_service import PaymentService
from app.services.identity_enrichment import build_parcel_enriched_payload
from app.services.consignment_intelligence_service import ConsignmentIntelligenceService
from app.services.bulk_booking_service import BulkBookingService
from app.services.idempotency_service import IdempotencyService
from app.dependencies.auth_deps import get_current_user, require_verified_customer_or_staff, resolve_scoped_org_id

router = APIRouter(prefix="/parcels", tags=["Parcels"])


@router.post("/quote", response_model=ParcelQuoteResponse)
def calculate_quote(req: ParcelQuoteRequest):
    """Calculates estimated shipment costs and delivery duration."""
    return PricingEngine.calculate_quote(
        weight_kg=req.weight_kg,
        length_cm=req.length_cm,
        width_cm=req.width_cm,
        height_cm=req.height_cm,
        service_type=req.service_type
    )


@router.post("", response_model=ParcelResponse, status_code=status.HTTP_201_CREATED)
def book_parcel(
    data: ParcelCreate,
    response: Response,
    idempotency_key_header: Optional[str] = Header(None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_verified_customer_or_staff),
):
    """Books a new shipment and generates a unique tracking number with QR code (idempotency-protected)."""
    eff_key = idempotency_key_header or data.idempotency_key
    req_dump = data.model_dump(mode="json")
    if eff_key:
        cached = IdempotencyService.check_existing(
            db,
            actor_user_id=current_user.id,
            scope="POST:/parcels",
            idempotency_key=eff_key,
            payload=req_dump,
        )
        if cached is not None:
            response.status_code = status.HTTP_200_OK
            return cached
    parcel = ParcelService.create_parcel(db, current_user, data)
    res = build_parcel_enriched_payload(db, parcel)
    if eff_key:
        IdempotencyService.store_result(
            db,
            actor_user_id=current_user.id,
            scope="POST:/parcels",
            idempotency_key=eff_key,
            payload=req_dump,
            response_body=ParcelResponse.model_validate(res).model_dump(mode="json"),
            response_status=201,
        )
    return res


@router.get("", response_model=List[ParcelResponse])
def list_parcels(
    status: Optional[ParcelStatus] = Query(None),
    branch_id: Optional[int] = Query(None),
    search: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_verified_customer_or_staff),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    """Lists parcels accessible to the current user and selected company context."""
    rows = ParcelService.list_parcels(
        db,
        current_user,
        status=status,
        branch_id=branch_id,
        search=search,
        scoped_org_id=scoped_org_id,
    )
    return [build_parcel_enriched_payload(db, p) for p in rows]


@router.get("/bulk/template")
def download_bulk_template(
    format: str = Query("csv", pattern="^(csv|xlsx|excel)$"),
    current_user: User = Depends(require_verified_customer_or_staff),
):
    """Downloads a validated CSV or Excel (.xlsx) bulk parcel booking template."""
    data, media_type, fname = BulkBookingService.build_template(format)
    return Response(
        content=data,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@router.post("/bulk/preview", response_model=Dict[str, Any])
async def preview_bulk_parcels(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_verified_customer_or_staff),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    """Validates CSV/Excel bulk parcels row-by-row and computes quotations prior to booking."""
    raw = await file.read()
    return BulkBookingService.preview_bulk_upload(
        db,
        current_user,
        file_name=file.filename or "bulk_parcels.csv",
        raw_bytes=raw,
        scoped_org_id=scoped_org_id,
    )


@router.post("/bulk/{job_code}/commit", response_model=Dict[str, Any])
def commit_bulk_parcels(
    job_code: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_verified_customer_or_staff),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    """Commits valid rows in a previewed bulk booking job cleanly without rolling back valid rows on individual row failure."""
    return BulkBookingService.commit_bulk_job(db, current_user, job_code, scoped_org_id=scoped_org_id)


@router.get("/bulk/jobs", response_model=List[Dict[str, Any]])
def list_bulk_parcel_jobs(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_verified_customer_or_staff),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    """Lists bulk parcel import jobs scoped to the user or organization."""
    return BulkBookingService.list_jobs(db, current_user, scoped_org_id=scoped_org_id)


@router.get("/bulk/jobs/{job_code}", response_model=Dict[str, Any])
def get_bulk_parcel_job(
    job_code: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_verified_customer_or_staff),
):
    """Retrieves row-level results for a bulk parcel import job."""
    return BulkBookingService.get_job_detail(db, current_user, job_code)


@router.get("/bulk/jobs/{job_code}/labels")
def download_bulk_job_labels(
    job_code: str,
    format: str = Query("a4", pattern="^(a4|thermal|letter)$"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_verified_customer_or_staff),
):
    """Generates a consolidated multi-page shipping label PDF for all parcels booked in a bulk job."""
    pdf_bytes = BulkBookingService.generate_job_labels_pdf(db, current_user, job_code, label_format=format)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="bulk_labels_{job_code}_{format}.pdf"'},
    )


@router.get("/{tracking_number}/branch-recommendations")
def get_branch_recommendations(
    tracking_number: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Returns verified company-scoped branch and hub recommendations for manual plan confirmation."""
    return ParcelService.get_branch_recommendations(db, current_user, tracking_number)


@router.post("/{tracking_number}/review", response_model=ParcelResponse)
def review_parcel(
    tracking_number: str,
    req: ParcelReviewRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Manually review, approve, request correction, or reject a booking and confirm branch plan."""
    parcel = ParcelService.review_parcel(db, current_user, tracking_number, req)
    return build_parcel_enriched_payload(db, parcel)


@router.get("/{tracking_number}/intelligence")
def get_parcel_intelligence(
    tracking_number: str,
    timeline_limit: int = Query(50, ge=1, le=200),
    timeline_offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Returns comprehensive, role-scoped, stage-aware consignment intelligence."""
    return ConsignmentIntelligenceService.get_consignment_intelligence(
        db,
        current_user,
        tracking_number,
        timeline_limit=timeline_limit,
        timeline_offset=timeline_offset,
    )


@router.get("/{tracking_number}", response_model=ParcelResponse)
def get_parcel(
    tracking_number: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Retrieves full parcel details and milestone tracking history (tenant-scoped)."""
    parcel = ParcelService.get_parcel_by_tracking(db, tracking_number, current_user=current_user)
    return build_parcel_enriched_payload(db, parcel)


@router.patch("/{tracking_number}", response_model=ParcelResponse)
def update_parcel(
    tracking_number: str,
    req: ParcelUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Updates eligible parcel details before operational pickup or dispatch."""
    parcel = ParcelService.update_parcel(db, current_user, tracking_number, req)
    return build_parcel_enriched_payload(db, parcel)


@router.post("/{tracking_number}/payment", response_model=ParcelResponse)
def record_payment(
    tracking_number: str,
    req: PaymentRecordRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_verified_customer_or_staff)
):
    """Processes and records a verified payment transaction for the shipment."""
    parcel = PaymentService.record_payment(db, current_user, tracking_number, req)
    return build_parcel_enriched_payload(db, parcel)


@router.post("/{tracking_number}/cancel", response_model=ParcelResponse)
def cancel_parcel(
    tracking_number: str,
    req: ParcelCancelRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Cancels a booked shipment if eligible."""
    parcel = ParcelService.cancel_parcel(db, current_user, tracking_number, req)
    return build_parcel_enriched_payload(db, parcel)


@router.get("/{tracking_number}/label")
def download_label_pdf(
    tracking_number: str,
    format: str = Query("a4", pattern="^(a4|thermal|letter)$"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Generates and downloads a printable PDF shipping label (A4 or 4x6 Thermal) with Code128 barcode & QR."""
    pdf_bytes = ParcelService.get_shipping_label_pdf(
        db, tracking_number, current_user=current_user, label_format=format
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f"attachment; filename=shipping_label_{tracking_number}_{format}.pdf"
        }
    )

