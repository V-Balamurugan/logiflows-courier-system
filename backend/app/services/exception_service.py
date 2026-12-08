"""Operational exception detection, tenant-scoped listing, assignment & resolution service."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

from fastapi import HTTPException, status
from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload

from app.core.config import settings
from app.models.assignment import DeliveryAssignment
from app.models.dispatch_network import AgentPresence
from app.models.enums import AssignmentStatus, ParcelStatus, UserRole
from app.models.lifecycle import OperationalException
from app.models.parcel import Parcel
from app.models.user import User
from app.services.audit_service import record_audit_log


class ExceptionService:
    """Detects and resolves logistics exceptions without ever bypassing custody/OTP invariants."""

    @staticmethod
    def sweep_operational_exceptions(
        db: Session,
        *,
        organization_id: Optional[int] = None,
        now_utc: Optional[datetime] = None,
    ) -> Dict[str, int]:
        now = now_utc or datetime.now(timezone.utc)
        stale_cutoff = now - timedelta(seconds=int(settings.STALE_GPS_THRESHOLD_SECONDS or 120))
        created = 0

        # 1. Detect stale GPS on active in-progress assignments
        aq = db.query(DeliveryAssignment).filter(
            DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS])
        )
        assigns = aq.limit(100).all()
        emp_ids = list({a.employee_id for a in assigns if a.employee_id})
        pres_by_user = {}
        if emp_ids:
            for pr in db.query(AgentPresence).filter(AgentPresence.user_id.in_(emp_ids)).all():
                pres_by_user[pr.user_id] = pr

        parcel_ids = list({a.parcel_id for a in assigns if a.parcel_id})
        parcel_by_id = {}
        if parcel_ids:
            for p in db.query(Parcel).filter(Parcel.id.in_(parcel_ids)).all():
                parcel_by_id[p.id] = p

        for a in assigns:
            pr = pres_by_user.get(a.employee_id)
            p = parcel_by_id.get(a.parcel_id)
            if not p or not pr or not pr.last_gps_at:
                continue
            org_id = p.current_owner_organization_id or p.booking_organization_id
            if organization_id is not None and org_id != organization_id:
                continue
            last_gps = pr.last_gps_at.replace(tzinfo=timezone.utc) if pr.last_gps_at.tzinfo is None else pr.last_gps_at
            if last_gps < stale_cutoff:
                dkey = f"stale-gps:p:{p.id}:u:{a.employee_id}"
                if not db.query(OperationalException.id).filter(OperationalException.dedup_key == dkey).first():
                    db.add(
                        OperationalException(
                            organization_id=int(org_id or 1),
                            branch_id=p.origin_branch_id,
                            parcel_id=p.id,
                            exception_type="GPS_STALE",
                            severity="MEDIUM",
                            status="OPEN",
                            dedup_key=dkey,
                            title=f"Stale agent GPS for {p.tracking_number}",
                            description=f"No GPS ping received within {int(settings.STALE_GPS_THRESHOLD_SECONDS)}s during active assignment.",
                            assigned_to_id=a.employee_id,
                        )
                    )
                    created += 1

        if created:
            db.commit()
        return {"exceptions_created": created}

    @staticmethod
    def list_paginated(
        db: Session,
        current_user: User,
        *,
        status_filter: Optional[str] = None,
        severity: Optional[str] = None,
        exception_type: Optional[str] = None,
        branch_id: Optional[int] = None,
        company_id: Optional[int] = None,
        search: Optional[str] = None,
        page: int = 1,
        page_size: int = 25,
    ) -> Dict[str, Any]:
        q = db.query(OperationalException).options(
            joinedload(OperationalException.parcel),
            joinedload(OperationalException.branch),
            joinedload(OperationalException.assigned_to),
            joinedload(OperationalException.resolved_by),
        )
        if current_user.role != UserRole.SUPER_ADMIN:
            q = q.filter(OperationalException.organization_id == current_user.organization_id)
            if current_user.role == UserRole.BRANCH_MANAGER and current_user.branch_id:
                q = q.filter(
                    (OperationalException.branch_id.is_(None))
                    | (OperationalException.branch_id == current_user.branch_id)
                )
        elif company_id is not None:
            q = q.filter(OperationalException.organization_id == company_id)

        if branch_id is not None:
            q = q.filter(OperationalException.branch_id == branch_id)
        if status_filter:
            q = q.filter(OperationalException.status == status_filter.strip().upper())
        if severity:
            q = q.filter(OperationalException.severity == severity.strip().upper())
        if exception_type:
            q = q.filter(OperationalException.exception_type == exception_type.strip().upper())
        if search and search.strip():
            sp = f"%{search.strip()}%"
            q = q.filter(or_(OperationalException.title.ilike(sp), OperationalException.description.ilike(sp)))

        total = q.count()
        eff_page = max(1, page)
        eff_size = max(1, min(page_size, 100))
        rows = (
            q.order_by(OperationalException.created_at.desc(), OperationalException.id.desc())
            .offset((eff_page - 1) * eff_size)
            .limit(eff_size)
            .all()
        )
        return {
            "total": total,
            "page": eff_page,
            "page_size": eff_size,
            "exceptions": [
                {
                    "id": e.id,
                    "organization_id": e.organization_id,
                    "branch_id": e.branch_id,
                    "branch_name": e.branch.branch_name if e.branch else None,
                    "parcel_id": e.parcel_id,
                    "tracking_number": e.parcel.tracking_number if e.parcel else None,
                    "exception_type": e.exception_type,
                    "severity": e.severity,
                    "status": e.status,
                    "title": e.title,
                    "description": e.description,
                    "assigned_to_id": e.assigned_to_id,
                    "assigned_to_name": e.assigned_to.full_name if e.assigned_to else None,
                    "resolved_by_id": e.resolved_by_id,
                    "resolved_by_name": e.resolved_by.full_name if e.resolved_by else None,
                    "resolution_notes": e.resolution_notes,
                    "resolved_at": e.resolved_at.isoformat() if e.resolved_at else None,
                    "created_at": e.created_at.isoformat() if e.created_at else None,
                }
                for e in rows
            ],
        }

    @staticmethod
    def resolve(
        db: Session,
        current_user: User,
        exception_id: int,
        *,
        resolution_notes: str,
        status_value: str = "RESOLVED",
    ) -> Dict[str, Any]:
        exc = db.query(OperationalException).filter(OperationalException.id == exception_id).first()
        if not exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Operational exception not found")
        if current_user.role != UserRole.SUPER_ADMIN and exc.organization_id != current_user.organization_id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cross-company exception access denied")
        exc.status = status_value.strip().upper()
        exc.resolution_notes = resolution_notes.strip()
        exc.resolved_by_id = current_user.id
        exc.resolved_at = datetime.now(timezone.utc)
        record_audit_log(
            db,
            action="OPERATIONAL_EXCEPTION_RESOLVED",
            resource_type="OPERATIONAL_EXCEPTION",
            resource_id=exc.id,
            actor=current_user,
            organization_id=exc.organization_id,
            details={"exception_type": exc.exception_type, "notes": exc.resolution_notes},
        )
        db.commit()
        return {"id": exc.id, "status": exc.status, "resolved_at": exc.resolved_at.isoformat()}
