from typing import List, Optional
from fastapi import APIRouter, Depends, Header, status, HTTPException, Query
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.schemas.custody import (
    CustodyScanRequest,
    CustodyScanResponse,
    CustodyChainVerificationResponse
)
from app.models.audit_log import AuditLog
from app.models.user import User
from app.models.custody import CustodyScan
from app.models.parcel import Parcel
from app.models.enums import UserRole
from app.services.custody_service import CustodyService
from app.services.idempotency_service import IdempotencyService
from app.dependencies.auth_deps import require_staff, require_org_admin, resolve_scoped_org_id, get_current_user

router = APIRouter(prefix="/custody", tags=["QR Custody"])


@router.post("/scan", response_model=CustodyScanResponse, status_code=status.HTTP_201_CREATED)
def process_qr_scan(
    req: CustodyScanRequest,
    idempotency_key_header: Optional[str] = Header(None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff)
):
    """Processes employee QR scan, validates transition eligibility, and records chain-of-custody transfer."""
    req_dump = req.model_dump(mode="json")
    if idempotency_key_header:
        cached = IdempotencyService.check_existing(
            db,
            actor_user_id=current_user.id,
            scope="POST:/custody/scan",
            idempotency_key=idempotency_key_header,
            payload=req_dump,
        )
        if cached is not None:
            return cached
    res = CustodyService.process_scan(db, current_user, req)
    if idempotency_key_header:
        payload_out = res.model_dump(mode="json") if hasattr(res, "model_dump") else res
        IdempotencyService.store_result(
            db,
            actor_user_id=current_user.id,
            scope="POST:/custody/scan",
            idempotency_key=idempotency_key_header,
            payload=req_dump,
            response_body=payload_out,
            response_status=201,
        )
    return res


@router.get("/{tracking_number}/verify-chain", response_model=CustodyChainVerificationResponse)
def verify_custody_chain(
    tracking_number: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Cryptographically verifies immutable hash-chained custody logs for zero tampering."""
    return CustodyService.verify_custody_chain(db, current_user, tracking_number)


@router.get("/{tracking_number}/history")
def get_custody_history(
    tracking_number: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff)
):
    """Retrieves full custody scan audit logs for a parcel (tenant-scoped)."""
    parcel = db.query(Parcel).filter(Parcel.tracking_number == tracking_number).first()
    if not parcel:
        raise HTTPException(status_code=404, detail="Parcel not found")

    if current_user.role != UserRole.SUPER_ADMIN:
        if not current_user.organization_id:
            raise HTTPException(status_code=404, detail="Parcel not found")
        origin_org = parcel.origin_branch.organization_id if parcel.origin_branch else None
        dest_org = parcel.dest_branch.organization_id if parcel.dest_branch else None
        if origin_org != current_user.organization_id and dest_org != current_user.organization_id:
            raise HTTPException(status_code=404, detail="Parcel not found")
    
    scans = db.query(CustodyScan).filter(CustodyScan.parcel_id == parcel.id).order_by(CustodyScan.created_at.desc()).all()
    return [
        {
            "id": s.id,
            "scan_type": s.scan_type.value,
            "is_successful": s.is_successful,
            "failure_reason": s.failure_reason,
            "scanned_by": s.scanned_by.full_name if s.scanned_by else None,
            "employee_role": s.employee_role,
            "previous_custodian_id": s.previous_custodian_id,
            "new_custodian_id": s.new_custodian_id,
            "previous_location": s.previous_location,
            "new_location": s.new_location,
            "branch": s.branch.branch_name if s.branch else None,
            "branch_id": s.branch_id,
            "vehicle_id": s.vehicle_id,
            "scan_reference": s.scan_reference,
            "evidence_reference": s.evidence_reference,
            "latitude": s.latitude,
            "longitude": s.longitude,
            "notes": s.notes,
            "created_at": s.created_at
        }
        for s in scans
    ]


@router.get("/audit-logs")
def list_audit_logs(
    limit: int = Query(50, ge=1, le=200),
    action: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_org_admin),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    """Returns append-only security and custody audit logs scoped to the active company."""
    query = db.query(AuditLog)
    if scoped_org_id is not None:
        query = query.filter(AuditLog.organization_id == scoped_org_id)
    if action:
        query = query.filter(AuditLog.action.ilike(f"%{action.strip()}%"))
    logs = query.order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(limit).all()
    return [
        {
            "id": log.id,
            "organization_id": log.organization_id,
            "actor_id": log.actor_id,
            "actor_role": log.actor_role,
            "action": log.action,
            "resource_type": log.resource_type,
            "resource_id": log.resource_id,
            "details": log.details,
            "created_at": log.created_at,
        }
        for log in logs
    ]

