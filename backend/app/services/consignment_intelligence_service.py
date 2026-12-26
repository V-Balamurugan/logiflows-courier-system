"""Intelligent Consignment Detail Service unifying lifecycle, custody, GPS tracking, hub/linehaul ops, finance & timeline."""
from __future__ import annotations

from datetime import datetime, timezone
import json
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.models.assignment import DeliveryAssignment
from app.models.audit_log import AuditLog
from app.models.auto_dispatch import DispatchOffer, DispatchRequest
from app.models.branch import Branch
from app.models.custody import CustodyScan
from app.models.dispatch_network import (
    AgentPresence,
    AssignmentOffer,
    DeliveryAttempt,
    GeofenceEvent,
    HubInventory,
    PickupRequest,
    ShipmentJourney,
    ShipmentLeg,
)
from app.models.ecosystem import Invoice
from app.models.enums import (
    AssignmentStatus,
    AssignmentType,
    ManifestItemStatus,
    ManifestStatus,
    ParcelStatus,
    PaymentStatus,
    UserRole,
)
from app.models.finance import (
    CODCollection,
    CashCollection,
    Payment,
    Quotation,
    Refund,
)
from app.models.lifecycle import CustodyHandover, OperationalException
from app.models.linehaul import (
    DispatchBatch,
    DispatchBatchItem,
    LinehaulManifest,
    LinehaulManifestItem,
    TransferDiscrepancy,
)
from app.models.ml import MLShipmentPrediction
from app.models.organization import Organization
from app.models.parcel import Parcel
from app.models.proof_of_delivery import ProofOfDelivery
from app.models.telemetry import DriverLocation
from app.models.tracking import TrackingHistory
from app.models.user import User
from app.models.vehicle import Vehicle
from app.services.agent_operations_service import compute_gps_freshness
from app.services.custody_service import CustodyService
from app.services.gpfd.presence_service import ensure_utc
from app.services.identity_enrichment import format_employee_identity, resolve_branch_label
from app.services.lifecycle_service import LifecycleService


def _iso(dt: Optional[datetime]) -> Optional[str]:
    u = ensure_utc(dt)
    return u.isoformat() if u else None


def _mask_phone(phone: Optional[str]) -> Optional[str]:
    if not phone:
        return None
    s = str(phone).strip()
    if len(s) <= 4:
        return "****"
    return f"{'*' * max(4, len(s) - 4)}{s[-4:]}"


def _mask_email(email: Optional[str]) -> Optional[str]:
    if not email or "@" not in email:
        return None
    local, domain = email.split("@", 1)
    prefix = local[0] if local else "*"
    return f"{prefix}***@{domain}"


def _safe_json_loads(raw: Optional[str], default: Any = None) -> Any:
    if not raw:
        return default
    try:
        return json.loads(raw)
    except Exception:
        return default


def _serialize_branch_brief(branch: Optional[Branch]) -> Optional[Dict[str, Any]]:
    if not branch:
        return None
    return {
        "id": branch.id,
        "branch_code": branch.branch_code,
        "branch_name": branch.branch_name,
        "label": resolve_branch_label(branch),
        "is_hub": bool(branch.is_hub),
        "hub_type": branch.hub_type,
        "facility_type": branch.facility_type or ("HUB" if branch.is_hub else "BRANCH"),
        "city": branch.city,
        "district": branch.district,
        "state": branch.state,
        "pincode": branch.pincode,
        "address": branch.address,
        "latitude": branch.latitude,
        "longitude": branch.longitude,
        "operating_status": branch.operating_status.value if branch.operating_status else None,
        "is_active": bool(branch.is_active),
    }


def _serialize_user_brief(user: Optional[User]) -> Optional[Dict[str, Any]]:
    if not user:
        return None
    ident = format_employee_identity(user)
    return {
        "id": user.id,
        "name": ident["name"],
        "employee_code": ident["employee_code"],
        "display": ident["display"],
        "role": user.role.value if user.role else None,
        "operational_role": getattr(user, "operational_role", None),
        "branch_id": user.branch_id,
    }


def _serialize_vehicle_brief(vehicle: Optional[Vehicle]) -> Optional[Dict[str, Any]]:
    if not vehicle:
        return None
    return {
        "id": vehicle.id,
        "vehicle_number": vehicle.vehicle_number,
        "vehicle_type": vehicle.vehicle_type.value if vehicle.vehicle_type else None,
        "max_weight_kg": vehicle.max_weight_kg,
        "max_volume_cbm": vehicle.max_volume_cbm,
        "status": vehicle.status.value if vehicle.status else None,
        "branch_id": vehicle.branch_id,
    }


class ConsignmentIntelligenceService:
    """Builds the authoritative single-payload Consignment Intelligence response."""

    @classmethod
    def _resolve_and_authorize_parcel(
        cls,
        db: Session,
        current_user: User,
        tracking_or_id: str,
    ) -> Tuple[Parcel, bool, bool]:
        """Resolve parcel by tracking_number or numeric ID and enforce RBAC + tenant + agent scope.

        Returns `(parcel, can_view_sender_contact, can_view_receiver_contact)`.
        """
        key = (tracking_or_id or "").strip()
        parcel: Optional[Parcel] = (
            db.query(Parcel).filter(Parcel.tracking_number == key).first()
        )
        if not parcel and key.isdigit():
            parcel = db.query(Parcel).filter(Parcel.id == int(key)).first()
        if not parcel:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Consignment not found")

        role = current_user.role
        orig_org = parcel.origin_branch.organization_id if parcel.origin_branch else None
        dest_org = parcel.dest_branch.organization_id if parcel.dest_branch else None
        parcel_orgs = {
            oid
            for oid in (
                parcel.current_owner_organization_id,
                parcel.booking_organization_id,
                orig_org,
                dest_org,
            )
            if oid is not None
        }

        if role == UserRole.SUPER_ADMIN:
            return parcel, True, True

        if role == UserRole.CUSTOMER:
            is_owner = (
                parcel.customer_id == current_user.id
                or (
                    current_user.email
                    and parcel.sender_email
                    and parcel.sender_email.lower() == current_user.email.lower()
                )
            )
            if not is_owner:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Consignment not found")
            return parcel, True, False

        if not current_user.organization_id or current_user.organization_id not in parcel_orgs:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Consignment not found")

        if role == UserRole.ORG_ADMIN:
            return parcel, True, True

        if role == UserRole.BRANCH_MANAGER:
            if current_user.branch_id:
                parcel_branches = {
                    bid
                    for bid in (
                        parcel.origin_branch_id,
                        parcel.dest_branch_id,
                        parcel.origin_hub_id,
                        parcel.dest_hub_id,
                        parcel.current_branch_id,
                    )
                    if bid is not None
                }
                if current_user.branch_id not in parcel_branches:
                    # Also check if a manifest/leg passes through this manager's branch
                    on_leg = (
                        db.query(ShipmentLeg.id)
                        .join(ShipmentJourney, ShipmentLeg.journey_id == ShipmentJourney.id)
                        .filter(
                            ShipmentJourney.parcel_id == parcel.id,
                            or_(
                                ShipmentLeg.origin_branch_id == current_user.branch_id,
                                ShipmentLeg.dest_branch_id == current_user.branch_id,
                            ),
                        )
                        .first()
                    )
                    if not on_leg:
                        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Consignment not found")
            return parcel, True, True

        if role == UserRole.DELIVERY_AGENT:
            active_assign = (
                db.query(DeliveryAssignment)
                .filter(
                    DeliveryAssignment.parcel_id == parcel.id,
                    DeliveryAssignment.employee_id == current_user.id,
                    DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS]),
                )
                .order_by(DeliveryAssignment.id.desc())
                .first()
            )
            any_assign = active_assign or (
                db.query(DeliveryAssignment)
                .filter(
                    DeliveryAssignment.parcel_id == parcel.id,
                    DeliveryAssignment.employee_id == current_user.id,
                )
                .first()
            )
            on_offer = (
                db.query(DispatchOffer.id)
                .filter(
                    DispatchOffer.parcel_id == parcel.id,
                    DispatchOffer.agent_user_id == current_user.id,
                )
                .first()
            ) or (
                db.query(AssignmentOffer.id)
                .filter(
                    AssignmentOffer.parcel_id == parcel.id,
                    AssignmentOffer.agent_id == current_user.id,
                )
                .first()
            )
            on_manifest = (
                db.query(LinehaulManifest.id)
                .join(LinehaulManifestItem, LinehaulManifestItem.manifest_id == LinehaulManifest.id)
                .filter(
                    LinehaulManifestItem.parcel_id == parcel.id,
                    LinehaulManifest.driver_id == current_user.id,
                )
                .first()
            )
            same_branch = (
                current_user.branch_id is not None
                and current_user.branch_id
                in {
                    parcel.origin_branch_id,
                    parcel.dest_branch_id,
                    parcel.current_branch_id,
                    parcel.origin_hub_id,
                    parcel.dest_hub_id,
                }
            )
            if not (any_assign or on_offer or on_manifest or parcel.current_custodian_id == current_user.id or same_branch):
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Consignment not found")

            can_sender = bool(active_assign and active_assign.assignment_type == AssignmentType.PICKUP)
            can_receiver = bool(active_assign and active_assign.assignment_type == AssignmentType.LAST_MILE)
            return parcel, can_sender, can_receiver

        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions")

    @classmethod
    def _latest_agent_gps(cls, db: Session, agent_id: Optional[int]) -> Tuple[Optional[float], Optional[float], Optional[datetime], Optional[str], Optional[float]]:
        if not agent_id:
            return None, None, None, None, None
        loc = (
            db.query(DriverLocation)
            .filter(DriverLocation.driver_id == agent_id)
            .order_by(DriverLocation.recorded_at.desc(), DriverLocation.id.desc())
            .first()
        )
        pres = db.query(AgentPresence).filter(AgentPresence.user_id == agent_id).first()

        loc_ts = ensure_utc(loc.recorded_at) if loc else None
        pres_ts = ensure_utc(pres.last_gps_at) if pres else None

        if loc and (pres_ts is None or (loc_ts is not None and loc_ts >= pres_ts)):
            return (
                loc.matched_latitude if loc.matched_latitude is not None else loc.latitude,
                loc.matched_longitude if loc.matched_longitude is not None else loc.longitude,
                loc_ts,
                loc.telemetry_source,
                loc.accuracy_m,
            )
        if pres and pres.current_latitude is not None and pres.current_longitude is not None:
            return (
                pres.current_latitude,
                pres.current_longitude,
                pres_ts,
                "AGENT_PRESENCE_GPS",
                pres.gps_accuracy_m,
            )
        return None, None, None, None, None

    @classmethod
    def _resolve_stage_aware_tracking(
        cls,
        db: Session,
        parcel: Parcel,
        active_assign: Optional[DeliveryAssignment],
        active_manifest: Optional[LinehaulManifest],
        active_manifest_item: Optional[LinehaulManifestItem],
        pod: Optional[ProofOfDelivery],
        now: datetime,
    ) -> Dict[str, Any]:
        """Strictly bind live tracking coordinates & source to physical custody stage (never stale unloaded truck GPS)."""
        st = parcel.delivery_status

        if st == ParcelStatus.DELIVERED:
            lat = pod.latitude if (pod and pod.latitude is not None) else parcel.dest_latitude
            lng = pod.longitude if (pod and pod.longitude is not None) else parcel.dest_longitude
            return {
                "source_type": "PROOF_OF_DELIVERY",
                "source_label": "Delivered — Verified Drop Location",
                "latitude": lat,
                "longitude": lng,
                "accuracy_m": None,
                "last_gps_at": _iso(pod.delivered_at if pod else parcel.actual_delivery_date),
                "freshness": {"status": "COMPLETED", "age_seconds": None, "label": "Delivered"},
                "entity_id": pod.driver_id if pod else None,
                "vehicle_id": None,
            }

        if st in {ParcelStatus.OUT_FOR_DELIVERY, ParcelStatus.DELIVERY_FAILED}:
            lm_assign = (
                active_assign
                if (active_assign and active_assign.assignment_type == AssignmentType.LAST_MILE)
                else (
                    db.query(DeliveryAssignment)
                    .filter(
                        DeliveryAssignment.parcel_id == parcel.id,
                        DeliveryAssignment.assignment_type == AssignmentType.LAST_MILE,
                        DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS]),
                    )
                    .order_by(DeliveryAssignment.id.desc())
                    .first()
                )
            )
            agent_id = lm_assign.employee_id if lm_assign else parcel.current_custodian_id
            lat, lng, ts, src, acc = cls._latest_agent_gps(db, agent_id)
            agent = db.query(User).filter(User.id == agent_id).first() if agent_id else None
            ident = format_employee_identity(agent)
            return {
                "source_type": "LAST_MILE_AGENT_GPS",
                "source_label": f"Last-Mile Agent: {ident['display']}" if ident["display"] else "Last-Mile Delivery Agent",
                "telemetry_channel": src,
                "latitude": lat,
                "longitude": lng,
                "accuracy_m": acc,
                "last_gps_at": _iso(ts),
                "freshness": compute_gps_freshness(ts, now),
                "entity_id": agent_id,
                "vehicle_id": lm_assign.vehicle_id if lm_assign else parcel.current_vehicle_id,
            }

        if st in {ParcelStatus.IN_TRANSIT, ParcelStatus.RETURN_IN_TRANSIT}:
            is_onboard = bool(
                active_manifest
                and active_manifest_item
                and active_manifest_item.scanned_in_at is None
                and active_manifest_item.status != ManifestItemStatus.RECEIVED
                and active_manifest.status in {ManifestStatus.DISPATCHED, ManifestStatus.IN_TRANSIT, ManifestStatus.PARTIALLY_RECEIVED}
            )
            if is_onboard and active_manifest and active_manifest.driver_id:
                lat, lng, ts, src, acc = cls._latest_agent_gps(db, active_manifest.driver_id)
                drv = db.query(User).filter(User.id == active_manifest.driver_id).first()
                ident = format_employee_identity(drv)
                return {
                    "source_type": "LINEHAUL_TRUCK_GPS",
                    "source_label": f"Linehaul Trip {active_manifest.manifest_number} ({ident['display'] or 'Driver'})",
                    "telemetry_channel": src,
                    "latitude": lat,
                    "longitude": lng,
                    "accuracy_m": acc,
                    "last_gps_at": _iso(ts),
                    "freshness": compute_gps_freshness(ts, now),
                    "entity_id": active_manifest.driver_id,
                    "vehicle_id": active_manifest.vehicle_id,
                }
            # Fallback if unloaded or facility-held while transitioning
            facility = parcel.current_branch or parcel.dest_hub or parcel.dest_branch or parcel.origin_branch
            return {
                "source_type": "FACILITY_HOLD_FALLBACK",
                "source_label": f"Expected/Held near {resolve_branch_label(facility)}" if facility else "In-Transit Facility Coordinates Unavailable",
                "latitude": facility.latitude if facility else None,
                "longitude": facility.longitude if facility else None,
                "accuracy_m": None,
                "last_gps_at": None,
                "freshness": {"status": "AT_FACILITY" if facility and facility.latitude is not None else "UNAVAILABLE", "age_seconds": None, "label": "At Hub / Awaiting Scan" if facility else "GPS Unavailable"},
                "entity_id": facility.id if facility else None,
                "vehicle_id": None,
            }

        if st in {
            ParcelStatus.AT_ORIGIN_BRANCH,
            ParcelStatus.SORTED,
            ParcelStatus.AT_ORIGIN_HUB,
            ParcelStatus.AT_DESTINATION_HUB,
            ParcelStatus.AT_DESTINATION_BRANCH,
        }:
            if st in {ParcelStatus.AT_DESTINATION_HUB, ParcelStatus.AT_DESTINATION_BRANCH}:
                facility = parcel.current_branch or parcel.dest_hub or parcel.dest_branch
            else:
                facility = parcel.current_branch or parcel.origin_hub or parcel.origin_branch
            return {
                "source_type": "HUB_FIXED_COORDINATES",
                "source_label": f"Facility Custody: {resolve_branch_label(facility)}" if facility else "Hub / Branch Custody",
                "latitude": facility.latitude if facility else None,
                "longitude": facility.longitude if facility else None,
                "accuracy_m": None,
                "last_gps_at": None,
                "freshness": {
                    "status": "AT_FACILITY" if (facility and facility.latitude is not None) else "UNAVAILABLE",
                    "age_seconds": None,
                    "label": "Stationary at Hub/Branch",
                },
                "entity_id": facility.id if facility else None,
                "vehicle_id": None,
            }

        if st == ParcelStatus.PICKED_UP or (
            st in {ParcelStatus.BOOKED, ParcelStatus.PICKUP_SCHEDULED, ParcelStatus.PICKUP_FAILED}
            and active_assign
            and active_assign.assignment_type == AssignmentType.PICKUP
            and (active_assign.accepted_at is not None or active_assign.status == AssignmentStatus.IN_PROGRESS)
        ):
            agent_id = (active_assign.employee_id if active_assign else None) or parcel.current_custodian_id
            lat, lng, ts, src, acc = cls._latest_agent_gps(db, agent_id)
            agent = db.query(User).filter(User.id == agent_id).first() if agent_id else None
            ident = format_employee_identity(agent)
            return {
                "source_type": "PICKUP_AGENT_GPS",
                "source_label": f"Pickup Agent: {ident['display']}" if ident["display"] else "Assigned Pickup Agent",
                "telemetry_channel": src,
                "latitude": lat,
                "longitude": lng,
                "accuracy_m": acc,
                "last_gps_at": _iso(ts),
                "freshness": compute_gps_freshness(ts, now),
                "entity_id": agent_id,
                "vehicle_id": active_assign.vehicle_id if active_assign else parcel.current_vehicle_id,
            }

        return {
            "source_type": "SENDER_PICKUP_LOCATION",
            "source_label": f"Sender Pickup Point ({parcel.sender_city})",
            "latitude": parcel.origin_latitude,
            "longitude": parcel.origin_longitude,
            "accuracy_m": None,
            "last_gps_at": None,
            "freshness": {
                "status": "AWAITING_PICKUP" if parcel.origin_latitude is not None else "UNAVAILABLE",
                "age_seconds": None,
                "label": "Awaiting Pickup Dispatch",
            },
            "entity_id": None,
            "vehicle_id": None,
        }

    @classmethod
    def _build_deduplicated_timeline(
        cls,
        db: Session,
        parcel: Parcel,
        tracking_rows: List[TrackingHistory],
        custody_scans: List[CustodyScan],
        handovers: List[CustodyHandover],
        assignments: List[DeliveryAssignment],
        manifests: List[LinehaulManifest],
        payments: List[Payment],
        exceptions: List[OperationalException],
        audit_logs: List[AuditLog],
        limit: int,
        offset: int,
    ) -> Dict[str, Any]:
        raw_events: List[Dict[str, Any]] = []

        user_cache: Dict[int, Optional[User]] = {}

        def _get_user(uid: Optional[int]) -> Optional[User]:
            if not uid:
                return None
            if uid not in user_cache:
                user_cache[uid] = db.query(User).filter(User.id == uid).first()
            return user_cache[uid]

        for row in tracking_rows:
            actor = _get_user(row.employee_id)
            ident = format_employee_identity(actor)
            ts = ensure_utc(row.created_at)
            raw_events.append(
                {
                    "id": f"trk-{row.id}",
                    "category": "STATUS_TRANSITION",
                    "event_type": row.status.value if row.status else "UPDATE",
                    "title": f"Status updated to {row.status.value.replace('_', ' ').title()}" if row.status else "Status Update",
                    "description": row.remarks or row.location_name or "Shipment status recorded",
                    "actor_id": row.employee_id,
                    "actor_name": ident["display"],
                    "source": row.source,
                    "location": row.location_name,
                    "timestamp": _iso(ts),
                    "_sort_ts": ts.timestamp() if ts else 0.0,
                    "_dedup_action": f"STATUS:{row.status.value if row.status else ''}",
                    "priority": 10,
                }
            )

        for scan in custody_scans:
            actor = _get_user(scan.scanned_by_id)
            ident = format_employee_identity(actor)
            ts = ensure_utc(scan.created_at)
            raw_events.append(
                {
                    "id": f"scan-{scan.id}",
                    "category": "CUSTODY",
                    "event_type": scan.scan_type.value if scan.scan_type else "SCAN",
                    "title": f"QR Custody Scan: {(scan.scan_type.value if scan.scan_type else 'SCAN').replace('_', ' ').title()}",
                    "description": scan.notes or scan.new_location or (f"Failed: {scan.failure_reason}" if not scan.is_successful else "Custody verified"),
                    "actor_id": scan.scanned_by_id,
                    "actor_name": ident["display"],
                    "source": "QR_CUSTODY",
                    "location": scan.new_location,
                    "is_successful": bool(scan.is_successful),
                    "timestamp": _iso(ts),
                    "_sort_ts": ts.timestamp() if ts else 0.0,
                    "_dedup_action": f"SCAN:{scan.scan_type.value if scan.scan_type else ''}:{scan.is_successful}",
                    "priority": 20,
                }
            )

        for ho in handovers:
            actor = _get_user(ho.received_by_id or ho.initiated_by_id)
            ident = format_employee_identity(actor)
            ts = ensure_utc(ho.confirmed_at or ho.initiated_at)
            raw_events.append(
                {
                    "id": f"ho-{ho.id}",
                    "category": "CUSTODY",
                    "event_type": ho.handover_type,
                    "title": f"Two-Party Handover {ho.status.title()} ({ho.handover_type.replace('_', ' ').title()})",
                    "description": ho.notes or f"Handover code {ho.handover_code}",
                    "actor_id": ho.received_by_id or ho.initiated_by_id,
                    "actor_name": ident["display"],
                    "source": "HANDOVER",
                    "location": resolve_branch_label(ho.branch) if ho.branch else None,
                    "timestamp": _iso(ts),
                    "_sort_ts": ts.timestamp() if ts else 0.0,
                    "_dedup_action": f"HO:{ho.handover_type}:{ho.status}",
                    "priority": 18,
                }
            )

        for assign in assignments:
            agent = _get_user(assign.employee_id)
            ident = format_employee_identity(agent)
            ts = ensure_utc(assign.assigned_at or assign.created_at)
            raw_events.append(
                {
                    "id": f"asg-cr-{assign.id}",
                    "category": "ASSIGNMENT",
                    "event_type": f"{assign.assignment_type.value}_ASSIGNED",
                    "title": f"{assign.assignment_type.value.replace('_', ' ').title()} Assigned ({assign.assignment_source})",
                    "description": f"Assigned to {ident['display'] or 'Agent'}" + (f" · {assign.notes}" if assign.notes else ""),
                    "actor_id": assign.assigned_by_id or assign.employee_id,
                    "actor_name": ident["display"],
                    "source": assign.assignment_source,
                    "location": assign.next_destination_label,
                    "timestamp": _iso(ts),
                    "_sort_ts": ts.timestamp() if ts else 0.0,
                    "_dedup_action": f"ASSIGN_CR:{assign.id}",
                    "priority": 15,
                }
            )
            if assign.accepted_at:
                acc_ts = ensure_utc(assign.accepted_at)
                raw_events.append(
                    {
                        "id": f"asg-acc-{assign.id}",
                        "category": "ASSIGNMENT",
                        "event_type": "ASSIGNMENT_ACCEPTED",
                        "title": f"Agent Accepted {assign.assignment_type.value.replace('_', ' ').title()}",
                        "description": f"{ident['display'] or 'Agent'} accepted task",
                        "actor_id": assign.employee_id,
                        "actor_name": ident["display"],
                        "source": "AGENT_ACTION",
                        "location": None,
                        "timestamp": _iso(acc_ts),
                        "_sort_ts": acc_ts.timestamp() if acc_ts else 0.0,
                        "_dedup_action": f"ASSIGN_ACC:{assign.id}",
                        "priority": 16,
                    }
                )

        for mf in manifests:
            drv = _get_user(mf.driver_id)
            ident = format_employee_identity(drv)
            if mf.dispatched_at:
                dts = ensure_utc(mf.dispatched_at)
                raw_events.append(
                    {
                        "id": f"mf-disp-{mf.id}",
                        "category": "LINEHAUL",
                        "event_type": "MANIFEST_DISPATCHED",
                        "title": f"Manifest {mf.manifest_number} Dispatched",
                        "description": f"Linehaul dispatched from {resolve_branch_label(mf.origin_branch)} to {resolve_branch_label(mf.dest_branch)} ({ident['display'] or 'Driver unassigned'})",
                        "actor_id": mf.dispatched_by_id or mf.driver_id,
                        "actor_name": ident["display"],
                        "source": "LINEHAUL",
                        "location": resolve_branch_label(mf.origin_branch),
                        "timestamp": _iso(dts),
                        "_sort_ts": dts.timestamp() if dts else 0.0,
                        "_dedup_action": f"MF_DISP:{mf.id}",
                        "priority": 15,
                    }
                )
            if mf.arrived_at:
                ats = ensure_utc(mf.arrived_at)
                raw_events.append(
                    {
                        "id": f"mf-arr-{mf.id}",
                        "category": "LINEHAUL",
                        "event_type": "MANIFEST_ARRIVED",
                        "title": f"Manifest {mf.manifest_number} Arrived",
                        "description": f"Truck arrived at {resolve_branch_label(mf.dest_branch)}",
                        "actor_id": mf.driver_id,
                        "actor_name": ident["display"],
                        "source": "LINEHAUL",
                        "location": resolve_branch_label(mf.dest_branch),
                        "timestamp": _iso(ats),
                        "_sort_ts": ats.timestamp() if ats else 0.0,
                        "_dedup_action": f"MF_ARR:{mf.id}",
                        "priority": 15,
                    }
                )

        for pay in payments:
            ts = ensure_utc(pay.captured_at or pay.authorized_at or pay.created_at)
            raw_events.append(
                {
                    "id": f"pay-{pay.id}",
                    "category": "FINANCE",
                    "event_type": f"PAYMENT_{pay.status}",
                    "title": f"Payment {pay.status.title()} (₹{float(pay.captured_amount or pay.expected_amount or 0):.2f})",
                    "description": f"{pay.payment_method} via {pay.provider} · Ref {pay.payment_ref}",
                    "actor_id": pay.customer_id,
                    "actor_name": None,
                    "source": "FINANCE",
                    "location": None,
                    "timestamp": _iso(ts),
                    "_sort_ts": ts.timestamp() if ts else 0.0,
                    "_dedup_action": f"PAY:{pay.payment_ref}:{pay.status}",
                    "priority": 14,
                }
            )

        for exc in exceptions:
            ts = ensure_utc(exc.created_at)
            raw_events.append(
                {
                    "id": f"exc-{exc.id}",
                    "category": "EXCEPTION",
                    "event_type": exc.exception_type,
                    "title": exc.title,
                    "description": exc.description,
                    "actor_id": exc.assigned_to_id,
                    "actor_name": None,
                    "source": "EXCEPTION_MONITOR",
                    "location": None,
                    "severity": exc.severity,
                    "status": exc.status,
                    "timestamp": _iso(ts),
                    "_sort_ts": ts.timestamp() if ts else 0.0,
                    "_dedup_action": f"EXC:{exc.exception_type}:{exc.status}",
                    "priority": 25,
                }
            )

        for al in audit_logs:
            actor = _get_user(al.actor_id)
            ident = format_employee_identity(actor)
            ts = ensure_utc(al.created_at)
            raw_events.append(
                {
                    "id": f"aud-{al.id}",
                    "category": "AUDIT",
                    "event_type": al.action,
                    "title": al.action.replace("_", " ").title(),
                    "description": al.details or f"{al.resource_type} {al.action}",
                    "actor_id": al.actor_id,
                    "actor_name": ident["display"],
                    "source": "AUDIT_LOG",
                    "location": None,
                    "timestamp": _iso(ts),
                    "_sort_ts": ts.timestamp() if ts else 0.0,
                    "_dedup_action": f"AUDIT:{al.action}",
                    "priority": 5,
                }
            )

        # Sort highest priority first inside deduplication window so higher-fidelity operational records win
        raw_events.sort(key=lambda e: (-e["_sort_ts"], -e["priority"]))
        seen_keys = set()
        deduped: List[Dict[str, Any]] = []
        for ev in raw_events:
            minute_bucket = int(ev["_sort_ts"] // 60)
            sem_key = (ev["category"], ev["_dedup_action"], minute_bucket, ev.get("actor_id"))
            if sem_key in seen_keys:
                continue
            seen_keys.add(sem_key)
            cleaned = {k: v for k, v in ev.items() if not k.startswith("_") and k != "priority"}
            deduped.append(cleaned)

        total = len(deduped)
        sliced = deduped[offset : offset + limit]
        return {
            "items": sliced,
            "total_count": total,
            "limit": limit,
            "offset": offset,
            "has_more": (offset + len(sliced)) < total,
            "available_categories": sorted({item["category"] for item in deduped}),
        }

    @classmethod
    def get_consignment_intelligence(
        cls,
        db: Session,
        current_user: User,
        tracking_or_id: str,
        *,
        timeline_limit: int = 50,
        timeline_offset: int = 0,
    ) -> Dict[str, Any]:
        """Return complete, role-aware, stage-accurate Consignment Intelligence payload."""
        now = datetime.now(timezone.utc)
        parcel, can_sender_contact, can_receiver_contact = cls._resolve_and_authorize_parcel(
            db, current_user, tracking_or_id
        )

        # Next allowed action (authoritative backend workflow rules)
        try:
            next_action_payload = LifecycleService.get_parcel_next_action(db, current_user, parcel.tracking_number)
        except Exception:
            next_action_payload = {
                "action_code": "VIEW_TIMELINE",
                "title": f"Consignment {parcel.tracking_number}",
                "subtitle": parcel.current_location or "Track consignment state",
                "primary_cta": None,
                "workflow_stage": None,
                "next_destination": None,
            }

        orig_branch = parcel.origin_branch
        dest_branch = parcel.dest_branch
        curr_branch = db.query(Branch).filter(Branch.id == parcel.current_branch_id).first() if parcel.current_branch_id else None
        orig_hub = db.query(Branch).filter(Branch.id == parcel.origin_hub_id).first() if parcel.origin_hub_id else None
        dest_hub = db.query(Branch).filter(Branch.id == parcel.dest_hub_id).first() if parcel.dest_hub_id else None
        org_id = parcel.current_owner_organization_id or parcel.booking_organization_id or (orig_branch.organization_id if orig_branch else None)
        org = db.query(Organization).filter(Organization.id == org_id).first() if org_id else None

        # Related operational entities
        journey = db.query(ShipmentJourney).filter(ShipmentJourney.parcel_id == parcel.id).first()
        legs = (
            db.query(ShipmentLeg)
            .filter(ShipmentLeg.journey_id == journey.id)
            .order_by(ShipmentLeg.sequence_order.asc(), ShipmentLeg.id.asc())
            .all()
            if journey
            else []
        )

        assignments = (
            db.query(DeliveryAssignment)
            .filter(DeliveryAssignment.parcel_id == parcel.id)
            .order_by(DeliveryAssignment.id.desc())
            .all()
        )
        active_assign = next(
            (a for a in assignments if a.status in {AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS}),
            None,
        )
        pickup_assign = next(
            (a for a in assignments if a.assignment_type == AssignmentType.PICKUP),
            None,
        )
        last_mile_assign = next(
            (a for a in assignments if a.assignment_type == AssignmentType.LAST_MILE),
            None,
        )

        pickup_req = db.query(PickupRequest).filter(PickupRequest.parcel_id == parcel.id).first()
        dispatch_reqs = (
            db.query(DispatchRequest)
            .filter(DispatchRequest.parcel_id == parcel.id)
            .order_by(DispatchRequest.id.desc())
            .all()
        )
        latest_dispatch_req = dispatch_reqs[0] if dispatch_reqs else None
        dispatch_offers = (
            db.query(DispatchOffer)
            .filter(DispatchOffer.parcel_id == parcel.id)
            .order_by(DispatchOffer.id.desc())
            .all()
        )

        hub_inv_rows = (
            db.query(HubInventory)
            .filter(HubInventory.parcel_id == parcel.id)
            .order_by(HubInventory.id.desc())
            .all()
        )
        active_hub_inv = hub_inv_rows[0] if hub_inv_rows else None

        batch_items = (
            db.query(DispatchBatchItem)
            .filter(DispatchBatchItem.parcel_id == parcel.id)
            .order_by(DispatchBatchItem.id.desc())
            .all()
        )
        active_batch_item = next((bi for bi in batch_items if bi.status in {"ACTIVE", "LOADED"}), batch_items[0] if batch_items else None)
        active_batch = (
            db.query(DispatchBatch).filter(DispatchBatch.id == active_batch_item.batch_id).first()
            if active_batch_item
            else None
        )

        manifest_items = (
            db.query(LinehaulManifestItem)
            .filter(LinehaulManifestItem.parcel_id == parcel.id)
            .order_by(LinehaulManifestItem.id.desc())
            .all()
        )
        active_manifest_item = next((mi for mi in manifest_items if mi.is_active), manifest_items[0] if manifest_items else None)
        manifest_ids = [mi.manifest_id for mi in manifest_items]
        manifests = (
            db.query(LinehaulManifest)
            .filter(LinehaulManifest.id.in_(manifest_ids))
            .order_by(LinehaulManifest.id.desc())
            .all()
            if manifest_ids
            else []
        )
        active_manifest = (
            next((m for m in manifests if m.id == active_manifest_item.manifest_id), None)
            if active_manifest_item
            else (manifests[0] if manifests else None)
        )

        discrepancies = (
            db.query(TransferDiscrepancy)
            .filter(TransferDiscrepancy.parcel_id == parcel.id)
            .order_by(TransferDiscrepancy.id.desc())
            .all()
        )

        custody_scans = (
            db.query(CustodyScan)
            .filter(CustodyScan.parcel_id == parcel.id)
            .order_by(CustodyScan.created_at.desc(), CustodyScan.id.desc())
            .all()
        )
        handovers = (
            db.query(CustodyHandover)
            .filter(CustodyHandover.parcel_id == parcel.id)
            .order_by(CustodyHandover.id.desc())
            .all()
        )

        try:
            chain_verify = CustodyService.verify_custody_chain(db, current_user, parcel.tracking_number)
            chain_valid = bool(chain_verify.chain_valid)
            tamper_detected = bool(chain_verify.tamper_detected)
        except Exception:
            chain_valid = True
            tamper_detected = False

        delivery_attempts = (
            db.query(DeliveryAttempt)
            .filter(DeliveryAttempt.parcel_id == parcel.id)
            .order_by(DeliveryAttempt.attempt_number.desc(), DeliveryAttempt.id.desc())
            .all()
        )
        pod = (
            db.query(ProofOfDelivery)
            .filter(ProofOfDelivery.parcel_id == parcel.id)
            .order_by(ProofOfDelivery.id.desc())
            .first()
        )

        tracking_rows = (
            db.query(TrackingHistory)
            .filter(TrackingHistory.parcel_id == parcel.id)
            .order_by(TrackingHistory.created_at.desc(), TrackingHistory.id.desc())
            .all()
        )

        ml_pred = (
            db.query(MLShipmentPrediction)
            .filter(MLShipmentPrediction.parcel_id == parcel.id)
            .order_by(MLShipmentPrediction.predicted_at.desc(), MLShipmentPrediction.id.desc())
            .first()
        )

        payments = (
            db.query(Payment)
            .filter(Payment.parcel_id == parcel.id)
            .order_by(Payment.id.desc())
            .all()
        )
        quotation = (
            db.query(Quotation).filter(Quotation.id == parcel.quotation_id).first()
            if parcel.quotation_id
            else db.query(Quotation).filter(Quotation.parcel_id == parcel.id).first()
        )
        invoice = db.query(Invoice).filter(Invoice.parcel_id == parcel.id).first()
        cod_col = db.query(CODCollection).filter(CODCollection.parcel_id == parcel.id).first()
        cash_cols = db.query(CashCollection).filter(CashCollection.parcel_id == parcel.id).all()
        refunds = db.query(Refund).filter(Refund.parcel_id == parcel.id).order_by(Refund.id.desc()).all()

        exceptions = (
            db.query(OperationalException)
            .filter(OperationalException.parcel_id == parcel.id)
            .order_by(OperationalException.created_at.desc(), OperationalException.id.desc())
            .all()
        )
        audit_logs = (
            db.query(AuditLog)
            .filter(
                AuditLog.resource_type.in_(["PARCEL", "DELIVERY_ASSIGNMENT", "CUSTODY"]),
                AuditLog.resource_id.in_([str(parcel.id), parcel.tracking_number]),
            )
            .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
            .limit(40)
            .all()
        )

        # Stage-aware live tracking resolution
        tracking_source = cls._resolve_stage_aware_tracking(
            db, parcel, active_assign, active_manifest, active_manifest_item, pod, now
        )

        # Current custody holder
        custodian_user = (
            db.query(User).filter(User.id == parcel.current_custodian_id).first()
            if parcel.current_custodian_id
            else None
        )
        curr_vehicle = (
            db.query(Vehicle).filter(Vehicle.id == parcel.current_vehicle_id).first()
            if parcel.current_vehicle_id
            else None
        )
        if parcel.delivery_status == ParcelStatus.DELIVERED:
            custody_holder = {
                "holder_type": "RECEIVER",
                "label": f"Delivered to {parcel.receiver_name}",
                "employee": _serialize_user_brief(pod.driver if (pod and pod.driver) else custodian_user),
                "branch": None,
                "vehicle": None,
            }
        elif custodian_user:
            custody_holder = {
                "holder_type": "AGENT" if custodian_user.role == UserRole.DELIVERY_AGENT else "FACILITY_STAFF",
                "label": format_employee_identity(custodian_user)["display"],
                "employee": _serialize_user_brief(custodian_user),
                "branch": _serialize_branch_brief(curr_branch),
                "vehicle": _serialize_vehicle_brief(curr_vehicle),
            }
        elif curr_branch:
            custody_holder = {
                "holder_type": "FACILITY",
                "label": resolve_branch_label(curr_branch),
                "employee": None,
                "branch": _serialize_branch_brief(curr_branch),
                "vehicle": _serialize_vehicle_brief(curr_vehicle),
            }
        else:
            custody_holder = {
                "holder_type": "SENDER" if parcel.delivery_status == ParcelStatus.BOOKED else "UNSPECIFIED",
                "label": f"Sender: {parcel.sender_name}" if parcel.delivery_status == ParcelStatus.BOOKED else (parcel.current_location or "Awaiting Custody Update"),
                "employee": None,
                "branch": _serialize_branch_brief(orig_branch),
                "vehicle": None,
            }

        # Delay indicator
        expected_dt = ensure_utc(parcel.expected_delivery_date)
        actual_dt = ensure_utc(parcel.actual_delivery_date)
        if parcel.delivery_status == ParcelStatus.DELIVERED:
            if expected_dt and actual_dt and actual_dt > expected_dt:
                delay_indicator = "DELIVERED_LATE"
            else:
                delay_indicator = "DELIVERED_ON_TIME"
        elif expected_dt and now > expected_dt:
            delay_indicator = "DELAYED"
        elif ml_pred and ml_pred.risk_level in {"HIGH", "CRITICAL"}:
            delay_indicator = "AT_RISK"
        elif expected_dt:
            delay_indicator = "ON_TIME"
        else:
            delay_indicator = "NO_SLA"

        # Middle-mile applicability & Journey model classification
        middle_mile_legs = [
            leg for leg in legs if (leg.leg_type or "").upper() in {"LINEHAUL", "HUB_TRANSFER", "INTER_HUB", "MIDDLE_MILE"}
        ]
        distinct_hubs = {
            hid
            for hid in (
                parcel.origin_branch_id,
                parcel.origin_hub_id,
                parcel.dest_hub_id,
                parcel.dest_branch_id,
            )
            if hid is not None
        }
        same_hub = len(distinct_hubs) <= 1 or bool(
            journey and journey.bypass_hub and len(middle_mile_legs) == 0
        )
        middle_mile_applicable = bool(
            not same_hub
            or len(middle_mile_legs) > 0
            or active_manifest is not None
            or active_batch is not None
            or parcel.delivery_status in {ParcelStatus.IN_TRANSIT, ParcelStatus.AT_ORIGIN_HUB, ParcelStatus.AT_DESTINATION_HUB}
        )
        if not journey:
            journey_model = "MODEL_A_DIRECT_SAME_HUB" if not middle_mile_applicable else "UNPLANNED"
        elif same_hub:
            journey_model = "MODEL_A_DIRECT_SAME_HUB"
        elif len(middle_mile_legs) <= 1:
            journey_model = "MODEL_B_TWO_HUB_DIRECT"
        else:
            journey_model = "MODEL_C_MULTI_HOP"

        # Declared vs Verified parcel weight / mismatch
        declared_wt = float(parcel.weight_kg or 0.0)
        verified_wt = float(parcel.pickup_verified_weight_kg) if parcel.pickup_verified_weight_kg is not None else None
        volumetric_wt = float(parcel.volumetric_weight_kg or 0.0)
        effective_wt = verified_wt if verified_wt is not None else declared_wt
        chargeable_wt = max(effective_wt, volumetric_wt)
        weight_mismatch = bool(verified_wt is not None and abs(verified_wt - declared_wt) > 0.2)

        # Next planned destination
        next_planned_dest = None
        if next_action_payload.get("next_destination"):
            nd = next_action_payload["next_destination"]
            next_planned_dest = nd.get("label") or nd.get("branch_name") or nd.get("city")
        elif active_leg := next((l for l in legs if l.status in {"IN_PROGRESS", "PENDING"}), None):
            next_planned_dest = active_leg.dest_label
        elif dest_branch:
            next_planned_dest = resolve_branch_label(dest_branch)

        # Current leg status
        current_leg = next((l for l in legs if l.status == "IN_PROGRESS"), None) or next(
            (l for l in legs if l.status == "PENDING"), legs[-1] if legs else None
        )
        open_exceptions = [e for e in exceptions if e.status in {"OPEN", "ACKNOWLEDGED", "IN_PROGRESS"}]

        # Role-contextual allowed actions (with disabled reasons!)
        role_actions: List[Dict[str, Any]] = []
        is_supervisor = current_user.role in {UserRole.BRANCH_MANAGER, UserRole.ORG_ADMIN, UserRole.SUPER_ADMIN}
        is_terminal = parcel.delivery_status in {
            ParcelStatus.DELIVERED,
            ParcelStatus.CANCELLED,
            ParcelStatus.RETURNED_TO_SENDER,
        }
        has_active_custody = parcel.delivery_status in {
            ParcelStatus.PICKED_UP,
            ParcelStatus.IN_TRANSIT,
            ParcelStatus.OUT_FOR_DELIVERY,
            ParcelStatus.RETURN_IN_TRANSIT,
        }
        if next_action_payload.get("primary_cta"):
            role_actions.append(
                {
                    "action_code": next_action_payload.get("action_code"),
                    "label": next_action_payload.get("primary_cta"),
                    "enabled": True,
                    "blocked_reason": None,
                    "kind": "PRIMARY_STAGE_ACTION",
                }
            )
        if is_supervisor:
            role_actions.append(
                {
                    "action_code": "REASSIGN" if active_assign else "ASSIGN",
                    "label": "Reassign Agent" if active_assign else "Assign Agent",
                    "enabled": (not is_terminal) and (not has_active_custody),
                    "blocked_reason": (
                        "Consignment is already in terminal state"
                        if is_terminal
                        else ("Custody handover required before reassigning active agent/truck" if has_active_custody else None)
                    ),
                    "kind": "SUPERVISOR_OVERRIDE",
                }
            )
            role_actions.append(
                {
                    "action_code": "CANCEL",
                    "label": "Cancel Assignment",
                    "enabled": bool(active_assign) and (not is_terminal) and (not has_active_custody),
                    "blocked_reason": (
                        "No active assignment to cancel"
                        if not active_assign
                        else ("Cannot cancel assignment while agent holds physical custody" if has_active_custody else None)
                    ),
                    "kind": "SUPERVISOR_OVERRIDE",
                }
            )
        if not is_terminal and current_user.role in {UserRole.CUSTOMER, UserRole.BRANCH_MANAGER, UserRole.ORG_ADMIN, UserRole.SUPER_ADMIN}:
            pre_pickup = parcel.delivery_status in {ParcelStatus.BOOKED, ParcelStatus.PICKUP_SCHEDULED}
            role_actions.append(
                {
                    "action_code": "EDIT_ORDER",
                    "label": "Edit Consignment Details",
                    "enabled": pre_pickup,
                    "blocked_reason": None if pre_pickup else "Editing disabled after physical pickup scan",
                    "kind": "PARCEL_UPDATE",
                }
            )

        # Finance totals
        paid_total = sum(float(p.captured_amount or 0.0) for p in payments if p.status == "CAPTURED")
        if paid_total <= 0 and parcel.payment_status == PaymentStatus.PAID:
            paid_total = float(parcel.total_charge or 0.0)
        refunded_total = sum(float(r.approved_amount or r.requested_amount or 0.0) for r in refunds if r.status == "COMPLETED")
        outstanding_amount = max(0.0, round(float(parcel.total_charge or 0.0) - paid_total, 2))

        timeline_payload = cls._build_deduplicated_timeline(
            db,
            parcel,
            tracking_rows,
            custody_scans,
            handovers,
            assignments,
            manifests,
            payments,
            exceptions,
            audit_logs,
            timeline_limit,
            timeline_offset,
        )

        # Serialize journey legs with forward/reverse distinction
        serialized_legs = []
        for leg in legs:
            lt = (leg.leg_type or "").upper()
            is_reverse = "RETURN" in lt or "RTO" in lt
            serialized_legs.append(
                {
                    "id": leg.id,
                    "sequence_order": leg.sequence_order,
                    "leg_type": leg.leg_type,
                    "direction": "REVERSE_RTO" if is_reverse else "FORWARD",
                    "status": leg.status,
                    "leg_version": leg.leg_version,
                    "source_label": leg.source_label,
                    "source_lat": leg.source_lat,
                    "source_lng": leg.source_lng,
                    "dest_label": leg.dest_label,
                    "dest_lat": leg.dest_lat,
                    "dest_lng": leg.dest_lng,
                    "origin_branch_id": leg.origin_branch_id,
                    "dest_branch_id": leg.dest_branch_id,
                    "assigned_agent": _serialize_user_brief(leg.assigned_agent),
                    "assigned_vehicle": _serialize_vehicle_brief(leg.assigned_vehicle),
                    "linehaul_manifest_id": leg.linehaul_manifest_id,
                    "batch_id": leg.batch_id,
                    "estimated_distance_km": leg.estimated_distance_km,
                    "estimated_duration_min": leg.estimated_duration_min,
                    "actual_distance_km": leg.actual_distance_km,
                    "actual_duration_min": leg.actual_duration_min,
                    "scheduled_departure_at": _iso(leg.scheduled_departure_at),
                    "scheduled_arrival_at": _iso(leg.scheduled_arrival_at),
                    "started_at": _iso(leg.started_at),
                    "completed_at": _iso(leg.completed_at),
                }
            )

        # Serialize assignments & offers
        serialized_assignments = [
            {
                "id": a.id,
                "assignment_type": a.assignment_type.value if a.assignment_type else None,
                "assignment_source": a.assignment_source,
                "status": a.status.value if a.status else None,
                "workflow_stage": a.workflow_stage,
                "agent": _serialize_user_brief(a.employee),
                "vehicle": _serialize_vehicle_brief(a.vehicle),
                "next_destination_label": a.next_destination_label,
                "next_destination_type": a.next_destination_type,
                "assigned_at": _iso(a.assigned_at),
                "accepted_at": _iso(a.accepted_at),
                "pickup_nav_started_at": _iso(a.pickup_nav_started_at),
                "arrived_at_pickup_at": _iso(a.arrived_at_pickup_at),
                "pickup_qr_verified_at": _iso(a.pickup_qr_verified_at),
                "picked_up_at": _iso(a.picked_up_at),
                "transport_started_at": _iso(a.transport_started_at),
                "destination_arrived_at": _iso(a.destination_arrived_at),
                "completed_at": _iso(a.completed_at),
                "notes": a.notes,
            }
            for a in assignments
        ]

        # Origin & Destination Hub scan telemetry
        origin_received_by = db.query(User).filter(User.id == parcel.origin_received_by_id).first() if parcel.origin_received_by_id else None
        sorted_by_user = db.query(User).filter(User.id == parcel.sorted_by_id).first() if parcel.sorted_by_id else None
        dest_received_by = db.query(User).filter(User.id == parcel.dest_received_by_id).first() if parcel.dest_received_by_id else None

        return {
            "synced_at": _iso(now),
            "viewer_role": current_user.role.value if current_user.role else None,
            "summary": {
                "parcel_id": parcel.id,
                "tracking_number": parcel.tracking_number,
                "organization_id": org_id,
                "organization_name": org.name if org else None,
                "service_type": parcel.service_type.value if parcel.service_type else None,
                "priority": parcel.priority,
                "parcel_category": parcel.parcel_category,
                "is_cod": bool(parcel.is_cod),
                "cod_amount": float(parcel.cod_amount or 0.0),
                "booking_date": _iso(parcel.booking_date),
                "expected_delivery_date": _iso(parcel.expected_delivery_date),
                "actual_delivery_date": _iso(parcel.actual_delivery_date),
                "delay_indicator": delay_indicator,
                "next_planned_destination": next_planned_dest,
                "location_confirmed": bool(parcel.location_confirmed),
                "direct_delivery_authorized": bool(parcel.direct_delivery_authorized),
                "special_instructions": parcel.special_instructions,
                "cancellation_reason": parcel.cancellation_reason,
                "is_demo": bool(parcel.is_demo),
                "ml_risk": {
                    "risk_level": ml_pred.risk_level,
                    "delay_probability": ml_pred.delay_probability,
                    "predicted_delivery_at": _iso(ml_pred.predicted_delivery_at),
                    "confidence_level": ml_pred.confidence_level,
                    "model_version": ml_pred.model_version,
                    "customer_message": ml_pred.customer_message,
                }
                if ml_pred
                else None,
            },
            "statuses": {
                "overall": parcel.delivery_status.value if parcel.delivery_status else None,
                "review_status": parcel.review_status,
                "current_leg_status": current_leg.status if current_leg else None,
                "assignment_status": active_assign.status.value if active_assign else ("NONE" if not assignments else assignments[0].status.value),
                "workflow_stage": active_assign.workflow_stage if active_assign else None,
                "trip_status": active_manifest.status.value if active_manifest else None,
                "custody_status": "VERIFIED" if chain_valid and not tamper_detected else "TAMPER_ALERT",
                "payment_status": parcel.payment_status.value if parcel.payment_status else None,
                "exception_status": "OPEN" if open_exceptions else "CLEAR",
            },
            "custody_holder": custody_holder,
            "tracking_source": tracking_source,
            "next_allowed_actions": {
                "recommended": next_action_payload,
                "actions": role_actions,
            },
            "sender_and_receiver": {
                "sender": {
                    "name": parcel.sender_name,
                    "phone": parcel.sender_phone if can_sender_contact else _mask_phone(parcel.sender_phone),
                    "email": parcel.sender_email if can_sender_contact else _mask_email(parcel.sender_email),
                    "contact_masked": not can_sender_contact,
                    "address": parcel.sender_address,
                    "normalized_address": parcel.sender_normalized_address,
                    "city": parcel.sender_city,
                    "district": parcel.sender_district,
                    "state": parcel.sender_state,
                    "pincode": parcel.sender_pincode,
                    "latitude": parcel.origin_latitude,
                    "longitude": parcel.origin_longitude,
                    "coordinate_source": parcel.origin_coordinate_source.value if parcel.origin_coordinate_source else None,
                    "verification_status": parcel.origin_verification_status.value if parcel.origin_verification_status else None,
                },
                "receiver": {
                    "name": parcel.receiver_name,
                    "phone": parcel.receiver_phone if can_receiver_contact else _mask_phone(parcel.receiver_phone),
                    "email": parcel.receiver_email if can_receiver_contact else _mask_email(parcel.receiver_email),
                    "contact_masked": not can_receiver_contact,
                    "address": parcel.receiver_address,
                    "normalized_address": parcel.receiver_normalized_address,
                    "city": parcel.receiver_city,
                    "district": parcel.receiver_district,
                    "state": parcel.receiver_state,
                    "pincode": parcel.receiver_pincode,
                    "latitude": parcel.dest_latitude,
                    "longitude": parcel.dest_longitude,
                    "coordinate_source": parcel.dest_coordinate_source.value if parcel.dest_coordinate_source else None,
                    "verification_status": parcel.dest_verification_status.value if parcel.dest_verification_status else None,
                },
            },
            "parcel_specs": {
                "declared_weight_kg": declared_wt,
                "pickup_verified_weight_kg": verified_wt,
                "length_cm": parcel.length_cm,
                "width_cm": parcel.width_cm,
                "height_cm": parcel.height_cm,
                "volumetric_weight_kg": volumetric_wt,
                "chargeable_weight_kg": chargeable_wt,
                "weight_mismatch": weight_mismatch,
                "pickup_condition_notes": parcel.pickup_condition_notes,
            },
            "hubs": {
                "origin_branch": _serialize_branch_brief(orig_branch),
                "origin_hub": _serialize_branch_brief(orig_hub),
                "current_branch": _serialize_branch_brief(curr_branch),
                "dest_hub": _serialize_branch_brief(dest_hub),
                "dest_branch": _serialize_branch_brief(dest_branch),
                "middle_mile_applicable": middle_mile_applicable,
                "delivery_zone_key": parcel.delivery_zone_key,
                "hub_inventory": {
                    "id": active_hub_inv.id,
                    "hub_id": active_hub_inv.hub_id,
                    "sortation_bin": active_hub_inv.sortation_bin,
                    "staging_zone": active_hub_inv.staging_zone,
                    "status": active_hub_inv.status,
                    "received_at": _iso(active_hub_inv.received_at),
                    "sorted_at": _iso(active_hub_inv.sorted_at),
                    "dispatched_at": _iso(active_hub_inv.dispatched_at),
                }
                if active_hub_inv
                else None,
            },
            "journey": {
                "journey_id": journey.id if journey else None,
                "journey_model": journey_model,
                "bypass_hub": bool(journey.bypass_hub) if journey else (not middle_mile_applicable),
                "journey_status": journey.journey_status if journey else None,
                "journey_version": journey.journey_version if journey else 0,
                "current_leg_sequence": journey.current_leg_sequence if journey else None,
                "planned_distance_km": journey.planned_distance_km if journey else None,
                "planned_cost_inr": float(journey.planned_cost_inr) if (journey and journey.planned_cost_inr is not None) else None,
                "estimated_pickup_at": _iso(journey.estimated_pickup_at if journey else None),
                "estimated_delivery_at": _iso(journey.estimated_delivery_at if journey else None),
                "replanning_history": _safe_json_loads(journey.replanning_history_json, []) if journey else [],
                "legs": serialized_legs,
            },
            "first_mile": {
                "pickup_request_status": pickup_req.status if pickup_req else None,
                "dispatch_status": latest_dispatch_req.dispatch_status if latest_dispatch_req else None,
                "current_search_radius_m": latest_dispatch_req.current_search_radius_m if latest_dispatch_req else None,
                "wave_number": latest_dispatch_req.current_wave_number if latest_dispatch_req else None,
                "offer_count": len(dispatch_offers),
                "assignment": next((sa for sa in serialized_assignments if sa["assignment_type"] == "PICKUP"), None),
                "pickup_otp_verified": bool(parcel.pickup_otp_verified_at is not None),
                "pickup_otp_verified_at": _iso(parcel.pickup_otp_verified_at),
            },
            "origin_hub_ops": {
                "origin_received_at": _iso(parcel.origin_received_at),
                "origin_received_by": _serialize_user_brief(origin_received_by),
                "sorted_at": _iso(parcel.sorted_at),
                "sorted_by": _serialize_user_brief(sorted_by_user),
                "hub_inventory_rows": [
                    {
                        "id": hi.id,
                        "hub_id": hi.hub_id,
                        "sortation_bin": hi.sortation_bin,
                        "staging_zone": hi.staging_zone,
                        "status": hi.status,
                        "received_at": _iso(hi.received_at),
                        "sorted_at": _iso(hi.sorted_at),
                        "dispatched_at": _iso(hi.dispatched_at),
                    }
                    for hi in hub_inv_rows
                ],
            },
            "middle_mile": {
                "applicable": middle_mile_applicable,
                "reason": None if middle_mile_applicable else "Same-branch / direct routing model skips linehaul hub transfer",
                "batch": {
                    "id": active_batch.id,
                    "batch_code": active_batch.batch_code,
                    "status": active_batch.status,
                    "total_parcel_count": active_batch.total_parcel_count,
                    "total_weight_kg": active_batch.total_weight_kg,
                    "capacity_utilization_pct": active_batch.capacity_utilization_pct,
                    "planned_departure_at": _iso(active_batch.planned_departure_at),
                }
                if active_batch
                else None,
                "manifest": {
                    "id": active_manifest.id,
                    "manifest_number": active_manifest.manifest_number,
                    "status": active_manifest.status.value if active_manifest.status else None,
                    "seal_number": active_manifest.seal_number,
                    "origin_branch": resolve_branch_label(active_manifest.origin_branch),
                    "dest_branch": resolve_branch_label(active_manifest.dest_branch),
                    "driver": _serialize_user_brief(active_manifest.driver),
                    "vehicle": _serialize_vehicle_brief(active_manifest.vehicle),
                    "expected_parcel_count": active_manifest.expected_parcel_count,
                    "received_parcel_count": active_manifest.received_parcel_count,
                    "loaded_verified": bool(active_manifest_item.loaded_verified) if active_manifest_item else False,
                    "item_status": active_manifest_item.status.value if (active_manifest_item and active_manifest_item.status) else None,
                    "scanned_out_at": _iso(active_manifest_item.scanned_out_at if active_manifest_item else None),
                    "scanned_in_at": _iso(active_manifest_item.scanned_in_at if active_manifest_item else None),
                    "dispatched_at": _iso(active_manifest.dispatched_at),
                    "arrived_at": _iso(active_manifest.arrived_at),
                    "reconciled_at": _iso(active_manifest.reconciled_at),
                }
                if active_manifest
                else None,
            },
            "dest_hub_ops": {
                "dest_received_at": _iso(parcel.dest_received_at),
                "dest_received_by": _serialize_user_brief(dest_received_by),
                "reconciled": bool(active_manifest and active_manifest.reconciled_at is not None),
            },
            "last_mile": {
                "assignment": next((sa for sa in serialized_assignments if sa["assignment_type"] == "LAST_MILE"), None),
                "attempts": [
                    {
                        "id": da.id,
                        "attempt_number": da.attempt_number,
                        "status": da.status,
                        "failure_reason": da.failure_reason,
                        "notes": da.notes,
                        "attempted_at": _iso(da.attempted_at),
                        "latitude": da.latitude,
                        "longitude": da.longitude,
                    }
                    for da in delivery_attempts
                ],
                "proof_of_delivery": {
                    "id": pod.id,
                    "recipient_name": pod.recipient_name,
                    "confirmation_method": pod.confirmation_method,
                    "otp_verified": bool(pod.otp_verified),
                    "otp_verified_at": _iso(pod.otp_verified_at),
                    "has_signature": bool(pod.signature_url or pod.signature_hash),
                    "signature_url": pod.signature_url,
                    "has_photo": bool(pod.photo_url),
                    "photo_url": pod.photo_url,
                    "notes": pod.notes,
                    "delivered_at": _iso(pod.delivered_at),
                    "latitude": pod.latitude,
                    "longitude": pod.longitude,
                }
                if pod
                else None,
            },
            "assignments": serialized_assignments,
            "custody_chain": {
                "is_chain_valid": chain_valid,
                "tamper_detected": tamper_detected,
                "scan_count": len(custody_scans),
                "scans": [
                    {
                        "id": cs.id,
                        "scan_type": cs.scan_type.value if cs.scan_type else None,
                        "is_successful": bool(cs.is_successful),
                        "failure_reason": cs.failure_reason,
                        "scanned_by": _serialize_user_brief(cs.scanned_by),
                        "previous_location": cs.previous_location,
                        "new_location": cs.new_location,
                        "branch_id": cs.branch_id,
                        "vehicle_id": cs.vehicle_id,
                        "notes": cs.notes,
                        "record_hash": cs.record_hash[:16] + "..." if cs.record_hash else None,
                        "created_at": _iso(cs.created_at),
                    }
                    for cs in custody_scans
                ],
                "handovers": [
                    {
                        "id": h.id,
                        "handover_code": h.handover_code,
                        "handover_type": h.handover_type,
                        "status": h.status,
                        "qr_verified": bool(h.qr_verified),
                        "initiated_by": _serialize_user_brief(h.initiated_by),
                        "received_by": _serialize_user_brief(h.received_by),
                        "initiated_at": _iso(h.initiated_at),
                        "confirmed_at": _iso(h.confirmed_at),
                    }
                    for h in handovers
                ],
            },
            "activity_timeline": timeline_payload,
            "financial_summary": {
                "currency": invoice.currency if invoice else "INR",
                "base_charge": float(parcel.base_charge or 0.0),
                "weight_charge": float(parcel.weight_charge or 0.0),
                "service_charge": float(parcel.service_charge or 0.0),
                "tax_amount": float(parcel.tax_amount or 0.0),
                "cgst_amount": float(parcel.cgst_amount or 0.0),
                "sgst_amount": float(parcel.sgst_amount or 0.0),
                "igst_amount": float(parcel.igst_amount or 0.0),
                "discount_amount": float(parcel.discount_amount or 0.0),
                "total_charge": float(parcel.total_charge or 0.0),
                "paid_amount": round(paid_total, 2),
                "outstanding_amount": outstanding_amount,
                "refunded_amount": round(refunded_total, 2),
                "payment_status": parcel.payment_status.value if parcel.payment_status else None,
                "payment_method": parcel.payment_method or parcel.payment_method_preference,
                "dispatch_held_for_payment": bool(parcel.dispatch_held_for_payment),
                "is_cod": bool(parcel.is_cod),
                "cod_amount": float(parcel.cod_amount or 0.0),
                "cod_collected": {
                    "cod_ref": cod_col.cod_ref,
                    "collected_merchant_cod_amount": float(cod_col.collected_merchant_cod_amount or 0.0),
                    "payment_mode": cod_col.payment_mode,
                    "receipt_number": cod_col.receipt_number,
                    "status": cod_col.status,
                    "collected_at": _iso(cod_col.collected_at),
                }
                if cod_col
                else None,
                "cash_collections": [
                    {
                        "collection_ref": cc.collection_ref,
                        "collected_shipping_amount": float(cc.collected_shipping_amount or 0.0),
                        "receipt_number": cc.receipt_number,
                        "status": cc.status,
                        "collected_at": _iso(cc.collected_at),
                    }
                    for cc in cash_cols
                ],
                "quotation_number": quotation.quotation_number if quotation else None,
                "invoice": {
                    "invoice_number": invoice.invoice_number,
                    "status": invoice.status,
                    "total_inr": float(invoice.total_inr or 0.0),
                    "issued_at": _iso(invoice.issued_at),
                    "paid_at": _iso(invoice.paid_at),
                }
                if invoice
                else None,
                "payments": [
                    {
                        "payment_ref": p.payment_ref,
                        "provider": p.provider,
                        "payment_method": p.payment_method,
                        "expected_amount": float(p.expected_amount or 0.0),
                        "captured_amount": float(p.captured_amount or 0.0),
                        "status": p.status,
                        "captured_at": _iso(p.captured_at),
                    }
                    for p in payments
                ],
                "refunds": [
                    {
                        "refund_ref": r.refund_ref,
                        "requested_amount": float(r.requested_amount or 0.0),
                        "approved_amount": float(r.approved_amount) if r.approved_amount is not None else None,
                        "status": r.status,
                        "reason": r.reason,
                        "requested_at": _iso(r.requested_at),
                    }
                    for r in refunds
                ],
            },
            "exceptions_and_returns": {
                "rto_active": parcel.delivery_status
                in {
                    ParcelStatus.RETURN_TO_ORIGIN,
                    ParcelStatus.RETURN_IN_TRANSIT,
                    ParcelStatus.RETURNED_TO_SENDER,
                },
                "open_exception_count": len(open_exceptions),
                "exceptions": [
                    {
                        "id": ex.id,
                        "exception_type": ex.exception_type,
                        "severity": ex.severity,
                        "status": ex.status,
                        "title": ex.title,
                        "description": ex.description,
                        "resolution_notes": ex.resolution_notes,
                        "created_at": _iso(ex.created_at),
                        "resolved_at": _iso(ex.resolved_at),
                    }
                    for ex in exceptions
                ],
                "discrepancies": [
                    {
                        "id": td.id,
                        "discrepancy_type": td.discrepancy_type.value if td.discrepancy_type else None,
                        "severity": td.severity.value if td.severity else None,
                        "status": td.status.value if td.status else None,
                        "description": td.description,
                        "created_at": _iso(td.created_at),
                    }
                    for td in discrepancies
                ],
            },
            "documents": {
                "label_pdf_url": f"/api/v1/parcels/{parcel.tracking_number}/label",
                "thermal_label_pdf_url": f"/api/v1/parcels/{parcel.tracking_number}/label?format=thermal",
                "qr_code_available": bool(parcel.qr_code_data),
                "invoice_available": bool(invoice is not None),
                "invoice_number": invoice.invoice_number if invoice else None,
                "manifest_number": active_manifest.manifest_number if active_manifest else None,
                "pod_available": bool(pod is not None),
                "signature_available": bool(pod and (pod.signature_url or pod.signature_hash)),
                "photo_available": bool(pod and pod.photo_url),
            },
            "phase20_extensions": cls._load_phase20_parcel_extensions(db, parcel, current_user),
        }

    @staticmethod
    def _load_phase20_parcel_extensions(db: Session, parcel: Parcel, actor: User) -> Dict[str, Any]:
        from app.models.customer_ops import CustomerFeedback, ReturnRequest, SupportTicket
        from app.models.dispatch_network import DeliveryAttempt
        from app.models.operations_extended import (
            RescheduleRequest,
            SLAViolation,
            ShipmentIncident,
            WeightDiscrepancy,
        )

        is_staff = actor.role != UserRole.CUSTOMER
        attempts = db.query(DeliveryAttempt).filter(DeliveryAttempt.parcel_id == parcel.id).order_by(DeliveryAttempt.attempt_number.asc()).all()
        rescheds = db.query(RescheduleRequest).filter(RescheduleRequest.parcel_id == parcel.id).order_by(RescheduleRequest.created_at.desc()).all()
        returns = db.query(ReturnRequest).filter(ReturnRequest.parcel_id == parcel.id).order_by(ReturnRequest.created_at.desc()).all()
        incidents = db.query(ShipmentIncident).filter(ShipmentIncident.parcel_id == parcel.id).order_by(ShipmentIncident.created_at.desc()).all()
        wdiscs = db.query(WeightDiscrepancy).filter(WeightDiscrepancy.parcel_id == parcel.id).order_by(WeightDiscrepancy.created_at.desc()).all()
        tickets = db.query(SupportTicket).filter(SupportTicket.parcel_id == parcel.id).order_by(SupportTicket.created_at.desc()).all()
        sla_breaches = db.query(SLAViolation).filter(SLAViolation.parcel_id == parcel.id).order_by(SLAViolation.created_at.desc()).all()
        fb = db.query(CustomerFeedback).filter(CustomerFeedback.parcel_id == parcel.id).first()
        return {
            "delivery_attempts": [
                {
                    "attempt_number": a.attempt_number,
                    "status": a.status,
                    "failure_reason": a.failure_reason,
                    "attempted_at": _iso(a.attempted_at),
                }
                for a in attempts
            ],
            "reschedule_requests": [
                {
                    "id": r.id,
                    "request_type": r.request_type,
                    "status": r.status,
                    "requested_date": r.requested_date.isoformat() if r.requested_date else None,
                    "time_window": r.time_window,
                    "reason": r.reason,
                }
                for r in rescheds
            ],
            "returns": [
                {
                    "return_code": ret.return_code,
                    "return_type": ret.return_type,
                    "status": ret.status,
                    "reason_code": ret.reason_code,
                }
                for ret in returns
            ],
            "incidents": [
                {
                    "incident_code": inc.incident_code,
                    "category": inc.category,
                    "severity": inc.severity,
                    "status": inc.status,
                    "description": inc.description if is_staff else None,
                }
                for inc in incidents
            ],
            "weight_discrepancies": [
                {
                    "id": wd.id,
                    "declared_weight_kg": wd.declared_weight_kg,
                    "measured_weight_kg": wd.measured_weight_kg,
                    "chargeable_weight_kg": wd.chargeable_weight_kg,
                    "additional_charge_inr": float(wd.additional_charge_inr or 0),
                    "status": wd.status,
                }
                for wd in wdiscs
            ],
            "support_tickets": [
                {
                    "ticket_code": t.ticket_code,
                    "category": t.category,
                    "priority": t.priority,
                    "status": t.status,
                    "subject": t.subject,
                }
                for t in tickets
            ],
            "sla_violations": [
                {
                    "id": v.id,
                    "stage_name": v.stage_name,
                    "delay_minutes": v.delay_minutes,
                    "severity": v.severity,
                    "status": v.status,
                }
                for v in sla_breaches
            ],
            "feedback": {
                "delivery_rating": fb.delivery_rating,
                "service_rating": fb.service_rating,
                "comments": fb.comments,
            }
            if fb
            else None,
        }
