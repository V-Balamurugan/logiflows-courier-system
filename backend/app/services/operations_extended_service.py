"""Phase 20.9-20.16 Extended Logistics Operations Service:
Warehouse Inventory & Reconciliation, NDR & Rescheduling, Reverse Logistics Returns,
Lost/Damaged Incidents & Claims, and Weight Discrepancy Management.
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
from app.models.custody import CustodyScan
from app.models.customer_ops import ReturnRequest
from app.models.dispatch_network import DeliveryAttempt, HubInventory
from app.models.enums import (
    AssignmentStatus,
    NotificationChannel,
    ParcelStatus,
    PaymentStatus,
    ScanType,
    UserRole,
)
from app.models.finance import Payment, Refund
from app.models.operations_extended import (
    IncidentClaim,
    InventoryReconciliation,
    RescheduleRequest,
    ShipmentIncident,
    WarehouseStorageLocation,
    WeightDiscrepancy,
)
from app.models.parcel import Parcel
from app.models.proof_of_delivery import ProofOfDelivery
from app.models.tracking import TrackingHistory
from app.models.user import User
from app.schemas.finance import RefundActionRequest, RefundRequestCreate
from app.services.audit_service import record_audit_log
from app.services.finance.refund_service import RefundService
from app.services.notification_service import NotificationService


MAX_DELIVERY_ATTEMPTS = 3


def _ensure_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _assert_staff(actor: User, detail: str = "Staff authorization required.") -> None:
    if actor.role in {UserRole.CUSTOMER}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=detail)


def _assert_manager(actor: User, detail: str = "Manager or administrator authorization required.") -> None:
    if actor.role not in {UserRole.SUPER_ADMIN, UserRole.ORG_ADMIN, UserRole.BRANCH_MANAGER}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=detail)


def _resolve_parcel(db: Session, actor: User, tracking_or_id: str | int, *, scoped_org_id: Optional[int] = None) -> Parcel:
    q = db.query(Parcel)
    if isinstance(tracking_or_id, int) or str(tracking_or_id).isdigit():
        parcel = q.filter(Parcel.id == int(tracking_or_id)).first()
    else:
        parcel = q.filter(Parcel.tracking_number == str(tracking_or_id).strip()).first()
    if not parcel:
        raise HTTPException(status_code=404, detail="Parcel not found.")
    if actor.role == UserRole.CUSTOMER:
        if parcel.customer_id != actor.id:
            raise HTTPException(status_code=403, detail="Access denied for this shipment.")
    elif actor.role != UserRole.SUPER_ADMIN:
        org_scope = actor.organization_id
        if org_scope and parcel.booking_organization_id != org_scope and parcel.current_owner_organization_id != org_scope:
            raise HTTPException(status_code=404, detail="Parcel not found.")
    elif scoped_org_id and parcel.booking_organization_id != scoped_org_id:
        raise HTTPException(status_code=404, detail="Parcel not found.")
    return parcel


# ---------------------------------------------------------------------------
# 1. Warehouse Racks/Bins, Dashboard & Physical Inventory Reconciliation
# ---------------------------------------------------------------------------


class WarehouseService:
    @staticmethod
    def list_locations(
        db: Session,
        actor: User,
        branch_id: Optional[int] = None,
        scoped_org_id: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        _assert_staff(actor)
        q = db.query(WarehouseStorageLocation).filter(WarehouseStorageLocation.is_active == True)
        eff_org = scoped_org_id if actor.role == UserRole.SUPER_ADMIN else actor.organization_id
        if eff_org:
            q = q.filter(WarehouseStorageLocation.organization_id == eff_org)
        if branch_id:
            q = q.filter(WarehouseStorageLocation.branch_id == branch_id)
        elif actor.role == UserRole.BRANCH_MANAGER and actor.branch_id:
            q = q.filter(WarehouseStorageLocation.branch_id == actor.branch_id)
        rows = q.order_by(WarehouseStorageLocation.branch_id.asc(), WarehouseStorageLocation.location_code.asc()).all()
        return [
            {
                "id": r.id,
                "organization_id": r.organization_id,
                "branch_id": r.branch_id,
                "zone_code": r.zone_code,
                "rack_code": r.rack_code,
                "bin_code": r.bin_code,
                "location_code": r.location_code,
                "capacity_parcels": r.capacity_parcels,
                "current_occupancy": r.current_occupancy,
                "notes": r.notes,
            }
            for r in rows
        ]

    @staticmethod
    def create_location(
        db: Session,
        actor: User,
        *,
        branch_id: int,
        zone_code: str,
        rack_code: str,
        bin_code: str,
        capacity_parcels: int = 50,
        notes: Optional[str] = None,
    ) -> Dict[str, Any]:
        _assert_manager(actor)
        br = db.query(Branch).filter(Branch.id == branch_id, Branch.is_active == True).first()
        if not br:
            raise HTTPException(status_code=404, detail="Branch/hub not found.")
        if actor.role != UserRole.SUPER_ADMIN and br.organization_id != actor.organization_id:
            raise HTTPException(status_code=403, detail="Cross-organization warehouse configuration denied.")
        if actor.role == UserRole.BRANCH_MANAGER and actor.branch_id and br.id != actor.branch_id:
            raise HTTPException(status_code=403, detail="Branch managers may only configure bins in their own branch.")
        loc_code = f"{zone_code.strip().upper()}-{rack_code.strip().upper()}-{bin_code.strip().upper()}"
        exists = (
            db.query(WarehouseStorageLocation)
            .filter(WarehouseStorageLocation.branch_id == branch_id, WarehouseStorageLocation.location_code == loc_code)
            .first()
        )
        if exists:
            raise HTTPException(status_code=409, detail=f"Storage location {loc_code} already exists in branch.")
        rec = WarehouseStorageLocation(
            organization_id=br.organization_id,
            branch_id=br.id,
            zone_code=zone_code.strip().upper(),
            rack_code=rack_code.strip().upper(),
            bin_code=bin_code.strip().upper(),
            location_code=loc_code,
            capacity_parcels=capacity_parcels,
            current_occupancy=0,
            notes=notes,
        )
        db.add(rec)
        db.commit()
        db.refresh(rec)
        return {
            "id": rec.id,
            "branch_id": rec.branch_id,
            "zone_code": rec.zone_code,
            "rack_code": rec.rack_code,
            "bin_code": rec.bin_code,
            "location_code": rec.location_code,
            "capacity_parcels": rec.capacity_parcels,
            "current_occupancy": rec.current_occupancy,
        }

    @staticmethod
    def get_dashboard(
        db: Session,
        actor: User,
        branch_id: Optional[int] = None,
        scoped_org_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        _assert_staff(actor)
        eff_org = scoped_org_id if actor.role == UserRole.SUPER_ADMIN else actor.organization_id
        eff_branch = branch_id or (actor.branch_id if actor.role == UserRole.BRANCH_MANAGER else None)

        inv_q = db.query(HubInventory).filter(HubInventory.status.in_(["RECEIVED", "SORTED", "STAGED", "BATCHED"]))
        p_q = db.query(Parcel)
        loc_q = db.query(WarehouseStorageLocation).filter(WarehouseStorageLocation.is_active == True)
        if eff_org:
            inv_q = inv_q.filter(HubInventory.organization_id == eff_org)
            p_q = p_q.filter(Parcel.booking_organization_id == eff_org)
            loc_q = loc_q.filter(WarehouseStorageLocation.organization_id == eff_org)
        if eff_branch:
            inv_q = inv_q.filter(HubInventory.hub_id == eff_branch)
            p_q = p_q.filter(Parcel.current_branch_id == eff_branch)
            loc_q = loc_q.filter(WarehouseStorageLocation.branch_id == eff_branch)

        active_inv = inv_q.all()
        branch_parcels = p_q.all()
        locations = loc_q.all()

        now = datetime.now(timezone.utc)
        ageing = {"under_12h": 0, "12h_to_24h": 0, "24h_to_48h": 0, "over_48h": 0}
        delayed_cnt = 0
        damaged_cnt = 0
        returns_cnt = 0
        in_facility_statuses = {
            ParcelStatus.AT_ORIGIN_BRANCH,
            ParcelStatus.AT_ORIGIN_HUB,
            ParcelStatus.SORTED,
            ParcelStatus.AT_DESTINATION_HUB,
            ParcelStatus.AT_DESTINATION_BRANCH,
            ParcelStatus.ON_HOLD,
        }
        in_facility_parcels = [p for p in branch_parcels if p.delivery_status in in_facility_statuses]
        for p in in_facility_parcels:
            ref_ts = _ensure_utc(p.updated_at or p.booking_date) or now
            hrs = max(0.0, (now - ref_ts).total_seconds() / 3600.0)
            if hrs < 12:
                ageing["under_12h"] += 1
            elif hrs < 24:
                ageing["12h_to_24h"] += 1
            elif hrs < 48:
                ageing["24h_to_48h"] += 1
            else:
                ageing["over_48h"] += 1
            exp_dt = _ensure_utc(p.expected_delivery_date)
            if exp_dt and now > exp_dt and p.delivery_status != ParcelStatus.DELIVERED:
                delayed_cnt += 1

        inc_q = db.query(ShipmentIncident).filter(ShipmentIncident.status != "CLOSED")
        if eff_org:
            inc_q = inc_q.filter(ShipmentIncident.organization_id == eff_org)
        if eff_branch:
            inc_q = inc_q.filter(ShipmentIncident.branch_id == eff_branch)
        open_incidents = inc_q.all()
        damaged_cnt = sum(1 for i in open_incidents if i.category == "DAMAGED_PARCEL")
        missing_cnt = sum(1 for i in open_incidents if i.category in {"LOST_PARCEL", "MISSING_FROM_MANIFEST"})

        ret_q = db.query(ReturnRequest).filter(ReturnRequest.status.in_(["REQUESTED", "APPROVED", "IN_TRANSIT", "RECEIVED_AT_ORIGIN"]))
        if eff_org:
            ret_q = ret_q.filter(ReturnRequest.organization_id == eff_org)
        returns_cnt = ret_q.count()

        total_cap = sum(int(l.capacity_parcels or 0) for l in locations)
        total_in_facility = max(len(active_inv), len(in_facility_parcels))
        utilization_pct = round(min(100.0, (total_in_facility / max(total_cap, 1)) * 100.0), 1) if total_cap else 0.0

        return {
            "branch_id": eff_branch,
            "summary": {
                "total_in_facility": total_in_facility,
                "incoming_parcels": sum(1 for p in branch_parcels if p.delivery_status in {ParcelStatus.PICKED_UP, ParcelStatus.IN_TRANSIT}),
                "outgoing_parcels": sum(1 for p in branch_parcels if p.delivery_status in {ParcelStatus.SORTED, ParcelStatus.OUT_FOR_DELIVERY}),
                "pending_sorting": sum(1 for p in branch_parcels if p.delivery_status in {ParcelStatus.AT_ORIGIN_BRANCH, ParcelStatus.AT_ORIGIN_HUB}),
                "ready_for_dispatch": sum(1 for p in branch_parcels if p.delivery_status == ParcelStatus.SORTED),
                "ready_for_last_mile": sum(1 for p in branch_parcels if p.delivery_status == ParcelStatus.AT_DESTINATION_BRANCH),
                "delayed_parcels": delayed_cnt,
                "damaged_parcels": damaged_cnt,
                "return_parcels": returns_cnt,
                "missing_parcels": missing_cnt,
                "storage_capacity_total": total_cap,
                "storage_utilization_pct": utilization_pct,
            },
            "ageing_buckets": ageing,
            "storage_locations": [
                {
                    "id": l.id,
                    "location_code": l.location_code,
                    "zone_code": l.zone_code,
                    "rack_code": l.rack_code,
                    "bin_code": l.bin_code,
                    "capacity_parcels": l.capacity_parcels,
                    "current_occupancy": l.current_occupancy,
                }
                for l in locations
            ],
        }

    @staticmethod
    def reconcile_inventory(
        db: Session,
        actor: User,
        *,
        branch_id: int,
        scanned_tracking_numbers: List[str],
        notes: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Performs physical cycle-count reconciliation WITHOUT mutating custody scan history."""
        _assert_manager(actor)
        br = db.query(Branch).filter(Branch.id == branch_id, Branch.is_active == True).first()
        if not br:
            raise HTTPException(status_code=404, detail="Branch/hub not found.")
        if actor.role != UserRole.SUPER_ADMIN and br.organization_id != actor.organization_id:
            raise HTTPException(status_code=403, detail="Cross-organization reconciliation denied.")

        # Expected in facility from HubInventory + active facility parcels
        inv_rows = (
            db.query(HubInventory, Parcel.tracking_number)
            .join(Parcel, Parcel.id == HubInventory.parcel_id)
            .filter(
                HubInventory.hub_id == branch_id,
                HubInventory.status.in_(["RECEIVED", "SORTED", "STAGED", "BATCHED"]),
            )
            .all()
        )
        expected_set = {tn for _, tn in inv_rows}
        if not expected_set:
            branch_rows = (
                db.query(Parcel.tracking_number)
                .filter(
                    Parcel.current_branch_id == branch_id,
                    Parcel.delivery_status.in_(
                        [
                            ParcelStatus.AT_ORIGIN_BRANCH,
                            ParcelStatus.AT_ORIGIN_HUB,
                            ParcelStatus.SORTED,
                            ParcelStatus.AT_DESTINATION_HUB,
                            ParcelStatus.AT_DESTINATION_BRANCH,
                            ParcelStatus.ON_HOLD,
                        ]
                    ),
                )
                .all()
            )
            expected_set = {tn for (tn,) in branch_rows}

        scanned_set = {str(s).strip() for s in scanned_tracking_numbers if str(s).strip()}
        missing = sorted(expected_set - scanned_set)
        unexpected = sorted(scanned_set - expected_set)
        rec_status = "DISCREPANCY_FOUND" if (missing or unexpected) else "COMPLETED"

        rec = InventoryReconciliation(
            organization_id=br.organization_id,
            branch_id=branch_id,
            reconciled_by_id=actor.id,
            status=rec_status,
            expected_count=len(expected_set),
            scanned_count=len(scanned_set),
            missing_tracking_numbers_json=json.dumps(missing),
            unexpected_tracking_numbers_json=json.dumps(unexpected),
            notes=notes,
            completed_at=datetime.now(timezone.utc),
        )
        db.add(rec)
        record_audit_log(
            db,
            action="WAREHOUSE_INVENTORY_RECONCILED",
            resource_type="InventoryReconciliation",
            resource_id=str(branch_id),
            actor=actor,
            details={"status": rec_status, "expected": len(expected_set), "scanned": len(scanned_set), "missing": len(missing), "unexpected": len(unexpected)},
        )
        db.commit()
        db.refresh(rec)
        return {
            "id": rec.id,
            "branch_id": rec.branch_id,
            "status": rec.status,
            "expected_count": rec.expected_count,
            "scanned_count": rec.scanned_count,
            "missing_tracking_numbers": missing,
            "unexpected_tracking_numbers": unexpected,
            "notes": rec.notes,
            "completed_at": rec.completed_at.isoformat() if rec.completed_at else None,
        }

    @staticmethod
    def list_reconciliations(db: Session, actor: User, branch_id: Optional[int] = None, scoped_org_id: Optional[int] = None) -> List[Dict[str, Any]]:
        _assert_staff(actor)
        q = db.query(InventoryReconciliation)
        eff_org = scoped_org_id if actor.role == UserRole.SUPER_ADMIN else actor.organization_id
        if eff_org:
            q = q.filter(InventoryReconciliation.organization_id == eff_org)
        if branch_id:
            q = q.filter(InventoryReconciliation.branch_id == branch_id)
        rows = q.order_by(InventoryReconciliation.created_at.desc()).limit(30).all()
        return [
            {
                "id": r.id,
                "branch_id": r.branch_id,
                "status": r.status,
                "expected_count": r.expected_count,
                "scanned_count": r.scanned_count,
                "missing_tracking_numbers": json.loads(r.missing_tracking_numbers_json or "[]"),
                "unexpected_tracking_numbers": json.loads(r.unexpected_tracking_numbers_json or "[]"),
                "notes": r.notes,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ]


# ---------------------------------------------------------------------------
# 2. Failed Delivery (NDR) & Rescheduling
# ---------------------------------------------------------------------------


class NDRAndRescheduleService:
    @staticmethod
    def get_ndr_queue(db: Session, actor: User, branch_id: Optional[int] = None, scoped_org_id: Optional[int] = None) -> Dict[str, Any]:
        _assert_staff(actor)
        eff_org = scoped_org_id if actor.role == UserRole.SUPER_ADMIN else actor.organization_id
        eff_branch = branch_id or (actor.branch_id if actor.role == UserRole.BRANCH_MANAGER else None)

        pq = db.query(Parcel).filter(
            Parcel.delivery_status.in_([ParcelStatus.DELIVERY_FAILED, ParcelStatus.PICKUP_FAILED, ParcelStatus.ON_HOLD])
        )
        if eff_org:
            pq = pq.filter(Parcel.booking_organization_id == eff_org)
        if eff_branch:
            pq = pq.filter((Parcel.dest_branch_id == eff_branch) | (Parcel.origin_branch_id == eff_branch))
        parcels = pq.order_by(Parcel.updated_at.desc()).limit(100).all()

        items: List[Dict[str, Any]] = []
        for p in parcels:
            attempts = (
                db.query(DeliveryAttempt)
                .filter(DeliveryAttempt.parcel_id == p.id)
                .order_by(DeliveryAttempt.attempt_number.desc())
                .all()
            )
            pending_resched = (
                db.query(RescheduleRequest)
                .filter(RescheduleRequest.parcel_id == p.id, RescheduleRequest.status == "REQUESTED")
                .first()
            )
            latest = attempts[0] if attempts else None
            items.append(
                {
                    "parcel_id": p.id,
                    "tracking_number": p.tracking_number,
                    "delivery_status": p.delivery_status.value,
                    "receiver_name": p.receiver_name,
                    "receiver_city": p.receiver_city,
                    "receiver_address": p.receiver_address,
                    "dest_branch_id": p.dest_branch_id,
                    "attempt_count": len(attempts),
                    "max_attempts": MAX_DELIVERY_ATTEMPTS,
                    "rto_recommended": len(attempts) >= MAX_DELIVERY_ATTEMPTS,
                    "latest_failure_reason": latest.failure_reason if latest else None,
                    "latest_attempt_at": latest.attempted_at.isoformat() if latest and latest.attempted_at else None,
                    "has_pending_reschedule": pending_resched is not None,
                }
            )
        return {"items": items, "max_delivery_attempts": MAX_DELIVERY_ATTEMPTS}

    @staticmethod
    def handle_ndr_action(
        db: Session,
        actor: User,
        tracking_or_id: str | int,
        *,
        action: str,
        notes: Optional[str] = None,
        corrected_address: Optional[str] = None,
        reassign_agent_id: Optional[int] = None,
        requested_date: Optional[date] = None,
        time_window: str = "AFTERNOON_12_16",
    ) -> Dict[str, Any]:
        _assert_manager(actor)
        parcel = _resolve_parcel(db, actor, tracking_or_id)
        act = action.strip().upper()
        attempts_count = db.query(DeliveryAttempt).filter(DeliveryAttempt.parcel_id == parcel.id).count()

        if act == "CORRECT_ADDRESS":
            if not corrected_address or len(corrected_address.strip()) < 5:
                raise HTTPException(status_code=422, detail="Corrected delivery address must be at least 5 characters.")
            parcel.receiver_address = corrected_address.strip()
            msg = f"Receiver delivery address corrected by {actor.full_name}: {parcel.receiver_address}"
        elif act == "SCHEDULE_REATTEMPT":
            if attempts_count >= MAX_DELIVERY_ATTEMPTS:
                raise HTTPException(
                    status_code=409,
                    detail=f"Maximum delivery attempts ({MAX_DELIVERY_ATTEMPTS}) reached. Initiate Return-to-Origin (INITIATE_RTO) instead.",
                )
            parcel.delivery_status = ParcelStatus.AT_DESTINATION_BRANCH
            if requested_date:
                parcel.expected_delivery_date = datetime.combine(requested_date, datetime.min.time(), tzinfo=timezone.utc)
            msg = f"Delivery reattempt scheduled ({time_window}). {notes or ''}".strip()
        elif act == "HOLD_PARCEL":
            parcel.delivery_status = ParcelStatus.ON_HOLD
            msg = f"Parcel placed on branch hold. {notes or ''}".strip()
        elif act == "REASSIGN_AGENT":
            if not reassign_agent_id:
                raise HTTPException(status_code=422, detail="reassign_agent_id is required.")
            from app.services.assignment_service import AssignmentService
            from app.models.enums import AssignmentType

            # Cancel previous active assignments cleanly so no duplicate active task exists
            active_asgns = (
                db.query(DeliveryAssignment)
                .filter(
                    DeliveryAssignment.parcel_id == parcel.id,
                    DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS]),
                )
                .all()
            )
            for a in active_asgns:
                a.status = AssignmentStatus.CANCELLED
                a.notes = (a.notes or "") + " | Cancelled due to NDR reassignment"
            parcel.delivery_status = ParcelStatus.AT_DESTINATION_BRANCH
            db.flush()
            AssignmentService.assign_parcel_internal(
                db,
                actor=actor,
                parcel_id=parcel.id,
                employee_id=reassign_agent_id,
                assignment_type=AssignmentType.LAST_MILE,
                notes=notes or "NDR Reassignment",
                commit=False,
            )
            msg = f"Last-mile agent reassigned via NDR console (#{reassign_agent_id})."
        elif act == "INITIATE_RTO":
            rto = ReverseLogisticsService.create_return_request(
                db,
                actor,
                tracking_or_id=parcel.tracking_number,
                return_type="RTO_FAILED_DELIVERY",
                reason_code="MAX_ATTEMPTS_OR_NDR_RTO",
                reason_notes=notes or "Initiated via NDR dashboard",
            )
            return {"status": "RTO_INITIATED", "parcel_status": parcel.delivery_status.value, "return_request": rto}
        else:
            raise HTTPException(status_code=422, detail=f"Unsupported NDR action '{action}'.")

        db.add(
            TrackingHistory(
                parcel_id=parcel.id,
                status=parcel.delivery_status,
                location_name=parcel.current_location or parcel.receiver_city,
                remarks=msg,
                employee_id=actor.id,
                source="NDR_MANAGEMENT",
            )
        )
        if parcel.customer_id:
            NotificationService.send(
                db,
                organization_id=parcel.booking_organization_id,
                recipient_phone=parcel.sender_phone,
                recipient_email=parcel.sender_email,
                message_body=msg,
                channel=NotificationChannel.IN_APP,
                target_user_id=parcel.customer_id,
                parcel_id=parcel.id,
                category="DELIVERY_RESCHEDULED" if act != "HOLD_PARCEL" else "NDR_UPDATE",
                title=f"Delivery Update: {parcel.tracking_number}",
            )
        db.commit()
        return {"status": "APPLIED", "action": act, "tracking_number": parcel.tracking_number, "parcel_status": parcel.delivery_status.value}

    @staticmethod
    def create_reschedule_request(
        db: Session,
        actor: User,
        *,
        tracking_or_id: str | int,
        request_type: str,
        requested_date: date,
        time_window: str,
        reason: str,
        updated_address: Optional[str] = None,
    ) -> Dict[str, Any]:
        parcel = _resolve_parcel(db, actor, tracking_or_id)
        if parcel.delivery_status in {ParcelStatus.DELIVERED, ParcelStatus.CANCELLED, ParcelStatus.RETURNED_TO_SENDER}:
            raise HTTPException(status_code=409, detail=f"Cannot reschedule shipment in '{parcel.delivery_status.value}' state.")

        rtype = request_type.strip().upper()
        if rtype not in {"PICKUP", "DELIVERY"}:
            raise HTTPException(status_code=422, detail="request_type must be PICKUP or DELIVERY.")

        # Prevent duplicate open reschedule request
        existing = (
            db.query(RescheduleRequest)
            .filter(
                RescheduleRequest.parcel_id == parcel.id,
                RescheduleRequest.request_type == rtype,
                RescheduleRequest.status == "REQUESTED",
            )
            .first()
        )
        if existing:
            raise HTTPException(status_code=409, detail="An open reschedule request already exists for this shipment.")

        req = RescheduleRequest(
            organization_id=parcel.booking_organization_id,
            parcel_id=parcel.id,
            branch_id=parcel.origin_branch_id if rtype == "PICKUP" else parcel.dest_branch_id,
            requested_by_id=actor.id,
            requester_role=actor.role.value,
            request_type=rtype,
            status="REQUESTED",
            requested_date=requested_date,
            time_window=time_window.strip().upper(),
            reason=reason.strip(),
            updated_address=updated_address.strip() if updated_address else None,
        )
        db.add(req)
        db.commit()
        db.refresh(req)
        return NDRAndRescheduleService._serialize_reschedule(req, parcel)

    @staticmethod
    def list_reschedule_requests(db: Session, actor: User, scoped_org_id: Optional[int] = None) -> List[Dict[str, Any]]:
        q = db.query(RescheduleRequest).join(Parcel, Parcel.id == RescheduleRequest.parcel_id)
        if actor.role == UserRole.CUSTOMER:
            q = q.filter(Parcel.customer_id == actor.id)
        elif actor.role != UserRole.SUPER_ADMIN:
            q = q.filter(RescheduleRequest.organization_id == actor.organization_id)
        elif scoped_org_id:
            q = q.filter(RescheduleRequest.organization_id == scoped_org_id)
        rows = q.order_by(RescheduleRequest.created_at.desc()).limit(100).all()
        return [NDRAndRescheduleService._serialize_reschedule(r, r.parcel) for r in rows]

    @staticmethod
    def review_reschedule_request(
        db: Session,
        actor: User,
        req_id: int,
        *,
        decision: str,
        review_notes: Optional[str] = None,
    ) -> Dict[str, Any]:
        _assert_manager(actor)
        req = db.query(RescheduleRequest).filter(RescheduleRequest.id == req_id).first()
        if not req:
            raise HTTPException(status_code=404, detail="Reschedule request not found.")
        if actor.role != UserRole.SUPER_ADMIN and req.organization_id != actor.organization_id:
            raise HTTPException(status_code=403, detail="Unauthorized reschedule review.")
        if req.status != "REQUESTED":
            raise HTTPException(status_code=409, detail=f"Reschedule request already '{req.status}'.")

        dec = decision.strip().upper()
        if dec not in {"APPROVE", "REJECT"}:
            raise HTTPException(status_code=422, detail="decision must be APPROVE or REJECT.")

        now = datetime.now(timezone.utc)
        req.reviewed_by_id = actor.id
        req.reviewed_at = now
        req.review_notes = review_notes
        parcel = req.parcel

        if dec == "APPROVE":
            req.status = "APPLIED"
            if req.updated_address:
                if req.request_type == "PICKUP":
                    parcel.sender_address = req.updated_address
                else:
                    parcel.receiver_address = req.updated_address
            if req.request_type == "DELIVERY":
                parcel.expected_delivery_date = datetime.combine(req.requested_date, datetime.min.time(), tzinfo=timezone.utc)
                if parcel.delivery_status == ParcelStatus.DELIVERY_FAILED:
                    parcel.delivery_status = ParcelStatus.AT_DESTINATION_BRANCH
            db.add(
                TrackingHistory(
                    parcel_id=parcel.id,
                    status=parcel.delivery_status,
                    location_name=parcel.current_location or parcel.receiver_city,
                    remarks=f"{req.request_type} rescheduled to {req.requested_date.isoformat()} ({req.time_window}). {review_notes or ''}".strip(),
                    employee_id=actor.id,
                    source="RESCHEDULE_APPROVED",
                )
            )
            if parcel.customer_id:
                NotificationService.send(
                    db,
                    organization_id=parcel.booking_organization_id,
                    recipient_phone=parcel.sender_phone,
                    recipient_email=parcel.sender_email,
                    message_body=f"Your {req.request_type.lower()} is scheduled for {req.requested_date.isoformat()} ({req.time_window}).",
                    channel=NotificationChannel.IN_APP,
                    target_user_id=parcel.customer_id,
                    parcel_id=parcel.id,
                    category="DELIVERY_RESCHEDULED",
                    title=f"Reschedule Confirmed: {parcel.tracking_number}",
                )
        else:
            req.status = "REJECTED"

        db.commit()
        db.refresh(req)
        return NDRAndRescheduleService._serialize_reschedule(req, parcel)

    @staticmethod
    def _serialize_reschedule(r: RescheduleRequest, parcel: Optional[Parcel]) -> Dict[str, Any]:
        return {
            "id": r.id,
            "parcel_id": r.parcel_id,
            "tracking_number": parcel.tracking_number if parcel else None,
            "request_type": r.request_type,
            "status": r.status,
            "requested_date": r.requested_date.isoformat() if r.requested_date else None,
            "time_window": r.time_window,
            "reason": r.reason,
            "updated_address": r.updated_address,
            "requester_role": r.requester_role,
            "review_notes": r.review_notes,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }


# ---------------------------------------------------------------------------
# 3. Return-to-Origin & Customer Post-Delivery Reverse Logistics
# ---------------------------------------------------------------------------


class ReverseLogisticsService:
    @staticmethod
    def create_return_request(
        db: Session,
        actor: User,
        *,
        tracking_or_id: str | int,
        return_type: str = "CUSTOMER_RETURN",
        reason_code: str,
        reason_notes: Optional[str] = None,
    ) -> Dict[str, Any]:
        parcel = _resolve_parcel(db, actor, tracking_or_id)
        rtype = return_type.strip().upper()

        if rtype == "CUSTOMER_RETURN":
            if parcel.delivery_status != ParcelStatus.DELIVERED:
                raise HTTPException(
                    status_code=409,
                    detail="Customer post-delivery returns require the shipment to be in DELIVERED status.",
                )
        elif rtype in {"RTO_FAILED_DELIVERY", "OPERATIONAL_EXCEPTION"}:
            _assert_staff(actor, "Only authorized courier staff may initiate operational RTO returns.")
            if parcel.delivery_status in {ParcelStatus.CANCELLED, ParcelStatus.RETURNED_TO_SENDER}:
                raise HTTPException(status_code=409, detail=f"Cannot create RTO from '{parcel.delivery_status.value}'.")
        else:
            raise HTTPException(status_code=422, detail="Unsupported return_type.")

        open_existing = (
            db.query(ReturnRequest)
            .filter(
                ReturnRequest.parcel_id == parcel.id,
                ReturnRequest.status.in_(["REQUESTED", "APPROVED", "REVERSE_PICKUP_ASSIGNED", "IN_TRANSIT", "RECEIVED_AT_ORIGIN"]),
            )
            .first()
        )
        if open_existing:
            raise HTTPException(status_code=409, detail=f"Active return request {open_existing.return_code} already exists.")

        # Preserve immutable snapshot of original delivery/POD history without mutating ProofOfDelivery!
        pod = db.query(ProofOfDelivery).filter(ProofOfDelivery.parcel_id == parcel.id).first()
        delivery_snapshot = {
            "original_status": parcel.delivery_status.value,
            "actual_delivery_date": parcel.actual_delivery_date.isoformat() if parcel.actual_delivery_date else None,
            "pod_id": pod.id if pod else None,
            "pod_recipient": pod.recipient_name if pod else None,
        }

        now = datetime.now(timezone.utc)
        code = f"RET-{now.strftime('%Y%m%d')}-{secrets.token_hex(3).upper()}"
        ret_charge = Decimal("35.00") if rtype == "CUSTOMER_RETURN" else Decimal("0.00")
        refund_amt = Decimal(str(parcel.total_charge or 0)) if parcel.payment_status == PaymentStatus.PAID else Decimal("0.00")

        req = ReturnRequest(
            return_code=code,
            organization_id=parcel.booking_organization_id,
            parcel_id=parcel.id,
            requested_by_id=actor.id,
            return_type=rtype,
            status="APPROVED" if rtype != "CUSTOMER_RETURN" else "REQUESTED",
            reason_code=reason_code.strip().upper(),
            reason_notes=reason_notes,
            pickup_branch_id=parcel.dest_branch_id,
            origin_branch_id=parcel.origin_branch_id,
            approved_by_id=actor.id if rtype != "CUSTOMER_RETURN" else None,
            approved_at=now if rtype != "CUSTOMER_RETURN" else None,
            return_charge_inr=ret_charge,
            refund_amount_inr=refund_amt,
            cod_reversal_required=bool(parcel.is_cod),
            original_delivery_snapshot_json=json.dumps(delivery_snapshot),
        )
        db.add(req)

        if rtype != "CUSTOMER_RETURN" and parcel.delivery_status not in {ParcelStatus.RETURN_TO_ORIGIN, ParcelStatus.RETURN_IN_TRANSIT}:
            parcel.delivery_status = ParcelStatus.RETURN_TO_ORIGIN
            db.add(
                TrackingHistory(
                    parcel_id=parcel.id,
                    status=ParcelStatus.RETURN_TO_ORIGIN,
                    location_name=parcel.current_location or parcel.receiver_city,
                    remarks=f"Return-to-origin initiated ({code}): {reason_code}",
                    employee_id=actor.id,
                    source="REVERSE_LOGISTICS",
                )
            )
        db.commit()
        db.refresh(req)
        return ReverseLogisticsService._serialize(req, parcel)

    @staticmethod
    def list_returns(db: Session, actor: User, scoped_org_id: Optional[int] = None) -> List[Dict[str, Any]]:
        q = db.query(ReturnRequest).join(Parcel, Parcel.id == ReturnRequest.parcel_id)
        if actor.role == UserRole.CUSTOMER:
            q = q.filter(Parcel.customer_id == actor.id)
        elif actor.role == UserRole.DELIVERY_AGENT:
            q = q.filter((ReturnRequest.assigned_agent_id == actor.id) | (ReturnRequest.organization_id == actor.organization_id))
        elif actor.role != UserRole.SUPER_ADMIN:
            q = q.filter(ReturnRequest.organization_id == actor.organization_id)
        elif scoped_org_id:
            q = q.filter(ReturnRequest.organization_id == scoped_org_id)
        rows = q.order_by(ReturnRequest.created_at.desc()).limit(100).all()
        return [ReverseLogisticsService._serialize(r, r.parcel) for r in rows]

    @staticmethod
    def action_return(
        db: Session,
        actor: User,
        return_code: str,
        *,
        action: str,
        assigned_agent_id: Optional[int] = None,
        notes: Optional[str] = None,
        issue_refund: bool = False,
    ) -> Dict[str, Any]:
        req = db.query(ReturnRequest).filter(ReturnRequest.return_code == return_code).first()
        if not req:
            raise HTTPException(status_code=404, detail="Return request not found.")
        if actor.role == UserRole.CUSTOMER:
            raise HTTPException(status_code=403, detail="Only courier personnel may advance return workflows.")
        if actor.role != UserRole.SUPER_ADMIN and req.organization_id != actor.organization_id:
            raise HTTPException(status_code=403, detail="Unauthorized return access.")

        act = action.strip().upper()
        now = datetime.now(timezone.utc)
        parcel = req.parcel

        if act == "APPROVE":
            _assert_manager(actor)
            req.status = "APPROVED"
            req.approved_by_id = actor.id
            req.approved_at = now
        elif act == "REJECT":
            _assert_manager(actor)
            req.status = "REJECTED"
            req.return_proof_notes = notes or "Rejected by branch manager"
        elif act == "ASSIGN_PICKUP":
            _assert_manager(actor)
            if not assigned_agent_id:
                raise HTTPException(status_code=422, detail="assigned_agent_id is required.")
            req.assigned_agent_id = assigned_agent_id
            req.status = "REVERSE_PICKUP_ASSIGNED"
        elif act == "MARK_IN_TRANSIT":
            req.status = "IN_TRANSIT"
            if req.return_type != "CUSTOMER_RETURN":
                parcel.delivery_status = ParcelStatus.RETURN_IN_TRANSIT
            db.add(
                TrackingHistory(
                    parcel_id=parcel.id,
                    status=ParcelStatus.RETURN_IN_TRANSIT if req.return_type != "CUSTOMER_RETURN" else parcel.delivery_status,
                    location_name=parcel.receiver_city,
                    remarks=f"Reverse shipment {req.return_code} in transit back to origin branch. {notes or ''}".strip(),
                    employee_id=actor.id,
                    source="REVERSE_LOGISTICS",
                )
            )
        elif act == "RECEIVE_ORIGIN":
            _assert_staff(actor)
            req.status = "RECEIVED_AT_ORIGIN"
            db.add(
                CustodyScan(
                    parcel_id=parcel.id,
                    scanned_by_id=actor.id,
                    branch_id=req.origin_branch_id,
                    scan_type=ScanType.RETURN_SCAN,
                    new_location=f"{parcel.sender_city} Origin Branch (Return Inward)",
                    notes=f"Reverse logistics inward scan ({req.return_code})",
                )
            )
        elif act == "COMPLETE_HANDOVER":
            _assert_staff(actor)
            req.status = "COMPLETED"
            req.completed_at = now
            req.return_proof_notes = notes or "Returned and handed over to sender"
            # Preserve original completed POD for customer post-delivery return; mark RTO status for undelivered RTO
            if req.return_type != "CUSTOMER_RETURN":
                parcel.delivery_status = ParcelStatus.RETURNED_TO_SENDER
            if issue_refund and req.refund_amount_inr > 0 and req.refund_id is None:
                captured_pay = (
                    db.query(Payment)
                    .filter(Payment.parcel_id == parcel.id, Payment.status == "CAPTURED")
                    .first()
                )
                if captured_pay:
                    refund = RefundService.request_refund(
                        db,
                        actor,
                        RefundRequestCreate(
                            parcel_id=parcel.id,
                            payment_id=captured_pay.id,
                            requested_amount=req.refund_amount_inr,
                            reason=f"Return completed ({req.return_code})",
                            trigger_type="RETURN_REFUND",
                            idempotency_key=f"ret-refund-{req.return_code}",
                        ),
                    )
                    req.refund_id = refund.id
            db.add(
                TrackingHistory(
                    parcel_id=parcel.id,
                    status=ParcelStatus.RETURNED_TO_SENDER if req.return_type != "CUSTOMER_RETURN" else parcel.delivery_status,
                    location_name=parcel.sender_city,
                    remarks=f"Reverse return {req.return_code} completed: {req.return_proof_notes}",
                    employee_id=actor.id,
                    source="REVERSE_LOGISTICS",
                )
            )
        else:
            raise HTTPException(status_code=422, detail=f"Unsupported return action '{action}'.")

        if parcel.customer_id:
            NotificationService.send(
                db,
                organization_id=parcel.booking_organization_id,
                recipient_phone=parcel.sender_phone,
                recipient_email=parcel.sender_email,
                message_body=f"Return status updated to {req.status} for {parcel.tracking_number}.",
                channel=NotificationChannel.IN_APP,
                target_user_id=parcel.customer_id,
                parcel_id=parcel.id,
                category="RETURN_UPDATE",
                title=f"Return {req.return_code}: {req.status}",
            )
        db.commit()
        db.refresh(req)
        return ReverseLogisticsService._serialize(req, parcel)

    @staticmethod
    def _serialize(r: ReturnRequest, parcel: Optional[Parcel]) -> Dict[str, Any]:
        return {
            "id": r.id,
            "return_code": r.return_code,
            "parcel_id": r.parcel_id,
            "tracking_number": parcel.tracking_number if parcel else None,
            "return_type": r.return_type,
            "status": r.status,
            "reason_code": r.reason_code,
            "reason_notes": r.reason_notes,
            "assigned_agent_id": r.assigned_agent_id,
            "return_charge_inr": float(r.return_charge_inr or 0),
            "refund_amount_inr": float(r.refund_amount_inr or 0),
            "refund_id": r.refund_id,
            "cod_reversal_required": bool(r.cod_reversal_required),
            "original_delivery_snapshot": json.loads(r.original_delivery_snapshot_json or "{}"),
            "return_proof_notes": r.return_proof_notes,
            "created_at": r.created_at.isoformat() if r.created_at else None,
            "completed_at": r.completed_at.isoformat() if r.completed_at else None,
        }


# ---------------------------------------------------------------------------
# 4. Shipment Incidents, Investigations & Compensation Claims
# ---------------------------------------------------------------------------


class IncidentManagementService:
    @staticmethod
    def report_incident(
        db: Session,
        actor: User,
        *,
        tracking_or_id: str | int,
        category: str,
        severity: str,
        description: str,
        evidence_urls: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        _assert_staff(actor, "Only authorized staff may file formal operational incidents.")
        parcel = _resolve_parcel(db, actor, tracking_or_id)
        now = datetime.now(timezone.utc)
        last_scan = (
            db.query(CustodyScan)
            .filter(CustodyScan.parcel_id == parcel.id)
            .order_by(CustodyScan.created_at.desc())
            .first()
        )
        custody_text = (
            f"{last_scan.scan_type.value} @ {last_scan.new_location}"
            if last_scan
            else (parcel.current_location or parcel.sender_city)
        )
        code = f"INC-{now.strftime('%Y%m%d')}-{secrets.token_hex(3).upper()}"
        inc = ShipmentIncident(
            incident_code=code,
            organization_id=parcel.booking_organization_id,
            branch_id=parcel.current_branch_id or parcel.origin_branch_id,
            parcel_id=parcel.id,
            reported_by_id=actor.id,
            category=category.strip().upper(),
            severity=severity.strip().upper(),
            status="REPORTED",
            last_known_custody=custody_text,
            description=description.strip(),
            evidence_json=json.dumps({"urls": evidence_urls or []}),
            liability_approved=False,
        )
        db.add(inc)
        db.commit()
        db.refresh(inc)
        return IncidentManagementService._serialize_incident(inc, parcel, actor)

    @staticmethod
    def list_incidents(db: Session, actor: User, scoped_org_id: Optional[int] = None) -> List[Dict[str, Any]]:
        _assert_staff(actor)
        q = db.query(ShipmentIncident).join(Parcel, Parcel.id == ShipmentIncident.parcel_id)
        eff_org = scoped_org_id if actor.role == UserRole.SUPER_ADMIN else actor.organization_id
        if eff_org:
            q = q.filter(ShipmentIncident.organization_id == eff_org)
        rows = q.order_by(ShipmentIncident.created_at.desc()).limit(100).all()
        return [IncidentManagementService._serialize_incident(i, i.parcel, actor) for i in rows]

    @staticmethod
    def investigate_incident(
        db: Session,
        actor: User,
        incident_code: str,
        *,
        investigator_id: Optional[int] = None,
        status_value: str = "UNDER_INVESTIGATION",
        investigation_notes: Optional[str] = None,
        liability_party: Optional[str] = None,
        approve_liability: bool = False,
        resolution_summary: Optional[str] = None,
    ) -> Dict[str, Any]:
        _assert_manager(actor)
        inc = db.query(ShipmentIncident).filter(ShipmentIncident.incident_code == incident_code).first()
        if not inc:
            raise HTTPException(status_code=404, detail="Incident not found.")
        if actor.role != UserRole.SUPER_ADMIN and inc.organization_id != actor.organization_id:
            raise HTTPException(status_code=403, detail="Unauthorized incident access.")

        if investigator_id is not None:
            inc.investigator_id = investigator_id
        if investigation_notes is not None:
            inc.investigation_notes = investigation_notes
        if liability_party is not None:
            if not approve_liability:
                raise HTTPException(
                    status_code=422,
                    detail="Liability attribution requires explicit investigation approval (approve_liability=true).",
                )
            inc.liability_party = liability_party.strip().upper()
            inc.liability_approved = True

        st = status_value.strip().upper()
        inc.status = st
        if st in {"RESOLVED", "CLOSED"}:
            inc.resolved_at = datetime.now(timezone.utc)
            if resolution_summary:
                inc.resolution_summary = resolution_summary
        db.commit()
        db.refresh(inc)
        return IncidentManagementService._serialize_incident(inc, inc.parcel, actor)

    @staticmethod
    def submit_claim(
        db: Session,
        actor: User,
        incident_code: str,
        *,
        claimed_amount_inr: Decimal,
        justification: str,
    ) -> Dict[str, Any]:
        inc = db.query(ShipmentIncident).filter(ShipmentIncident.incident_code == incident_code).first()
        if not inc:
            raise HTTPException(status_code=404, detail="Incident not found.")
        if actor.role != UserRole.SUPER_ADMIN and actor.role != UserRole.CUSTOMER and inc.organization_id != actor.organization_id:
            raise HTTPException(status_code=403, detail="Unauthorized incident claim access.")
        if claimed_amount_inr <= 0:
            raise HTTPException(status_code=422, detail="claimed_amount_inr must be > 0.")

        now = datetime.now(timezone.utc)
        claim = IncidentClaim(
            claim_code=f"CLM-{now.strftime('%Y%m%d')}-{secrets.token_hex(3).upper()}",
            incident_id=inc.id,
            organization_id=inc.organization_id,
            parcel_id=inc.parcel_id,
            claimant_id=actor.id,
            claimed_amount_inr=claimed_amount_inr,
            approved_amount_inr=Decimal("0.00"),
            status="SUBMITTED",
            justification=justification.strip(),
        )
        db.add(claim)
        db.commit()
        db.refresh(claim)
        return IncidentManagementService._serialize_claim(claim)

    @staticmethod
    def adjudicate_claim(
        db: Session,
        actor: User,
        claim_code: str,
        *,
        decision: str,
        approved_amount_inr: Decimal = Decimal("0.00"),
        review_notes: Optional[str] = None,
    ) -> Dict[str, Any]:
        _assert_manager(actor)
        claim = db.query(IncidentClaim).filter(IncidentClaim.claim_code == claim_code).first()
        if not claim:
            raise HTTPException(status_code=404, detail="Compensation claim not found.")
        if actor.role != UserRole.SUPER_ADMIN and claim.organization_id != actor.organization_id:
            raise HTTPException(status_code=403, detail="Unauthorized claim adjudication.")
        if claim.status in {"APPROVED", "REJECTED", "PAID"}:
            raise HTTPException(status_code=409, detail=f"Claim already '{claim.status}'.")

        dec = decision.strip().upper()
        now = datetime.now(timezone.utc)
        claim.reviewed_by_id = actor.id
        claim.reviewed_at = now
        claim.review_notes = review_notes

        if dec == "APPROVE":
            if approved_amount_inr <= 0 or approved_amount_inr > claim.claimed_amount_inr:
                raise HTTPException(status_code=422, detail="approved_amount_inr must be > 0 and <= claimed amount.")
            claim.approved_amount_inr = approved_amount_inr
            claim.status = "APPROVED"
            # Optionally link sandbox refund when a captured payment exists
            captured_pay = (
                db.query(Payment)
                .filter(Payment.parcel_id == claim.parcel_id, Payment.status == "CAPTURED")
                .first()
            )
            if captured_pay and Decimal(str(captured_pay.captured_amount or 0)) >= approved_amount_inr:
                try:
                    ref = RefundService.request_refund(
                        db,
                        actor,
                        RefundRequestCreate(
                            parcel_id=claim.parcel_id,
                            payment_id=captured_pay.id,
                            requested_amount=approved_amount_inr,
                            reason=f"Incident compensation {claim.claim_code}",
                            trigger_type="COMPENSATION",
                            idempotency_key=f"clm-ref-{claim.claim_code}",
                        ),
                    )
                    claim.refund_id = ref.id
                except HTTPException:
                    pass
        elif dec == "REJECT":
            claim.status = "REJECTED"
        else:
            raise HTTPException(status_code=422, detail="decision must be APPROVE or REJECT.")

        db.commit()
        db.refresh(claim)
        return IncidentManagementService._serialize_claim(claim)

    @staticmethod
    def _serialize_incident(inc: ShipmentIncident, parcel: Optional[Parcel], actor: User) -> Dict[str, Any]:
        # Mask internal investigator notes/evidence from delivery agents unless assigned
        show_sensitive = actor.role in {UserRole.SUPER_ADMIN, UserRole.ORG_ADMIN, UserRole.BRANCH_MANAGER} or inc.investigator_id == actor.id
        return {
            "id": inc.id,
            "incident_code": inc.incident_code,
            "parcel_id": inc.parcel_id,
            "tracking_number": parcel.tracking_number if parcel else None,
            "category": inc.category,
            "severity": inc.severity,
            "status": inc.status,
            "last_known_custody": inc.last_known_custody,
            "description": inc.description,
            "investigator_id": inc.investigator_id,
            "investigation_notes": inc.investigation_notes if show_sensitive else None,
            "evidence": json.loads(inc.evidence_json or "{}") if show_sensitive else {},
            "liability_party": inc.liability_party,
            "liability_approved": bool(inc.liability_approved),
            "resolution_summary": inc.resolution_summary,
            "claims": [IncidentManagementService._serialize_claim(c) for c in (inc.claims or [])],
            "created_at": inc.created_at.isoformat() if inc.created_at else None,
        }

    @staticmethod
    def _serialize_claim(c: IncidentClaim) -> Dict[str, Any]:
        return {
            "id": c.id,
            "claim_code": c.claim_code,
            "incident_id": c.incident_id,
            "parcel_id": c.parcel_id,
            "claimed_amount_inr": float(c.claimed_amount_inr or 0),
            "approved_amount_inr": float(c.approved_amount_inr or 0),
            "status": c.status,
            "justification": c.justification,
            "review_notes": c.review_notes,
            "refund_id": c.refund_id,
        }


# ---------------------------------------------------------------------------
# 5. Weight Discrepancies
# ---------------------------------------------------------------------------


class WeightDiscrepancyService:
    @staticmethod
    def record_discrepancy(
        db: Session,
        actor: User,
        *,
        tracking_or_id: str | int,
        measured_weight_kg: float,
        evidence_notes: Optional[str] = None,
    ) -> Dict[str, Any]:
        _assert_staff(actor)
        parcel = _resolve_parcel(db, actor, tracking_or_id)
        if measured_weight_kg <= 0:
            raise HTTPException(status_code=422, detail="measured_weight_kg must be > 0.")

        declared = float(parcel.weight_kg or 0.5)
        volumetric = float(
            parcel.volumetric_weight_kg
            or ((parcel.length_cm or 20) * (parcel.width_cm or 15) * (parcel.height_cm or 10) / 5000.0)
        )
        chargeable = max(measured_weight_kg, volumetric)
        old_chargeable = max(declared, volumetric)
        extra_kg = max(0.0, round(chargeable - old_chargeable, 3))
        extra_inr = Decimal(str(round(extra_kg * 25.0 * 1.18, 2))) if extra_kg > 0.05 else Decimal("0.00")

        rec = WeightDiscrepancy(
            organization_id=parcel.booking_organization_id,
            parcel_id=parcel.id,
            branch_id=parcel.current_branch_id or parcel.origin_branch_id,
            recorded_by_id=actor.id,
            declared_weight_kg=round(declared, 2),
            measured_weight_kg=round(measured_weight_kg, 2),
            volumetric_weight_kg=round(volumetric, 2),
            chargeable_weight_kg=round(chargeable, 2),
            additional_charge_inr=extra_inr,
            evidence_notes=evidence_notes,
            status="DETECTED",
        )
        db.add(rec)
        db.commit()
        db.refresh(rec)
        return WeightDiscrepancyService._serialize(rec, parcel)

    @staticmethod
    def list_discrepancies(db: Session, actor: User, scoped_org_id: Optional[int] = None) -> List[Dict[str, Any]]:
        q = db.query(WeightDiscrepancy).join(Parcel, Parcel.id == WeightDiscrepancy.parcel_id)
        if actor.role == UserRole.CUSTOMER:
            q = q.filter(Parcel.customer_id == actor.id)
        elif actor.role != UserRole.SUPER_ADMIN:
            q = q.filter(WeightDiscrepancy.organization_id == actor.organization_id)
        elif scoped_org_id:
            q = q.filter(WeightDiscrepancy.organization_id == scoped_org_id)
        rows = q.order_by(WeightDiscrepancy.created_at.desc()).limit(100).all()
        return [WeightDiscrepancyService._serialize(r, r.parcel) for r in rows]

    @staticmethod
    def dispute_discrepancy(db: Session, actor: User, disc_id: int, reason: str) -> Dict[str, Any]:
        rec = db.query(WeightDiscrepancy).filter(WeightDiscrepancy.id == disc_id).first()
        if not rec:
            raise HTTPException(status_code=404, detail="Weight discrepancy record not found.")
        parcel = _resolve_parcel(db, actor, rec.parcel_id)
        rec.status = "DISPUTED"
        rec.disputed_by_id = actor.id
        rec.dispute_reason = reason.strip()
        db.commit()
        db.refresh(rec)
        return WeightDiscrepancyService._serialize(rec, parcel)

    @staticmethod
    def review_discrepancy(db: Session, actor: User, disc_id: int, decision: str) -> Dict[str, Any]:
        _assert_manager(actor)
        rec = db.query(WeightDiscrepancy).filter(WeightDiscrepancy.id == disc_id).first()
        if not rec:
            raise HTTPException(status_code=404, detail="Weight discrepancy record not found.")
        if actor.role != UserRole.SUPER_ADMIN and rec.organization_id != actor.organization_id:
            raise HTTPException(status_code=403, detail="Unauthorized weight discrepancy access.")

        dec = decision.strip().upper()
        if dec not in {"APPROVE", "WAIVE", "SETTLE"}:
            raise HTTPException(status_code=422, detail="decision must be APPROVE, WAIVE, or SETTLE.")
        rec.status = "APPROVED" if dec == "APPROVE" else ("WAIVED" if dec == "WAIVE" else "SETTLED")
        rec.reviewed_by_id = actor.id
        rec.reviewed_at = datetime.now(timezone.utc)
        if dec == "WAIVE":
            rec.additional_charge_inr = Decimal("0.00")
        db.commit()
        db.refresh(rec)
        return WeightDiscrepancyService._serialize(rec, rec.parcel)

    @staticmethod
    def _serialize(r: WeightDiscrepancy, parcel: Optional[Parcel]) -> Dict[str, Any]:
        return {
            "id": r.id,
            "parcel_id": r.parcel_id,
            "tracking_number": parcel.tracking_number if parcel else None,
            "declared_weight_kg": r.declared_weight_kg,
            "measured_weight_kg": r.measured_weight_kg,
            "volumetric_weight_kg": r.volumetric_weight_kg,
            "chargeable_weight_kg": r.chargeable_weight_kg,
            "additional_charge_inr": float(r.additional_charge_inr or 0),
            "evidence_notes": r.evidence_notes,
            "status": r.status,
            "dispute_reason": r.dispute_reason,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
