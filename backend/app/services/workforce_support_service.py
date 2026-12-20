"""Phase 20.19-20.25 Service:
Customer Support Tickets & Feedback, SLA Policies & Breach Detection,
Workforce Shifts/Leaves/Attendance, Vehicle Maintenance/Breakdowns/Emergency Replacement,
Idempotent Offline Agent Sync, and Unified Control Tower Summary.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import json
import secrets
from typing import Any, Dict, List, Optional

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.assignment import DeliveryAssignment
from app.models.branch import Branch
from app.models.customer_ops import (
    CustomerFeedback,
    ReturnRequest,
    SupportTicket,
    SupportTicketMessage,
)
from app.models.dispatch_network import AgentPresence, DeliveryAttempt, HubInventory
from app.models.enums import (
    AssignmentStatus,
    ManifestStatus,
    NotificationChannel,
    ParcelStatus,
    UserRole,
    VehicleStatus,
)
from app.models.finance import CODCollection
from app.models.linehaul import LinehaulManifest
from app.models.operations_extended import (
    EmployeeAttendance,
    EmployeeLeaveRequest,
    EmployeeShift,
    OfflineSyncEvent,
    SLAPolicy,
    SLAViolation,
    ShipmentIncident,
    VehicleBreakdownReport,
    VehicleMaintenanceRecord,
)
from app.models.organization import Organization
from app.models.parcel import Parcel
from app.models.reliability import PlatformBackgroundJob
from app.models.user import User
from app.models.vehicle import Vehicle
from app.services.audit_service import record_audit_log
from app.services.notification_service import NotificationService


def _ensure_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _assert_staff(actor: User) -> None:
    if actor.role == UserRole.CUSTOMER:
        raise HTTPException(status_code=403, detail="Staff authorization required.")


def _assert_manager(actor: User) -> None:
    if actor.role not in {UserRole.SUPER_ADMIN, UserRole.ORG_ADMIN, UserRole.BRANCH_MANAGER}:
        raise HTTPException(status_code=403, detail="Manager or administrator authorization required.")


def is_employee_on_approved_leave(db: Session, employee_id: int, check_date: Optional[date] = None) -> bool:
    """Returns True if the employee is marked ON_LEAVE or has an approved leave covering check_date."""
    d = check_date or datetime.now(timezone.utc).date()
    usr = db.query(User.availability_status).filter(User.id == employee_id).first()
    if usr and str(usr[0] or "").upper() == "ON_LEAVE":
        return True
    leave = (
        db.query(EmployeeLeaveRequest.id)
        .filter(
            EmployeeLeaveRequest.employee_id == employee_id,
            EmployeeLeaveRequest.status == "APPROVED",
            EmployeeLeaveRequest.start_date <= d,
            EmployeeLeaveRequest.end_date >= d,
        )
        .first()
    )
    return leave is not None


def is_vehicle_under_maintenance(db: Session, vehicle_id: int) -> bool:
    """Returns True if vehicle status is MAINTENANCE or has an active IN_PROGRESS maintenance record."""
    veh = db.query(Vehicle.status).filter(Vehicle.id == vehicle_id).first()
    if veh and veh[0] == VehicleStatus.MAINTENANCE:
        return True
    rec = (
        db.query(VehicleMaintenanceRecord.id)
        .filter(
            VehicleMaintenanceRecord.vehicle_id == vehicle_id,
            VehicleMaintenanceRecord.status == "IN_PROGRESS",
        )
        .first()
    )
    return rec is not None


# ---------------------------------------------------------------------------
# 1. Customer Support Tickets & Feedback
# ---------------------------------------------------------------------------


class SupportAndFeedbackService:
    @staticmethod
    def create_ticket(
        db: Session,
        actor: User,
        *,
        category: str,
        priority: str,
        subject: str,
        description: str,
        tracking_number: Optional[str] = None,
        organization_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        parcel = None
        if tracking_number:
            parcel = db.query(Parcel).filter(Parcel.tracking_number == tracking_number.strip()).first()
            if not parcel:
                raise HTTPException(status_code=404, detail="Linked shipment tracking number not found.")
            if actor.role == UserRole.CUSTOMER and parcel.customer_id != actor.id:
                raise HTTPException(status_code=403, detail="Cannot link support ticket to another customer's shipment.")

        recent_parcel_org = (
            db.query(Parcel.booking_organization_id)
            .filter(Parcel.customer_id == actor.id)
            .order_by(Parcel.id.desc())
            .first()
        )
        first_org_row = db.query(Organization.id).filter(Organization.is_active == True).order_by(Organization.id.asc()).first()
        org_id = (
            (parcel.booking_organization_id if parcel else None)
            or organization_id
            or actor.organization_id
            or (recent_parcel_org[0] if recent_parcel_org else None)
            or (first_org_row[0] if first_org_row else None)
        )
        if not org_id:
            raise HTTPException(status_code=422, detail="No active courier organization available for support ticket.")

        now = datetime.now(timezone.utc)
        code = f"TKT-{now.strftime('%Y%m%d')}-{secrets.token_hex(3).upper()}"
        tkt = SupportTicket(
            ticket_code=code,
            organization_id=int(org_id),
            branch_id=(parcel.dest_branch_id or parcel.origin_branch_id) if parcel else actor.branch_id,
            parcel_id=parcel.id if parcel else None,
            customer_id=actor.id if actor.role == UserRole.CUSTOMER else (parcel.customer_id if parcel else actor.id),
            category=category.strip().upper(),
            priority=priority.strip().upper(),
            status="OPEN",
            subject=subject.strip(),
            description=description.strip(),
            sla_due_at=now + timedelta(hours=4),
        )
        db.add(tkt)
        db.flush()
        db.add(
            SupportTicketMessage(
                ticket_id=tkt.id,
                sender_id=actor.id,
                message_body=description.strip(),
                is_internal_note=False,
            )
        )
        db.commit()
        db.refresh(tkt)
        return SupportAndFeedbackService._serialize_ticket(tkt, actor)

    @staticmethod
    def list_tickets(db: Session, actor: User, scoped_org_id: Optional[int] = None) -> List[Dict[str, Any]]:
        q = db.query(SupportTicket)
        if actor.role == UserRole.CUSTOMER:
            q = q.filter(SupportTicket.customer_id == actor.id)
        elif actor.role != UserRole.SUPER_ADMIN:
            q = q.filter(SupportTicket.organization_id == actor.organization_id)
        elif scoped_org_id:
            q = q.filter(SupportTicket.organization_id == scoped_org_id)
        rows = q.order_by(SupportTicket.created_at.desc()).limit(100).all()
        return [SupportAndFeedbackService._serialize_ticket(t, actor) for t in rows]

    @staticmethod
    def get_ticket(db: Session, actor: User, ticket_code: str) -> Dict[str, Any]:
        tkt = db.query(SupportTicket).filter(SupportTicket.ticket_code == ticket_code).first()
        if not tkt:
            raise HTTPException(status_code=404, detail="Support ticket not found.")
        if actor.role == UserRole.CUSTOMER and tkt.customer_id != actor.id:
            raise HTTPException(status_code=403, detail="Unauthorized ticket access.")
        if actor.role not in {UserRole.CUSTOMER, UserRole.SUPER_ADMIN} and tkt.organization_id != actor.organization_id:
            raise HTTPException(status_code=403, detail="Unauthorized ticket access.")
        return SupportAndFeedbackService._serialize_ticket(tkt, actor, include_messages=True)

    @staticmethod
    def add_message(
        db: Session,
        actor: User,
        ticket_code: str,
        *,
        message_body: str,
        is_internal_note: bool = False,
        attachment_url: Optional[str] = None,
    ) -> Dict[str, Any]:
        tkt = db.query(SupportTicket).filter(SupportTicket.ticket_code == ticket_code).first()
        if not tkt:
            raise HTTPException(status_code=404, detail="Support ticket not found.")
        if actor.role == UserRole.CUSTOMER:
            if tkt.customer_id != actor.id:
                raise HTTPException(status_code=403, detail="Unauthorized ticket reply.")
            if is_internal_note:
                raise HTTPException(status_code=403, detail="Customers cannot post internal notes.")
        elif actor.role != UserRole.SUPER_ADMIN and tkt.organization_id != actor.organization_id:
            raise HTTPException(status_code=403, detail="Unauthorized ticket reply.")

        msg = SupportTicketMessage(
            ticket_id=tkt.id,
            sender_id=actor.id,
            message_body=message_body.strip(),
            is_internal_note=is_internal_note,
            attachment_url=attachment_url,
        )
        db.add(msg)
        if tkt.status == "OPEN" and actor.role != UserRole.CUSTOMER:
            tkt.status = "IN_PROGRESS"
        if not is_internal_note and tkt.customer_id and actor.id != tkt.customer_id:
            NotificationService.send(
                db,
                organization_id=tkt.organization_id,
                recipient_phone=None,
                recipient_email=None,
                message_body=message_body.strip()[:240],
                channel=NotificationChannel.IN_APP,
                target_user_id=tkt.customer_id,
                parcel_id=tkt.parcel_id,
                category="SUPPORT_TICKET_UPDATE",
                title=f"Support Update: {tkt.ticket_code}",
            )
        db.commit()
        db.refresh(tkt)
        return SupportAndFeedbackService._serialize_ticket(tkt, actor, include_messages=True)

    @staticmethod
    def update_status(
        db: Session,
        actor: User,
        ticket_code: str,
        *,
        status_value: str,
        assigned_to_id: Optional[int] = None,
        resolution_summary: Optional[str] = None,
    ) -> Dict[str, Any]:
        tkt = db.query(SupportTicket).filter(SupportTicket.ticket_code == ticket_code).first()
        if not tkt:
            raise HTTPException(status_code=404, detail="Support ticket not found.")
        st = status_value.strip().upper()
        if actor.role == UserRole.CUSTOMER:
            if tkt.customer_id != actor.id or st != "REOPENED":
                raise HTTPException(status_code=403, detail="Customers may only reopen their own resolved tickets.")
        else:
            if actor.role != UserRole.SUPER_ADMIN and tkt.organization_id != actor.organization_id:
                raise HTTPException(status_code=403, detail="Unauthorized ticket access.")

        tkt.status = st
        if assigned_to_id is not None and actor.role != UserRole.CUSTOMER:
            tkt.assigned_to_id = assigned_to_id
        if st in {"RESOLVED", "CLOSED"}:
            tkt.resolved_at = datetime.now(timezone.utc)
            if resolution_summary:
                tkt.resolution_summary = resolution_summary
        elif st == "REOPENED":
            tkt.resolved_at = None
        db.commit()
        db.refresh(tkt)
        return SupportAndFeedbackService._serialize_ticket(tkt, actor, include_messages=True)

    @staticmethod
    def submit_feedback(
        db: Session,
        actor: User,
        *,
        tracking_number: str,
        delivery_rating: int,
        service_rating: int,
        comments: Optional[str] = None,
    ) -> Dict[str, Any]:
        parcel = db.query(Parcel).filter(Parcel.tracking_number == tracking_number.strip()).first()
        if not parcel:
            raise HTTPException(status_code=404, detail="Parcel not found.")
        if actor.role != UserRole.CUSTOMER or parcel.customer_id != actor.id:
            raise HTTPException(status_code=403, detail="Only the verified parcel owner may submit delivery feedback.")
        if parcel.delivery_status != ParcelStatus.DELIVERED:
            raise HTTPException(status_code=409, detail="Feedback can only be submitted after parcel delivery is completed.")

        existing = (
            db.query(CustomerFeedback)
            .filter(CustomerFeedback.parcel_id == parcel.id, CustomerFeedback.customer_id == actor.id)
            .first()
        )
        if existing:
            raise HTTPException(status_code=409, detail="Feedback has already been submitted for this shipment.")

        fb = CustomerFeedback(
            organization_id=parcel.booking_organization_id,
            parcel_id=parcel.id,
            customer_id=actor.id,
            branch_id=parcel.dest_branch_id,
            delivery_rating=delivery_rating,
            service_rating=service_rating,
            comments=comments.strip() if comments else None,
            moderation_status="PUBLISHED",
        )
        db.add(fb)
        db.commit()
        db.refresh(fb)
        return SupportAndFeedbackService._serialize_feedback(fb, parcel)

    @staticmethod
    def list_feedback(db: Session, actor: User, scoped_org_id: Optional[int] = None) -> List[Dict[str, Any]]:
        q = db.query(CustomerFeedback).join(Parcel, Parcel.id == CustomerFeedback.parcel_id)
        if actor.role == UserRole.CUSTOMER:
            q = q.filter(CustomerFeedback.customer_id == actor.id)
        elif actor.role != UserRole.SUPER_ADMIN:
            q = q.filter(CustomerFeedback.organization_id == actor.organization_id)
        elif scoped_org_id:
            q = q.filter(CustomerFeedback.organization_id == scoped_org_id)
        rows = q.order_by(CustomerFeedback.created_at.desc()).limit(100).all()
        return [SupportAndFeedbackService._serialize_feedback(f, f.parcel) for f in rows]

    @staticmethod
    def moderate_feedback(
        db: Session,
        actor: User,
        feedback_id: int,
        *,
        moderation_status: str,
        moderation_notes: Optional[str] = None,
    ) -> Dict[str, Any]:
        _assert_manager(actor)
        fb = db.query(CustomerFeedback).filter(CustomerFeedback.id == feedback_id).first()
        if not fb:
            raise HTTPException(status_code=404, detail="Feedback record not found.")
        if actor.role != UserRole.SUPER_ADMIN and fb.organization_id != actor.organization_id:
            raise HTTPException(status_code=403, detail="Unauthorized feedback moderation.")
        fb.moderation_status = moderation_status.strip().upper()
        fb.moderated_by_id = actor.id
        fb.moderation_notes = moderation_notes
        db.commit()
        db.refresh(fb)
        return SupportAndFeedbackService._serialize_feedback(fb, fb.parcel)

    @staticmethod
    def _serialize_ticket(t: SupportTicket, actor: User, include_messages: bool = False) -> Dict[str, Any]:
        res: Dict[str, Any] = {
            "id": t.id,
            "ticket_code": t.ticket_code,
            "parcel_id": t.parcel_id,
            "tracking_number": t.parcel.tracking_number if t.parcel else None,
            "customer_id": t.customer_id,
            "assigned_to_id": t.assigned_to_id,
            "category": t.category,
            "priority": t.priority,
            "status": t.status,
            "subject": t.subject,
            "description": t.description,
            "sla_due_at": t.sla_due_at.isoformat() if t.sla_due_at else None,
            "resolved_at": t.resolved_at.isoformat() if t.resolved_at else None,
            "resolution_summary": t.resolution_summary,
            "created_at": t.created_at.isoformat() if t.created_at else None,
        }
        if include_messages:
            msgs = [
                {
                    "id": m.id,
                    "sender_id": m.sender_id,
                    "message_body": m.message_body,
                    "is_internal_note": bool(m.is_internal_note),
                    "attachment_url": m.attachment_url,
                    "created_at": m.created_at.isoformat() if m.created_at else None,
                }
                for m in (t.messages or [])
                if (actor.role != UserRole.CUSTOMER or not m.is_internal_note)
            ]
            res["messages"] = msgs
        return res

    @staticmethod
    def _serialize_feedback(f: CustomerFeedback, parcel: Optional[Parcel]) -> Dict[str, Any]:
        return {
            "id": f.id,
            "parcel_id": f.parcel_id,
            "tracking_number": parcel.tracking_number if parcel else None,
            "delivery_rating": f.delivery_rating,
            "service_rating": f.service_rating,
            "comments": f.comments,
            "moderation_status": f.moderation_status,
            "moderation_notes": f.moderation_notes,
            "created_at": f.created_at.isoformat() if f.created_at else None,
        }


# ---------------------------------------------------------------------------
# 2. SLA Policies, Breach Detection & Operational Performance
# ---------------------------------------------------------------------------


class SLAManagementService:
    @staticmethod
    def list_policies(db: Session, actor: User, scoped_org_id: Optional[int] = None) -> List[Dict[str, Any]]:
        _assert_staff(actor)
        q = db.query(SLAPolicy).filter(SLAPolicy.is_active == True)
        eff_org = scoped_org_id if actor.role == UserRole.SUPER_ADMIN else actor.organization_id
        if eff_org:
            q = q.filter(SLAPolicy.organization_id == eff_org)
        rows = q.order_by(SLAPolicy.organization_id.asc(), SLAPolicy.service_type.asc()).all()
        return [
            {
                "id": p.id,
                "organization_id": p.organization_id,
                "service_type": p.service_type,
                "pickup_hours": p.pickup_hours,
                "origin_processing_hours": p.origin_processing_hours,
                "sorting_hours": p.sorting_hours,
                "linehaul_hours": p.linehaul_hours,
                "dest_processing_hours": p.dest_processing_hours,
                "delivery_hours": p.delivery_hours,
                "return_hours": p.return_hours,
                "support_response_hours": p.support_response_hours,
            }
            for p in rows
        ]

    @staticmethod
    def upsert_policy(
        db: Session,
        actor: User,
        *,
        service_type: str,
        pickup_hours: int,
        origin_processing_hours: int,
        sorting_hours: int,
        linehaul_hours: int,
        dest_processing_hours: int,
        delivery_hours: int,
        return_hours: int,
        support_response_hours: int,
        organization_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        _assert_manager(actor)
        eff_org = organization_id if (actor.role == UserRole.SUPER_ADMIN and organization_id) else actor.organization_id
        stype = service_type.strip().upper()
        pol = (
            db.query(SLAPolicy)
            .filter(SLAPolicy.organization_id == eff_org, SLAPolicy.service_type == stype)
            .first()
        )
        if not pol:
            pol = SLAPolicy(organization_id=eff_org, service_type=stype)
            db.add(pol)
        pol.pickup_hours = pickup_hours
        pol.origin_processing_hours = origin_processing_hours
        pol.sorting_hours = sorting_hours
        pol.linehaul_hours = linehaul_hours
        pol.dest_processing_hours = dest_processing_hours
        pol.delivery_hours = delivery_hours
        pol.return_hours = return_hours
        pol.support_response_hours = support_response_hours
        pol.is_active = True
        db.commit()
        db.refresh(pol)
        return {
            "id": pol.id,
            "organization_id": pol.organization_id,
            "service_type": pol.service_type,
            "pickup_hours": pol.pickup_hours,
            "delivery_hours": pol.delivery_hours,
            "support_response_hours": pol.support_response_hours,
        }

    @staticmethod
    def evaluate_breaches(db: Session, actor: User, scoped_org_id: Optional[int] = None) -> Dict[str, Any]:
        _assert_manager(actor)
        now = datetime.now(timezone.utc)
        eff_org = scoped_org_id if actor.role == UserRole.SUPER_ADMIN else actor.organization_id

        pq = db.query(Parcel).filter(
            Parcel.delivery_status.notin_([ParcelStatus.DELIVERED, ParcelStatus.CANCELLED, ParcelStatus.RETURNED_TO_SENDER])
        )
        if eff_org:
            pq = pq.filter(Parcel.booking_organization_id == eff_org)
        active_parcels = pq.limit(300).all()

        created = 0
        for p in active_parcels:
            pol = (
                db.query(SLAPolicy)
                .filter(
                    SLAPolicy.organization_id == p.booking_organization_id,
                    SLAPolicy.service_type == p.service_type.value,
                    SLAPolicy.is_active == True,
                )
                .first()
            )
            pickup_hrs = pol.pickup_hours if pol else 8
            ref_dt = _ensure_utc(p.booking_date) or now
            stage_name = None
            deadline_dt = None

            if p.delivery_status in {ParcelStatus.BOOKED, ParcelStatus.PICKUP_SCHEDULED}:
                deadline_dt = ref_dt + timedelta(hours=pickup_hrs)
                stage_name = "FIRST_MILE_PICKUP"
            elif p.expected_delivery_date:
                deadline_dt = _ensure_utc(p.expected_delivery_date)
                stage_name = "END_TO_END_DELIVERY"

            if stage_name and deadline_dt and now > deadline_dt:
                exists = (
                    db.query(SLAViolation.id)
                    .filter(
                        SLAViolation.parcel_id == p.id,
                        SLAViolation.stage_name == stage_name,
                        SLAViolation.status != "RESOLVED",
                    )
                    .first()
                )
                if not exists:
                    delay_min = max(1, int((now - deadline_dt).total_seconds() // 60))
                    db.add(
                        SLAViolation(
                            organization_id=p.booking_organization_id,
                            branch_id=p.current_branch_id or p.origin_branch_id,
                            parcel_id=p.id,
                            sla_policy_id=pol.id if pol else None,
                            stage_name=stage_name,
                            deadline_at=deadline_dt,
                            breached_at=now,
                            delay_minutes=delay_min,
                            severity="CRITICAL" if delay_min > 360 else "HIGH",
                            status="OPEN",
                            delay_reason=f"SLA exceeded by {delay_min} min at stage {stage_name}",
                        )
                    )
                    created += 1

        # Support ticket SLA check
        tq = db.query(SupportTicket).filter(SupportTicket.status.in_(["OPEN", "REOPENED"]))
        if eff_org:
            tq = tq.filter(SupportTicket.organization_id == eff_org)
        for t in tq.all():
            due = _ensure_utc(t.sla_due_at)
            if due and now > due:
                exists = (
                    db.query(SLAViolation.id)
                    .filter(SLAViolation.ticket_id == t.id, SLAViolation.status != "RESOLVED")
                    .first()
                )
                if not exists:
                    delay_min = max(1, int((now - due).total_seconds() // 60))
                    db.add(
                        SLAViolation(
                            organization_id=t.organization_id,
                            branch_id=t.branch_id,
                            ticket_id=t.id,
                            stage_name="SUPPORT_RESPONSE",
                            deadline_at=due,
                            breached_at=now,
                            delay_minutes=delay_min,
                            severity="MEDIUM",
                            status="OPEN",
                            delay_reason=f"Support ticket {t.ticket_code} exceeded response SLA",
                        )
                    )
                    created += 1

        db.commit()
        return {"evaluated_parcels": len(active_parcels), "new_violations_created": created}

    @staticmethod
    def list_violations(db: Session, actor: User, scoped_org_id: Optional[int] = None) -> List[Dict[str, Any]]:
        _assert_staff(actor)
        q = db.query(SLAViolation)
        eff_org = scoped_org_id if actor.role == UserRole.SUPER_ADMIN else actor.organization_id
        if eff_org:
            q = q.filter(SLAViolation.organization_id == eff_org)
        rows = q.order_by(SLAViolation.created_at.desc()).limit(100).all()
        return [
            {
                "id": v.id,
                "parcel_id": v.parcel_id,
                "ticket_id": v.ticket_id,
                "stage_name": v.stage_name,
                "deadline_at": v.deadline_at.isoformat() if v.deadline_at else None,
                "breached_at": v.breached_at.isoformat() if v.breached_at else None,
                "delay_minutes": v.delay_minutes,
                "severity": v.severity,
                "status": v.status,
                "delay_reason": v.delay_reason,
                "resolution_notes": v.resolution_notes,
            }
            for v in rows
        ]

    @staticmethod
    def resolve_violation(db: Session, actor: User, violation_id: int, resolution_notes: str) -> Dict[str, Any]:
        _assert_manager(actor)
        v = db.query(SLAViolation).filter(SLAViolation.id == violation_id).first()
        if not v:
            raise HTTPException(status_code=404, detail="SLA violation record not found.")
        if actor.role != UserRole.SUPER_ADMIN and v.organization_id != actor.organization_id:
            raise HTTPException(status_code=403, detail="Unauthorized SLA violation access.")
        v.status = "RESOLVED"
        v.resolved_at = datetime.now(timezone.utc)
        v.resolution_notes = resolution_notes
        db.commit()
        return {"id": v.id, "status": v.status, "resolution_notes": v.resolution_notes}

    @staticmethod
    def get_performance_metrics(db: Session, actor: User, scoped_org_id: Optional[int] = None) -> Dict[str, Any]:
        _assert_staff(actor)
        eff_org = scoped_org_id if actor.role == UserRole.SUPER_ADMIN else actor.organization_id
        pq = db.query(Parcel)
        if eff_org:
            pq = pq.filter(Parcel.booking_organization_id == eff_org)
        parcels = pq.all()
        total = len(parcels)
        delivered = [p for p in parcels if p.delivery_status == ParcelStatus.DELIVERED]
        on_time_del = [
            p
            for p in delivered
            if p.expected_delivery_date and p.actual_delivery_date and _ensure_utc(p.actual_delivery_date) <= _ensure_utc(p.expected_delivery_date)
        ]
        durations_hrs = [
            max(0.0, (_ensure_utc(p.actual_delivery_date) - _ensure_utc(p.booking_date)).total_seconds() / 3600.0)
            for p in delivered
            if p.actual_delivery_date and p.booking_date
        ]
        failed = sum(1 for p in parcels if p.delivery_status == ParcelStatus.DELIVERY_FAILED)
        returns = sum(1 for p in parcels if p.delivery_status in {ParcelStatus.RETURN_TO_ORIGIN, ParcelStatus.RETURN_IN_TRANSIT, ParcelStatus.RETURNED_TO_SENDER})
        open_violations = db.query(SLAViolation).filter(
            *( [SLAViolation.organization_id == eff_org] if eff_org else [] ),
            SLAViolation.status != "RESOLVED",
        ).count()
        return {
            "total_shipments": total,
            "delivered_count": len(delivered),
            "on_time_delivery_rate_pct": round((len(on_time_del) / len(delivered)) * 100.0, 1) if delivered else None,
            "avg_delivery_duration_hours": round(sum(durations_hrs) / len(durations_hrs), 2) if durations_hrs else None,
            "failed_delivery_rate_pct": round((failed / total) * 100.0, 1) if total else 0.0,
            "return_rate_pct": round((returns / total) * 100.0, 1) if total else 0.0,
            "open_sla_violations": open_violations,
        }


# ---------------------------------------------------------------------------
# 3. Employee Shifts, Leaves & Attendance
# ---------------------------------------------------------------------------


class WorkforceService:
    @staticmethod
    def list_shifts(db: Session, actor: User, employee_id: Optional[int] = None, scoped_org_id: Optional[int] = None) -> List[Dict[str, Any]]:
        _assert_staff(actor)
        q = db.query(EmployeeShift)
        eff_org = scoped_org_id if actor.role == UserRole.SUPER_ADMIN else actor.organization_id
        if actor.role == UserRole.DELIVERY_AGENT:
            q = q.filter(EmployeeShift.employee_id == actor.id)
        elif eff_org:
            q = q.filter(EmployeeShift.organization_id == eff_org)
        if employee_id:
            q = q.filter(EmployeeShift.employee_id == employee_id)
        rows = q.order_by(EmployeeShift.shift_date.desc(), EmployeeShift.id.desc()).limit(100).all()
        return [
            {
                "id": s.id,
                "employee_id": s.employee_id,
                "branch_id": s.branch_id,
                "shift_date": s.shift_date.isoformat(),
                "shift_name": s.shift_name,
                "start_time": s.start_time,
                "end_time": s.end_time,
                "status": s.status,
            }
            for s in rows
        ]

    @staticmethod
    def create_shift(
        db: Session,
        actor: User,
        *,
        employee_id: int,
        shift_date: date,
        shift_name: str,
        start_time: str,
        end_time: str,
    ) -> Dict[str, Any]:
        _assert_manager(actor)
        emp = db.query(User).filter(User.id == employee_id, User.is_active == True).first()
        if not emp:
            raise HTTPException(status_code=404, detail="Employee not found.")
        if actor.role != UserRole.SUPER_ADMIN and emp.organization_id != actor.organization_id:
            raise HTTPException(status_code=403, detail="Unauthorized employee access.")
        s = EmployeeShift(
            organization_id=emp.organization_id,
            branch_id=emp.branch_id,
            employee_id=emp.id,
            shift_date=shift_date,
            shift_name=shift_name.strip().upper(),
            start_time=start_time,
            end_time=end_time,
            status="SCHEDULED",
            created_by_id=actor.id,
        )
        emp.shift_start = start_time
        emp.shift_end = end_time
        db.add(s)
        db.commit()
        db.refresh(s)
        return {
            "id": s.id,
            "employee_id": s.employee_id,
            "shift_date": s.shift_date.isoformat(),
            "shift_name": s.shift_name,
            "start_time": s.start_time,
            "end_time": s.end_time,
            "status": s.status,
        }

    @staticmethod
    def request_leave(
        db: Session,
        actor: User,
        *,
        leave_type: str,
        start_date: date,
        end_date: date,
        reason: str,
        employee_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        _assert_staff(actor)
        target_id = employee_id if (employee_id and actor.role != UserRole.DELIVERY_AGENT) else actor.id
        emp = db.query(User).filter(User.id == target_id, User.is_active == True).first()
        if not emp:
            raise HTTPException(status_code=404, detail="Employee not found.")
        if end_date < start_date:
            raise HTTPException(status_code=422, detail="end_date cannot precede start_date.")
        req = EmployeeLeaveRequest(
            organization_id=emp.organization_id,
            branch_id=emp.branch_id,
            employee_id=emp.id,
            leave_type=leave_type.strip().upper(),
            start_date=start_date,
            end_date=end_date,
            reason=reason.strip(),
            status="PENDING",
        )
        db.add(req)
        db.commit()
        db.refresh(req)
        return WorkforceService._serialize_leave(req)

    @staticmethod
    def list_leaves(db: Session, actor: User, scoped_org_id: Optional[int] = None) -> List[Dict[str, Any]]:
        _assert_staff(actor)
        q = db.query(EmployeeLeaveRequest)
        if actor.role == UserRole.DELIVERY_AGENT:
            q = q.filter(EmployeeLeaveRequest.employee_id == actor.id)
        else:
            eff_org = scoped_org_id if actor.role == UserRole.SUPER_ADMIN else actor.organization_id
            if eff_org:
                q = q.filter(EmployeeLeaveRequest.organization_id == eff_org)
        rows = q.order_by(EmployeeLeaveRequest.created_at.desc()).limit(100).all()
        return [WorkforceService._serialize_leave(r) for r in rows]

    @staticmethod
    def review_leave(
        db: Session,
        actor: User,
        leave_id: int,
        *,
        decision: str,
        review_notes: Optional[str] = None,
    ) -> Dict[str, Any]:
        _assert_manager(actor)
        req = db.query(EmployeeLeaveRequest).filter(EmployeeLeaveRequest.id == leave_id).first()
        if not req:
            raise HTTPException(status_code=404, detail="Leave request not found.")
        if actor.role != UserRole.SUPER_ADMIN and req.organization_id != actor.organization_id:
            raise HTTPException(status_code=403, detail="Unauthorized leave review.")

        dec = decision.strip().upper()
        if dec not in {"APPROVE", "REJECT"}:
            raise HTTPException(status_code=422, detail="decision must be APPROVE or REJECT.")
        req.status = "APPROVED" if dec == "APPROVE" else "REJECTED"
        req.reviewed_by_id = actor.id
        req.reviewed_at = datetime.now(timezone.utc)
        req.review_notes = review_notes

        today_d = datetime.now(timezone.utc).date()
        if req.status == "APPROVED" and req.start_date <= today_d <= req.end_date:
            emp = db.query(User).filter(User.id == req.employee_id).first()
            if emp:
                emp.availability_status = "ON_LEAVE"
            pres = db.query(AgentPresence).filter(AgentPresence.user_id == req.employee_id).first()
            if pres:
                pres.availability_state = "UNAVAILABLE"
                pres.is_available = False

        db.commit()
        db.refresh(req)
        return WorkforceService._serialize_leave(req)

    @staticmethod
    def _serialize_leave(r: EmployeeLeaveRequest) -> Dict[str, Any]:
        return {
            "id": r.id,
            "employee_id": r.employee_id,
            "branch_id": r.branch_id,
            "leave_type": r.leave_type,
            "start_date": r.start_date.isoformat(),
            "end_date": r.end_date.isoformat(),
            "reason": r.reason,
            "status": r.status,
            "review_notes": r.review_notes,
        }


# ---------------------------------------------------------------------------
# 4. Vehicle Maintenance, Breakdowns & Emergency Replacement
# ---------------------------------------------------------------------------


class FleetMaintenanceService:
    @staticmethod
    def schedule_maintenance(
        db: Session,
        actor: User,
        *,
        vehicle_id: int,
        maintenance_type: str,
        scheduled_date: date,
        status_value: str = "SCHEDULED",
        odometer_km: Optional[float] = None,
        cost_inr: Decimal = Decimal("0.00"),
        vendor_name: Optional[str] = None,
        notes: Optional[str] = None,
    ) -> Dict[str, Any]:
        _assert_manager(actor)
        veh = db.query(Vehicle).filter(Vehicle.id == vehicle_id, Vehicle.is_active == True).first()
        if not veh:
            raise HTTPException(status_code=404, detail="Vehicle not found.")
        if actor.role != UserRole.SUPER_ADMIN and veh.organization_id != actor.organization_id:
            raise HTTPException(status_code=403, detail="Unauthorized vehicle access.")

        st = status_value.strip().upper()
        rec = VehicleMaintenanceRecord(
            organization_id=veh.organization_id,
            branch_id=veh.branch_id,
            vehicle_id=veh.id,
            maintenance_type=maintenance_type.strip().upper(),
            status=st,
            scheduled_date=scheduled_date,
            completed_date=datetime.now(timezone.utc).date() if st == "COMPLETED" else None,
            odometer_km=odometer_km,
            cost_inr=cost_inr,
            vendor_name=vendor_name,
            notes=notes,
            created_by_id=actor.id,
        )
        db.add(rec)
        if st == "IN_PROGRESS":
            veh.status = VehicleStatus.MAINTENANCE
        db.commit()
        db.refresh(rec)
        return FleetMaintenanceService._serialize_maint(rec, veh)

    @staticmethod
    def list_maintenance(db: Session, actor: User, vehicle_id: Optional[int] = None, scoped_org_id: Optional[int] = None) -> List[Dict[str, Any]]:
        _assert_staff(actor)
        q = db.query(VehicleMaintenanceRecord)
        eff_org = scoped_org_id if actor.role == UserRole.SUPER_ADMIN else actor.organization_id
        if eff_org:
            q = q.filter(VehicleMaintenanceRecord.organization_id == eff_org)
        if vehicle_id:
            q = q.filter(VehicleMaintenanceRecord.vehicle_id == vehicle_id)
        rows = q.order_by(VehicleMaintenanceRecord.scheduled_date.desc(), VehicleMaintenanceRecord.id.desc()).limit(100).all()
        return [FleetMaintenanceService._serialize_maint(r, db.query(Vehicle).filter(Vehicle.id == r.vehicle_id).first()) for r in rows]

    @staticmethod
    def update_maintenance_status(db: Session, actor: User, record_id: int, status_value: str, notes: Optional[str] = None) -> Dict[str, Any]:
        _assert_manager(actor)
        rec = db.query(VehicleMaintenanceRecord).filter(VehicleMaintenanceRecord.id == record_id).first()
        if not rec:
            raise HTTPException(status_code=404, detail="Maintenance record not found.")
        if actor.role != UserRole.SUPER_ADMIN and rec.organization_id != actor.organization_id:
            raise HTTPException(status_code=403, detail="Unauthorized vehicle access.")

        st = status_value.strip().upper()
        rec.status = st
        if notes:
            rec.notes = notes
        veh = db.query(Vehicle).filter(Vehicle.id == rec.vehicle_id).first()
        if veh:
            if st == "IN_PROGRESS":
                veh.status = VehicleStatus.MAINTENANCE
            elif st in {"COMPLETED", "CANCELLED"}:
                rec.completed_date = datetime.now(timezone.utc).date()
                if veh.status == VehicleStatus.MAINTENANCE:
                    veh.status = VehicleStatus.AVAILABLE
        db.commit()
        db.refresh(rec)
        return FleetMaintenanceService._serialize_maint(rec, veh)

    @staticmethod
    def report_breakdown(
        db: Session,
        actor: User,
        *,
        vehicle_id: int,
        description: str,
        severity: str = "HIGH",
        location_text: Optional[str] = None,
        latitude: Optional[float] = None,
        longitude: Optional[float] = None,
        manifest_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        _assert_staff(actor)
        veh = db.query(Vehicle).filter(Vehicle.id == vehicle_id, Vehicle.is_active == True).first()
        if not veh:
            raise HTTPException(status_code=404, detail="Vehicle not found.")
        if actor.role != UserRole.SUPER_ADMIN and veh.organization_id != actor.organization_id:
            raise HTTPException(status_code=403, detail="Unauthorized vehicle breakdown report.")

        veh.status = VehicleStatus.MAINTENANCE
        rep = VehicleBreakdownReport(
            organization_id=veh.organization_id,
            branch_id=veh.branch_id,
            vehicle_id=veh.id,
            driver_id=actor.id,
            manifest_id=manifest_id,
            severity=severity.strip().upper(),
            status="REPORTED",
            location_text=location_text,
            latitude=latitude,
            longitude=longitude,
            description=description.strip(),
        )
        db.add(rep)
        db.commit()
        db.refresh(rep)
        return FleetMaintenanceService._serialize_breakdown(rep)

    @staticmethod
    def list_breakdowns(db: Session, actor: User, scoped_org_id: Optional[int] = None) -> List[Dict[str, Any]]:
        _assert_staff(actor)
        q = db.query(VehicleBreakdownReport)
        eff_org = scoped_org_id if actor.role == UserRole.SUPER_ADMIN else actor.organization_id
        if eff_org:
            q = q.filter(VehicleBreakdownReport.organization_id == eff_org)
        return [FleetMaintenanceService._serialize_breakdown(r) for r in q.order_by(VehicleBreakdownReport.created_at.desc()).limit(100).all()]

    @staticmethod
    def assign_replacement_vehicle(db: Session, actor: User, breakdown_id: int, replacement_vehicle_id: int) -> Dict[str, Any]:
        _assert_manager(actor)
        rep = db.query(VehicleBreakdownReport).filter(VehicleBreakdownReport.id == breakdown_id).first()
        if not rep:
            raise HTTPException(status_code=404, detail="Breakdown report not found.")
        if actor.role != UserRole.SUPER_ADMIN and rep.organization_id != actor.organization_id:
            raise HTTPException(status_code=403, detail="Unauthorized fleet operation.")

        repl = db.query(Vehicle).filter(Vehicle.id == replacement_vehicle_id, Vehicle.is_active == True).first()
        if not repl or repl.organization_id != rep.organization_id:
            raise HTTPException(status_code=404, detail="Replacement vehicle not found in organization.")
        if repl.status != VehicleStatus.AVAILABLE or is_vehicle_under_maintenance(db, repl.id):
            raise HTTPException(status_code=409, detail="Replacement vehicle is unavailable or under maintenance.")

        now = datetime.now(timezone.utc)
        rep.replacement_vehicle_id = repl.id
        rep.replacement_assigned_at = now
        rep.status = "REPLACED"

        # Transfer active delivery assignments & manifests cleanly without mutating parcel custody history
        active_assigns = (
            db.query(DeliveryAssignment)
            .filter(
                DeliveryAssignment.vehicle_id == rep.vehicle_id,
                DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS]),
            )
            .all()
        )
        for a in active_assigns:
            a.vehicle_id = repl.id
            a.notes = (a.notes or "") + f" | Emergency replacement vehicle #{repl.vehicle_number}"
        if rep.manifest_id:
            mf = db.query(LinehaulManifest).filter(LinehaulManifest.id == rep.manifest_id).first()
            if mf:
                mf.vehicle_id = repl.id
        repl.status = VehicleStatus.IN_TRANSIT if (active_assigns or rep.manifest_id) else VehicleStatus.ASSIGNED
        db.commit()
        db.refresh(rep)
        return FleetMaintenanceService._serialize_breakdown(rep)

    @staticmethod
    def _serialize_maint(r: VehicleMaintenanceRecord, veh: Optional[Vehicle]) -> Dict[str, Any]:
        return {
            "id": r.id,
            "vehicle_id": r.vehicle_id,
            "vehicle_number": veh.vehicle_number if veh else None,
            "maintenance_type": r.maintenance_type,
            "status": r.status,
            "scheduled_date": r.scheduled_date.isoformat(),
            "completed_date": r.completed_date.isoformat() if r.completed_date else None,
            "odometer_km": r.odometer_km,
            "cost_inr": float(r.cost_inr or 0),
            "vendor_name": r.vendor_name,
            "notes": r.notes,
        }

    @staticmethod
    def _serialize_breakdown(r: VehicleBreakdownReport) -> Dict[str, Any]:
        return {
            "id": r.id,
            "vehicle_id": r.vehicle_id,
            "driver_id": r.driver_id,
            "manifest_id": r.manifest_id,
            "severity": r.severity,
            "status": r.status,
            "location_text": r.location_text,
            "description": r.description,
            "replacement_vehicle_id": r.replacement_vehicle_id,
            "replacement_assigned_at": r.replacement_assigned_at.isoformat() if r.replacement_assigned_at else None,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }


# ---------------------------------------------------------------------------
# 5. Offline Agent Batch Sync (Idempotent & Conflict-Safe)
# ---------------------------------------------------------------------------


class OfflineSyncService:
    @staticmethod
    def sync_batch(db: Session, actor: User, events: List[Dict[str, Any]]) -> Dict[str, Any]:
        _assert_staff(actor)
        results: List[Dict[str, Any]] = []
        synced = 0
        duplicates = 0
        conflicts = 0
        rejected = 0

        for ev in events:
            client_event_id = str(ev.get("client_event_id") or "").strip() or f"ev-{secrets.token_hex(4)}"
            idem_key = str(ev.get("idempotency_key") or client_event_id).strip()
            event_type = str(ev.get("event_type") or "UNKNOWN").strip().upper()
            payload = ev.get("payload") or {}
            parcel_id = ev.get("parcel_id")

            existing = (
                db.query(OfflineSyncEvent)
                .filter(
                    OfflineSyncEvent.agent_id == actor.id,
                    OfflineSyncEvent.idempotency_key == idem_key,
                )
                .first()
            )
            if existing:
                duplicates += 1
                results.append(
                    {
                        "client_event_id": client_event_id,
                        "idempotency_key": idem_key,
                        "status": "DUPLICATE_IGNORED",
                        "detail": "Event already processed earlier.",
                    }
                )
                continue

            ev_status = "SYNCED"
            detail = "Event validated and synchronized."

            if event_type in {"PICKUP_ARRIVAL", "GPS_PING", "CUSTODY_SCAN_PENDING", "DELIVERY_FAILED_NOTE"}:
                if parcel_id:
                    parcel = db.query(Parcel).filter(Parcel.id == int(parcel_id)).first()
                    if not parcel or (actor.role != UserRole.SUPER_ADMIN and parcel.booking_organization_id != actor.organization_id):
                        ev_status = "REJECTED"
                        detail = "Parcel not found or unauthorized organization."
                        rejected += 1
                    elif parcel.delivery_status in {ParcelStatus.DELIVERED, ParcelStatus.CANCELLED}:
                        ev_status = "CONFLICT"
                        detail = f"Parcel already in terminal state '{parcel.delivery_status.value}'."
                        conflicts += 1
                    else:
                        synced += 1
                else:
                    synced += 1
            else:
                ev_status = "REJECTED"
                detail = f"Unsupported offline event_type '{event_type}'."
                rejected += 1

            rec = OfflineSyncEvent(
                organization_id=actor.organization_id or 1,
                agent_id=actor.id,
                client_event_id=client_event_id,
                idempotency_key=idem_key,
                event_type=event_type,
                parcel_id=int(parcel_id) if parcel_id else None,
                payload_json=json.dumps(payload, default=str),
                status=ev_status,
                result_detail=detail,
            )
            db.add(rec)
            results.append(
                {
                    "client_event_id": client_event_id,
                    "idempotency_key": idem_key,
                    "status": ev_status,
                    "detail": detail,
                }
            )

        db.commit()
        return {
            "total": len(events),
            "synced": synced,
            "duplicates_ignored": duplicates,
            "conflicts": conflicts,
            "rejected": rejected,
            "results": results,
        }

    @staticmethod
    def list_history(db: Session, actor: User) -> List[Dict[str, Any]]:
        _assert_staff(actor)
        q = db.query(OfflineSyncEvent)
        if actor.role == UserRole.DELIVERY_AGENT:
            q = q.filter(OfflineSyncEvent.agent_id == actor.id)
        elif actor.role != UserRole.SUPER_ADMIN:
            q = q.filter(OfflineSyncEvent.organization_id == actor.organization_id)
        rows = q.order_by(OfflineSyncEvent.created_at.desc()).limit(50).all()
        return [
            {
                "id": r.id,
                "client_event_id": r.client_event_id,
                "idempotency_key": r.idempotency_key,
                "event_type": r.event_type,
                "parcel_id": r.parcel_id,
                "status": r.status,
                "result_detail": r.result_detail,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ]


# ---------------------------------------------------------------------------
# 6. Unified Logistics Control Tower Summary
# ---------------------------------------------------------------------------


class ControlTowerService:
    @staticmethod
    def get_summary(
        db: Session,
        actor: User,
        branch_id: Optional[int] = None,
        scoped_org_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        _assert_manager(actor)
        eff_org = scoped_org_id if actor.role == UserRole.SUPER_ADMIN else actor.organization_id
        eff_branch = branch_id or (actor.branch_id if actor.role == UserRole.BRANCH_MANAGER else None)

        pq = db.query(Parcel)
        if eff_org:
            pq = pq.filter(Parcel.booking_organization_id == eff_org)
        if eff_branch:
            pq = pq.filter((Parcel.origin_branch_id == eff_branch) | (Parcel.dest_branch_id == eff_branch))
        parcels = pq.all()

        pres_q = db.query(AgentPresence).filter(AgentPresence.is_online == True)
        veh_q = db.query(Vehicle).filter(Vehicle.is_active == True)
        mf_q = db.query(LinehaulManifest).filter(LinehaulManifest.status.in_([ManifestStatus.DRAFT, ManifestStatus.SEALED, ManifestStatus.IN_TRANSIT]))
        inv_q = db.query(HubInventory).filter(HubInventory.status.in_(["RECEIVED", "SORTED", "STAGED", "BATCHED"]))
        inc_q = db.query(ShipmentIncident).filter(ShipmentIncident.status != "CLOSED")
        sla_q = db.query(SLAViolation).filter(SLAViolation.status != "RESOLVED")
        ret_q = db.query(ReturnRequest).filter(ReturnRequest.status.in_(["REQUESTED", "APPROVED", "REVERSE_PICKUP_ASSIGNED", "IN_TRANSIT", "RECEIVED_AT_ORIGIN"]))
        cod_q = db.query(CODCollection).filter(CODCollection.status != "REMITTED")

        for q, model_cls in (
            (pres_q, AgentPresence),
            (veh_q, Vehicle),
            (mf_q, LinehaulManifest),
            (inv_q, HubInventory),
            (inc_q, ShipmentIncident),
            (sla_q, SLAViolation),
            (ret_q, ReturnRequest),
            (cod_q, CODCollection),
        ):
            if eff_org:
                q = q.filter(model_cls.organization_id == eff_org)

        # Apply org filters cleanly
        if eff_org:
            pres_q = pres_q.filter(AgentPresence.organization_id == eff_org)
            veh_q = veh_q.filter(Vehicle.organization_id == eff_org)
            mf_q = mf_q.filter(LinehaulManifest.organization_id == eff_org)
            inv_q = inv_q.filter(HubInventory.organization_id == eff_org)
            inc_q = inc_q.filter(ShipmentIncident.organization_id == eff_org)
            sla_q = sla_q.filter(SLAViolation.organization_id == eff_org)
            ret_q = ret_q.filter(ReturnRequest.organization_id == eff_org)
            cod_q = cod_q.filter(CODCollection.organization_id == eff_org)

        failed_jobs = db.query(PlatformBackgroundJob).filter(PlatformBackgroundJob.status.in_(["FAILED", "DEAD_LETTER"])).count()
        pending_cod = sum(float(c.collected_merchant_cod_amount or c.expected_merchant_cod_amount or 0) for c in cod_q.all())

        return {
            "scope": {"organization_id": eff_org, "branch_id": eff_branch},
            "shipments": {
                "total": len(parcels),
                "booked": sum(1 for p in parcels if p.delivery_status == ParcelStatus.BOOKED),
                "pending_pickups": sum(1 for p in parcels if p.delivery_status in {ParcelStatus.BOOKED, ParcelStatus.PICKUP_SCHEDULED}),
                "sorting_queue": sum(1 for p in parcels if p.delivery_status in {ParcelStatus.AT_ORIGIN_BRANCH, ParcelStatus.AT_ORIGIN_HUB}),
                "in_transit": sum(1 for p in parcels if p.delivery_status == ParcelStatus.IN_TRANSIT),
                "out_for_delivery": sum(1 for p in parcels if p.delivery_status == ParcelStatus.OUT_FOR_DELIVERY),
                "failed_deliveries": sum(1 for p in parcels if p.delivery_status == ParcelStatus.DELIVERY_FAILED),
                "delivered": sum(1 for p in parcels if p.delivery_status == ParcelStatus.DELIVERED),
            },
            "operations": {
                "hub_inventory_active": inv_q.count(),
                "active_manifests": mf_q.count(),
                "open_returns": ret_q.count(),
                "open_incidents": inc_q.count(),
                "open_sla_breaches": sla_q.count(),
                "pending_cod_inr": round(pending_cod, 2),
                "available_agents": pres_q.filter(AgentPresence.availability_state == "AVAILABLE").count(),
                "online_agents": pres_q.count(),
                "available_vehicles": veh_q.filter(Vehicle.status == VehicleStatus.AVAILABLE).count(),
                "maintenance_vehicles": veh_q.filter(Vehicle.status == VehicleStatus.MAINTENANCE).count(),
                "failed_background_jobs": failed_jobs,
            },
        }
