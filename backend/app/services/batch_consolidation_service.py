"""FFD Weight & Volume Batch Consolidation, Atomic Vehicle/Driver Reservation, Digital Load Scan, and Multi-Stop Hub Linehaul."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from typing import Any, Dict, List, Optional, Sequence
import uuid

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.branch import Branch
from app.models.dispatch_network import HubInventory, ShipmentJourney, ShipmentLeg
from app.models.enums import (
    ManifestItemStatus,
    ManifestStatus,
    ParcelStatus,
    UserRole,
    VehicleStatus,
    VehicleType,
)
from app.models.lifecycle import OperationalException
from app.models.linehaul import (
    DispatchBatch,
    DispatchBatchItem,
    LinehaulManifest,
    LinehaulManifestItem,
    VehicleCapacityReservation,
)
from app.models.parcel import Parcel
from app.models.user import User
from app.models.vehicle import Vehicle
from app.services.assignment_service import _lock_row
from app.services.audit_service import record_audit_log
from app.services.gpfd.presence_service import ensure_utc
from app.services.hub_orchestration_service import (
    CONSOLIDATION_MAX_WAIT_MINUTES,
    CONSOLIDATION_UTILIZATION_THRESHOLD_PCT,
    MANAGER_ROLES,
    OPERATOR_ROLES,
    HubOrchestrationService,
    compute_parcel_volume_cbm,
)
from app.services.notification_service import NotificationService
from app.services.outbox_service import OutboxService
from app.services.routing.graph_solvers import (
    VolumetricParcelItem,
    VolumetricVehicleSpec,
    pack_volumetric_ffd,
    select_best_fit_vehicle,
)
from app.services.state_machine import ShipmentStateMachine
from app.utils.qr_security import generate_secure_qr_code, verify_secure_qr_payload

LINEHAUL_CAPABLE_TYPES = {
    VehicleType.VAN,
    VehicleType.LIGHT_COMMERCIAL,
    VehicleType.MINI_TRUCK,
    VehicleType.MEDIUM_TRUCK,
    VehicleType.TRUCK,
    VehicleType.HEAVY_TRUCK,
    VehicleType.CONTAINER_TRUCK,
}


def _default_volume_cbm(vtype: VehicleType) -> float:
    defaults = {
        VehicleType.VAN: 4.5,
        VehicleType.LIGHT_COMMERCIAL: 6.5,
        VehicleType.MINI_TRUCK: 9.0,
        VehicleType.MEDIUM_TRUCK: 16.0,
        VehicleType.TRUCK: 24.0,
        VehicleType.HEAVY_TRUCK: 36.0,
        VehicleType.CONTAINER_TRUCK: 48.0,
    }
    return defaults.get(vtype, 5.0)


def _lock_by_id(db: Session, model: Any, row_id: int) -> Any:
    """Acquire row lock safely using existing _lock_row(query, db) helper."""
    return _lock_row(db.query(model).filter(model.id == row_id), db).first()


class BatchConsolidationService:
    """Handles FFD batch packing, split/merge, vehicle/driver reservation, load scans, and multi-stop hub trips."""

    @staticmethod
    def _recompute_batch_metrics(db: Session, batch: DispatchBatch, cap_weight_kg: float = 1000.0, cap_volume_cbm: float = 8.0) -> None:
        items = (
            db.query(DispatchBatchItem)
            .filter(DispatchBatchItem.batch_id == batch.id, DispatchBatchItem.status.in_(["ACTIVE", "LOADED"]))
            .all()
        )
        batch.total_parcel_count = len(items)
        batch.total_weight_kg = round(sum(float(i.weight_kg or 0.0) for i in items), 2)
        batch.total_volume_cbm = round(sum(float(i.volume_cbm or 0.0) for i in items), 4)
        w_pct = (batch.total_weight_kg / max(1.0, cap_weight_kg)) * 100.0
        v_pct = (batch.total_volume_cbm / max(0.01, cap_volume_cbm)) * 100.0
        batch.capacity_utilization_pct = round(max(w_pct, v_pct), 1)
        batch.version_id = int(batch.version_id or 1) + 1

    @classmethod
    def consolidate_hub_batches(
        cls,
        db: Session,
        current_user: User,
        hub_id: int,
        *,
        next_hub_id: Optional[int] = None,
        max_weight_kg: Optional[float] = None,
        max_volume_cbm: Optional[float] = None,
        commit: bool = True,
    ) -> Dict[str, Any]:
        """Run weight + volume First-Fit Decreasing consolidation over sorted HubInventory at a hub."""
        if current_user.role not in OPERATOR_ROLES:
            raise HTTPException(status_code=403, detail="Unauthorized role for batch consolidation")

        hub = db.query(Branch).filter(Branch.id == hub_id).first()
        if not hub:
            raise HTTPException(status_code=404, detail="Origin hub not found")
        HubOrchestrationService._assert_org_access(current_user, hub.organization_id)
        org_id = hub.organization_id

        q = db.query(HubInventory).filter(
            HubInventory.organization_id == org_id,
            HubInventory.hub_id == hub_id,
            HubInventory.status.in_(["SORTED", "STAGED"]),
            HubInventory.staging_zone != "HOLD",
            HubInventory.staging_zone != "LOCAL_DELIVERY",
            HubInventory.next_hub_id.isnot(None),
        )
        if next_hub_id is not None:
            q = q.filter(HubInventory.next_hub_id == next_hub_id)
        inv_rows = q.all()
        if not inv_rows:
            return {"hub_id": hub_id, "batches_created": [], "unassigned": [], "message": "No eligible sorted parcels to batch"}

        # Exclude parcels already active on a batch
        active_parcel_ids = {
            row[0]
            for row in db.query(DispatchBatchItem.parcel_id)
            .filter(
                DispatchBatchItem.organization_id == org_id,
                DispatchBatchItem.status.in_(["ACTIVE", "LOADED"]),
            )
            .all()
        }

        if max_weight_kg is None or max_volume_cbm is None:
            top_veh = (
                db.query(Vehicle)
                .filter(
                    Vehicle.organization_id == org_id,
                    Vehicle.is_active == True,
                    Vehicle.vehicle_type.in_(LINEHAUL_CAPABLE_TYPES),
                )
                .order_by(Vehicle.max_weight_kg.desc())
                .first()
            )
            eff_weight = float(max_weight_kg or (top_veh.max_weight_kg if top_veh else 1000.0))
            eff_volume = float(max_volume_cbm or ((top_veh.max_volume_cbm or _default_volume_cbm(top_veh.vehicle_type)) if top_veh else 8.0))
        else:
            eff_weight = float(max_weight_kg)
            eff_volume = float(max_volume_cbm)

        candidates: List[VolumetricParcelItem] = []
        inv_by_parcel: Dict[int, HubInventory] = {}
        parcel_map: Dict[int, Parcel] = {}
        for inv in inv_rows:
            if inv.parcel_id in active_parcel_ids:
                continue
            p = inv.parcel
            if not p:
                continue
            inv_by_parcel[p.id] = inv
            parcel_map[p.id] = p
            journey = db.query(ShipmentJourney).filter(ShipmentJourney.parcel_id == p.id).first()
            deadline_dt = ensure_utc(p.expected_delivery_date) or (datetime.now(timezone.utc) + timedelta(days=2))
            candidates.append(
                VolumetricParcelItem(
                    parcel_id=p.id,
                    tracking_number=p.tracking_number,
                    weight_kg=float(p.weight_kg or 1.0),
                    volume_cbm=compute_parcel_volume_cbm(p),
                    next_hub_id=inv.next_hub_id,
                    final_dest_hub_id=journey.dest_hub_id if journey and journey.dest_hub_id else p.dest_branch_id,
                    priority=p.service_type.value if p.service_type else "NORMAL",
                    deadline_epoch=deadline_dt.timestamp(),
                )
            )

        if not candidates:
            return {"hub_id": hub_id, "batches_created": [], "unassigned": [], "message": "All candidate parcels already batched"}

        plans, unassigned = pack_volumetric_ffd(candidates, max_weight_kg=eff_weight, max_volume_cbm=eff_volume)
        created_batches: List[Dict[str, Any]] = []
        now = datetime.now(timezone.utc)

        for plan in plans:
            batch_code = f"BATCH-{hub.branch_code[:6]}-{uuid.uuid4().hex[:6].upper()}"
            deadlines = [
                ensure_utc(parcel_map[pid].expected_delivery_date)
                for pid in plan.parcel_ids
                if parcel_map[pid].expected_delivery_date is not None
            ]
            batch = DispatchBatch(
                batch_code=batch_code,
                organization_id=org_id,
                origin_hub_id=hub_id,
                next_hub_id=plan.next_hub_id,
                final_dest_hub_id=plan.final_dest_hub_id,
                delivery_priority=plan.priority,
                status="OPEN",
                total_parcel_count=len(plan.parcel_ids),
                total_weight_kg=plan.total_weight_kg,
                total_volume_cbm=plan.total_volume_cbm,
                capacity_utilization_pct=plan.utilization_pct,
                earliest_deadline_at=min(deadlines) if deadlines else None,
                planned_departure_at=now + timedelta(minutes=30 if plan.priority == "EXPRESS" else CONSOLIDATION_MAX_WAIT_MINUTES),
                audit_notes_json=json.dumps(
                    [
                        {
                            "event": "BATCH_CONSOLIDATED_FFD",
                            "by_user_id": current_user.id,
                            "at": now.isoformat(),
                            "utilization_pct": plan.utilization_pct,
                        }
                    ]
                ),
            )
            db.add(batch)
            db.flush()

            for pid in plan.parcel_ids:
                p = parcel_map[pid]
                db.add(
                    DispatchBatchItem(
                        batch_id=batch.id,
                        parcel_id=pid,
                        organization_id=org_id,
                        weight_kg=float(p.weight_kg or 1.0),
                        volume_cbm=compute_parcel_volume_cbm(p),
                        status="ACTIVE",
                    )
                )
                inv = inv_by_parcel[pid]
                inv.status = "BATCHED"

            OutboxService.enqueue(
                db,
                event_type="BATCH_CREATED",
                aggregate_type="DISPATCH_BATCH",
                aggregate_id=batch.id,
                organization_id=org_id,
                branch_id=hub_id,
                actor_user_id=current_user.id,
                idempotency_key=f"batch-created:{batch.id}",
                payload={
                    "batch_code": batch.batch_code,
                    "origin_hub_id": hub_id,
                    "next_hub_id": batch.next_hub_id,
                    "parcel_count": batch.total_parcel_count,
                    "total_weight_kg": batch.total_weight_kg,
                    "total_volume_cbm": batch.total_volume_cbm,
                    "utilization_pct": batch.capacity_utilization_pct,
                },
            )
            created_batches.append(cls.serialize_batch(db, batch))

        if commit:
            db.commit()
        return {
            "hub_id": hub_id,
            "batches_created": created_batches,
            "unassigned": [
                {"parcel_id": u.parcel_id, "tracking_number": u.tracking_number, "reason_code": u.reason_code, "explanation": u.explanation}
                for u in unassigned
            ],
        }

    @classmethod
    def split_batch(
        cls,
        db: Session,
        current_user: User,
        batch_id: int,
        parcel_ids_to_split: Sequence[int],
        *,
        reason: str = "Manager split consolidation batch",
        commit: bool = True,
    ) -> Dict[str, Any]:
        """Split selected parcels out of an undispatched batch into a new sibling batch with audit trail."""
        if current_user.role not in MANAGER_ROLES:
            raise HTTPException(status_code=403, detail="Only managers/admins can split dispatch batches")
        batch = _lock_by_id(db, DispatchBatch, batch_id)
        if not batch:
            raise HTTPException(status_code=404, detail="Dispatch batch not found")
        HubOrchestrationService._assert_org_access(current_user, batch.organization_id)
        if batch.status not in {"OPEN", "READY", "QUEUED_NO_VEHICLE"}:
            raise HTTPException(status_code=409, detail=f"Cannot split batch in '{batch.status}' status")

        move_ids = {int(pid) for pid in parcel_ids_to_split}
        active_items = (
            db.query(DispatchBatchItem)
            .filter(DispatchBatchItem.batch_id == batch.id, DispatchBatchItem.status == "ACTIVE")
            .all()
        )
        to_move = [item for item in active_items if item.parcel_id in move_ids]
        remaining = [item for item in active_items if item.parcel_id not in move_ids]
        if not to_move or not remaining:
            raise HTTPException(status_code=400, detail="Split requires at least 1 moved parcel and 1 remaining parcel")

        now = datetime.now(timezone.utc)
        hub = db.query(Branch).filter(Branch.id == batch.origin_hub_id).first()
        new_code = f"BATCH-{hub.branch_code[:6] if hub else 'HUB'}-{uuid.uuid4().hex[:6].upper()}"
        new_batch = DispatchBatch(
            batch_code=new_code,
            organization_id=batch.organization_id,
            origin_hub_id=batch.origin_hub_id,
            next_hub_id=batch.next_hub_id,
            final_dest_hub_id=batch.final_dest_hub_id,
            delivery_priority=batch.delivery_priority,
            status="OPEN",
            audit_notes_json=json.dumps([{"event": "SPLIT_FROM", "source_batch_id": batch.id, "reason": reason, "at": now.isoformat()}]),
        )
        db.add(new_batch)
        db.flush()

        for item in to_move:
            item.batch_id = new_batch.id
        db.flush()
        cls._recompute_batch_metrics(db, batch)
        cls._recompute_batch_metrics(db, new_batch)

        audit_list = json.loads(batch.audit_notes_json) if batch.audit_notes_json else []
        audit_list.append({"event": "SPLIT_TO", "target_batch_id": new_batch.id, "reason": reason, "by_user_id": current_user.id, "at": now.isoformat()})
        batch.audit_notes_json = json.dumps(audit_list)

        if commit:
            db.commit()
        return {"source_batch": cls.serialize_batch(db, batch), "new_batch": cls.serialize_batch(db, new_batch)}

    @classmethod
    def merge_batches(
        cls,
        db: Session,
        current_user: User,
        target_batch_id: int,
        source_batch_id: int,
        *,
        reason: str = "Manager merged compatible hub batches",
        commit: bool = True,
    ) -> Dict[str, Any]:
        """Merge two compatible undispatched batches heading toward the same next hub."""
        if current_user.role not in MANAGER_ROLES:
            raise HTTPException(status_code=403, detail="Only managers/admins can merge dispatch batches")
        if target_batch_id == source_batch_id:
            raise HTTPException(status_code=400, detail="Source and target batch must differ")

        target = _lock_by_id(db, DispatchBatch, target_batch_id)
        source = _lock_by_id(db, DispatchBatch, source_batch_id)
        if not target or not source:
            raise HTTPException(status_code=404, detail="Dispatch batch not found")
        HubOrchestrationService._assert_org_access(current_user, target.organization_id)
        if target.organization_id != source.organization_id or target.origin_hub_id != source.origin_hub_id or target.next_hub_id != source.next_hub_id:
            raise HTTPException(status_code=409, detail="Batches must share organization, origin hub, and next hub to merge")
        if target.status not in {"OPEN", "READY", "QUEUED_NO_VEHICLE"} or source.status not in {"OPEN", "READY", "QUEUED_NO_VEHICLE"}:
            raise HTTPException(status_code=409, detail="Only undispatched batches can be merged")

        now = datetime.now(timezone.utc)
        src_items = (
            db.query(DispatchBatchItem)
            .filter(DispatchBatchItem.batch_id == source.id, DispatchBatchItem.status == "ACTIVE")
            .all()
        )
        for item in src_items:
            item.batch_id = target.id
        source.status = "MERGED"
        source.total_parcel_count = 0
        source.total_weight_kg = 0.0
        source.total_volume_cbm = 0.0
        db.flush()
        cls._recompute_batch_metrics(db, target)

        audit_list = json.loads(target.audit_notes_json) if target.audit_notes_json else []
        audit_list.append({"event": "MERGED_SOURCE", "source_batch_id": source.id, "reason": reason, "by_user_id": current_user.id, "at": now.isoformat()})
        target.audit_notes_json = json.dumps(audit_list)

        if commit:
            db.commit()
        return cls.serialize_batch(db, target)

    @classmethod
    def evaluate_dispatch_readiness(cls, batch: DispatchBatch, *, manual_override_reason: Optional[str] = None) -> Dict[str, Any]:
        """Hybrid linehaul trigger check: >=80% utilization OR >=120 min consolidation wait OR EXPRESS OR manual override."""
        now = datetime.now(timezone.utc)
        created = ensure_utc(batch.created_at) or now
        waited_min = (now - created).total_seconds() / 60.0
        util_ok = float(batch.capacity_utilization_pct or 0.0) >= CONSOLIDATION_UTILIZATION_THRESHOLD_PCT
        wait_ok = waited_min >= CONSOLIDATION_MAX_WAIT_MINUTES
        express_ok = (batch.delivery_priority or "").upper() in {"EXPRESS", "URGENT", "SAME_DAY"}
        manual_ok = bool(manual_override_reason and len(manual_override_reason.strip()) >= 4)
        trigger = (
            "MANUAL_OVERRIDE"
            if manual_ok
            else ("EXPRESS_PRIORITY" if express_ok else ("CAPACITY_THRESHOLD" if util_ok else ("WAIT_WINDOW_ELAPSED" if wait_ok else "WAITING")))
        )
        return {
            "ready_for_dispatch": util_ok or wait_ok or express_ok or manual_ok,
            "trigger": trigger,
            "utilization_pct": float(batch.capacity_utilization_pct or 0.0),
            "waited_minutes": round(waited_min, 1),
        }

    @classmethod
    def allocate_vehicle_and_driver_to_batch(
        cls,
        db: Session,
        current_user: User,
        batch_id: int,
        *,
        vehicle_id: Optional[int] = None,
        driver_id: Optional[int] = None,
        manual_override_reason: Optional[str] = None,
        commit: bool = True,
    ) -> Dict[str, Any]:
        """
        Atomically reserve smallest suitable Vehicle + Driver via VehicleCapacityReservation,
        create linked LinehaulManifest, or queue batch gracefully if no vehicle is free.
        """
        if current_user.role not in OPERATOR_ROLES:
            raise HTTPException(status_code=403, detail="Unauthorized role for batch vehicle allocation")

        batch = _lock_by_id(db, DispatchBatch, batch_id)
        if not batch:
            raise HTTPException(status_code=404, detail="Dispatch batch not found")
        HubOrchestrationService._assert_org_access(current_user, batch.organization_id)
        if batch.status in {"DISPATCHED", "COMPLETED", "MERGED"}:
            raise HTTPException(status_code=409, detail=f"Batch already in '{batch.status}' state")

        org_id = batch.organization_id
        now = datetime.now(timezone.utc)
        readiness = cls.evaluate_dispatch_readiness(batch, manual_override_reason=manual_override_reason)

        # Find vehicles currently reserved
        busy_vehicle_ids = {
            r[0]
            for r in db.query(VehicleCapacityReservation.vehicle_id)
            .filter(VehicleCapacityReservation.status.in_(["ACTIVE", "IN_TRANSIT"]))
            .all()
        }
        busy_driver_ids = {
            r[0]
            for r in db.query(VehicleCapacityReservation.driver_id)
            .filter(
                VehicleCapacityReservation.driver_id.isnot(None),
                VehicleCapacityReservation.status.in_(["ACTIVE", "IN_TRANSIT"]),
            )
            .all()
        }

        chosen_vehicle: Optional[Vehicle] = None
        if vehicle_id is not None:
            v = _lock_by_id(db, Vehicle, vehicle_id)
            if not v or v.organization_id != org_id or not v.is_active:
                raise HTTPException(status_code=404, detail="Selected vehicle not found in organization")
            if v.id in busy_vehicle_ids or v.status not in {VehicleStatus.AVAILABLE, VehicleStatus.ASSIGNED}:
                raise HTTPException(status_code=409, detail="Selected vehicle is currently reserved or unavailable")
            if float(v.max_weight_kg or 0.0) < float(batch.total_weight_kg or 0.0):
                raise HTTPException(status_code=409, detail="Selected vehicle capacity is lower than batch weight")
            chosen_vehicle = v
        else:
            veh_pool = (
                db.query(Vehicle)
                .filter(
                    Vehicle.organization_id == org_id,
                    Vehicle.is_active == True,
                    Vehicle.status == VehicleStatus.AVAILABLE,
                    Vehicle.vehicle_type.in_(LINEHAUL_CAPABLE_TYPES),
                )
                .all()
            )
            avail_specs = [
                VolumetricVehicleSpec(
                    vehicle_id=v.id,
                    vehicle_number=v.vehicle_number,
                    vehicle_type=v.vehicle_type,
                    max_weight_kg=float(v.max_weight_kg or 0.0),
                    max_volume_cbm=float(v.max_volume_cbm or _default_volume_cbm(v.vehicle_type)),
                )
                for v in veh_pool
                if v.id not in busy_vehicle_ids
            ]
            # Prefer hub-local vehicles first, then organization-wide pool
            hub_specs = [s for s in avail_specs if any(v.id == s.vehicle_id and v.branch_id == batch.origin_hub_id for v in veh_pool)]
            best_spec = select_best_fit_vehicle(hub_specs, float(batch.total_weight_kg), float(batch.total_volume_cbm)) or select_best_fit_vehicle(
                avail_specs, float(batch.total_weight_kg), float(batch.total_volume_cbm)
            )
            if best_spec:
                chosen_vehicle = _lock_by_id(db, Vehicle, best_spec.vehicle_id)

        if not chosen_vehicle:
            batch.status = "QUEUED_NO_VEHICLE"
            audit_list = json.loads(batch.audit_notes_json) if batch.audit_notes_json else []
            audit_list.append({"event": "QUEUED_NO_VEHICLE", "at": now.isoformat(), "required_kg": batch.total_weight_kg})
            batch.audit_notes_json = json.dumps(audit_list)
            if commit:
                db.commit()
            return {"status": "QUEUED_NO_VEHICLE", "batch": cls.serialize_batch(db, batch), "readiness": readiness}

        chosen_driver: Optional[User] = None
        if driver_id is not None:
            d = db.query(User).filter(User.id == driver_id, User.organization_id == org_id, User.is_active == True).first()
            if not d:
                raise HTTPException(status_code=404, detail="Selected driver not found in organization")
            if d.id in busy_driver_ids:
                raise HTTPException(status_code=409, detail="Selected driver is already reserved on another active trip")
            chosen_driver = d
        else:
            if chosen_vehicle.assigned_employee_id and chosen_vehicle.assigned_employee_id not in busy_driver_ids:
                cand_d = db.query(User).filter(User.id == chosen_vehicle.assigned_employee_id, User.is_active == True).first()
                if cand_d:
                    chosen_driver = cand_d
            if chosen_driver is None:
                drv_pool = (
                    db.query(User)
                    .filter(
                        User.organization_id == org_id,
                        User.is_active == True,
                        User.role == UserRole.DELIVERY_AGENT,
                    )
                    .all()
                )
                free_drvs = [u for u in drv_pool if u.id not in busy_driver_ids]
                # Prefer truck/linehaul designation or hub-local agent
                free_drvs.sort(
                    key=lambda u: (
                        0 if u.branch_id == batch.origin_hub_id else 1,
                        0 if u.designation and ("driver" in u.designation.lower() or "linehaul" in u.designation.lower()) else 1,
                        u.id,
                    )
                )
                chosen_driver = free_drvs[0] if free_drvs else None

        # Create/sync linked LinehaulManifest
        dest_id = batch.next_hub_id or batch.final_dest_hub_id or batch.origin_hub_id
        manifest_number = f"LH-{uuid.uuid4().hex[:8].upper()}"
        _, manifest_qr = generate_secure_qr_code(manifest_number)
        manifest = (
            db.query(LinehaulManifest).filter(LinehaulManifest.id == batch.manifest_id).first()
            if batch.manifest_id
            else None
        )
        if not manifest:
            manifest = LinehaulManifest(
                organization_id=org_id,
                manifest_number=manifest_number,
                origin_branch_id=batch.origin_hub_id,
                dest_branch_id=dest_id,
                vehicle_id=chosen_vehicle.id,
                driver_id=chosen_driver.id if chosen_driver else None,
                seal_number=f"SEAL-{uuid.uuid4().hex[:6].upper()}",
                status=ManifestStatus.SEALED,
                notes=f"Auto-allocated for dispatch batch {batch.batch_code} ({readiness['trigger']})",
                created_by_id=current_user.id,
                allocated_by_id=current_user.id,
                planned_departure_at=batch.planned_departure_at or now,
                qr_code_data=manifest_qr,
            )
            db.add(manifest)
            db.flush()
            batch.manifest_id = manifest.id
        else:
            manifest.vehicle_id = chosen_vehicle.id
            manifest.driver_id = chosen_driver.id if chosen_driver else None

        batch_items = (
            db.query(DispatchBatchItem)
            .filter(DispatchBatchItem.batch_id == batch.id, DispatchBatchItem.status.in_(["ACTIVE", "LOADED"]))
            .all()
        )
        existing_m_pids = {mi.parcel_id for mi in manifest.items}
        for bi in batch_items:
            if bi.parcel_id not in existing_m_pids:
                db.add(
                    LinehaulManifestItem(
                        manifest_id=manifest.id,
                        parcel_id=bi.parcel_id,
                        status=ManifestItemStatus.EXPECTED,
                        is_active=True,
                        loaded_verified=(bi.status == "LOADED"),
                    )
                )
            # Attach batch_id & manifest_id to matching ShipmentLeg
            legs = (
                db.query(ShipmentLeg)
                .join(ShipmentJourney, ShipmentJourney.id == ShipmentLeg.journey_id)
                .filter(
                    ShipmentJourney.parcel_id == bi.parcel_id,
                    ShipmentLeg.leg_type == "HUB_TO_HUB",
                    ShipmentLeg.origin_branch_id == batch.origin_hub_id,
                    ShipmentLeg.status != "COMPLETED",
                )
                .all()
            )
            for leg in legs:
                leg.batch_id = batch.id
                leg.linehaul_manifest_id = manifest.id
                leg.assigned_vehicle_id = chosen_vehicle.id
                leg.assigned_agent_id = chosen_driver.id if chosen_driver else None

        try:
            reservation = VehicleCapacityReservation(
                organization_id=org_id,
                vehicle_id=chosen_vehicle.id,
                driver_id=chosen_driver.id if chosen_driver else None,
                batch_id=batch.id,
                manifest_id=manifest.id,
                reserved_weight_kg=batch.total_weight_kg,
                reserved_volume_cbm=batch.total_volume_cbm,
                status="ACTIVE",
                window_start=now,
                window_end=now + timedelta(hours=6),
            )
            db.add(reservation)
            db.flush()
        except IntegrityError:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Vehicle or driver reservation conflict detected. Please retry allocation.",
            )

        chosen_vehicle.status = VehicleStatus.ASSIGNED
        batch.allocated_vehicle_id = chosen_vehicle.id
        batch.allocated_driver_id = chosen_driver.id if chosen_driver else None
        batch.status = "READY"
        manifest.expected_parcel_count = len(batch_items)
        manifest.total_weight_kg = batch.total_weight_kg

        audit_list = json.loads(batch.audit_notes_json) if batch.audit_notes_json else []
        audit_list.append(
            {
                "event": "VEHICLE_DRIVER_RESERVED",
                "vehicle_id": chosen_vehicle.id,
                "driver_id": chosen_driver.id if chosen_driver else None,
                "trigger": readiness["trigger"],
                "manual_override_reason": manual_override_reason,
                "by_user_id": current_user.id,
                "at": now.isoformat(),
            }
        )
        batch.audit_notes_json = json.dumps(audit_list)

        if chosen_driver:
            NotificationService.send_in_app_to_user(
                db,
                chosen_driver,
                organization_id=org_id,
                branch_id=batch.origin_hub_id,
                category="LINEHAUL",
                severity="INFO",
                title=f"Linehaul Batch {batch.batch_code} Assigned",
                message_body=(
                    f"Vehicle {chosen_vehicle.vehicle_number} reserved for {batch.total_parcel_count} parcel(s) "
                    f"({batch.total_weight_kg:.1f} kg). Complete QR load scan before departure."
                ),
                template_id="LINEHAUL_BATCH_ASSIGNED",
                action_url="/linehaul",
                dedup_key=f"batch_drv:{batch.id}:{chosen_driver.id}",
            )

        OutboxService.enqueue(
            db,
            event_type="VEHICLE_RESERVED",
            aggregate_type="DISPATCH_BATCH",
            aggregate_id=batch.id,
            organization_id=org_id,
            branch_id=batch.origin_hub_id,
            actor_user_id=current_user.id,
            idempotency_key=f"veh-reserved:{batch.id}:{chosen_vehicle.id}",
            payload={
                "batch_code": batch.batch_code,
                "vehicle_id": chosen_vehicle.id,
                "vehicle_number": chosen_vehicle.vehicle_number,
                "driver_id": chosen_driver.id if chosen_driver else None,
                "manifest_number": manifest.manifest_number,
            },
        )
        if commit:
            db.commit()
        return {
            "status": "RESERVED",
            "readiness": readiness,
            "batch": cls.serialize_batch(db, batch),
            "manifest_id": manifest.id,
            "manifest_number": manifest.manifest_number,
        }

    @classmethod
    def scan_load_batch_parcel(
        cls,
        db: Session,
        current_user: User,
        batch_id: int,
        qr_payload: str,
        *,
        commit: bool = True,
    ) -> Dict[str, Any]:
        """Verify physical parcel QR belongs to DispatchBatch and mark item + manifest loaded."""
        if current_user.role not in OPERATOR_ROLES:
            raise HTTPException(status_code=403, detail="Unauthorized role for linehaul load scan")

        batch = _lock_by_id(db, DispatchBatch, batch_id)
        if not batch:
            raise HTTPException(status_code=404, detail="Dispatch batch not found")
        HubOrchestrationService._assert_org_access(current_user, batch.organization_id)

        try:
            decoded = verify_secure_qr_payload((qr_payload or "").strip())
            tracking_number = decoded["tracking_number"]
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=f"Invalid parcel QR: {exc}")

        parcel = db.query(Parcel).filter(Parcel.tracking_number == tracking_number).first()
        if not parcel:
            raise HTTPException(status_code=404, detail="Parcel not found")

        item = (
            db.query(DispatchBatchItem)
            .filter(
                DispatchBatchItem.batch_id == batch.id,
                DispatchBatchItem.parcel_id == parcel.id,
                DispatchBatchItem.status.in_(["ACTIVE", "LOADED"]),
            )
            .first()
        )
        if not item:
            raise HTTPException(
                status_code=400,
                detail=f"Parcel {tracking_number} is NOT assigned to dispatch batch {batch.batch_code}",
            )

        now = datetime.now(timezone.utc)
        item.status = "LOADED"
        if batch.manifest_id:
            mi = (
                db.query(LinehaulManifestItem)
                .filter(LinehaulManifestItem.manifest_id == batch.manifest_id, LinehaulManifestItem.parcel_id == parcel.id)
                .first()
            )
            if mi:
                mi.loaded_verified = True
                mi.loaded_by_id = current_user.id
                mi.scanned_out_at = now

        if commit:
            db.commit()
        loaded_cnt = (
            db.query(DispatchBatchItem)
            .filter(DispatchBatchItem.batch_id == batch.id, DispatchBatchItem.status == "LOADED")
            .count()
        )
        return {
            "batch_id": batch.id,
            "batch_code": batch.batch_code,
            "tracking_number": tracking_number,
            "loaded_verified": True,
            "loaded_count": loaded_cnt,
            "total_parcel_count": batch.total_parcel_count,
        }

    @classmethod
    def dispatch_batch_linehaul(
        cls,
        db: Session,
        current_user: User,
        batch_id: int,
        *,
        stop_hub_ids: Optional[Sequence[int]] = None,
        require_load_scan: bool = True,
        commit: bool = True,
    ) -> Dict[str, Any]:
        """Dispatch consolidated batch onto multi-stop linehaul transit with vehicle & leg status transitions."""
        if current_user.role not in OPERATOR_ROLES:
            raise HTTPException(status_code=403, detail="Unauthorized role for linehaul departure")

        batch = _lock_by_id(db, DispatchBatch, batch_id)
        if not batch:
            raise HTTPException(status_code=404, detail="Dispatch batch not found")
        HubOrchestrationService._assert_org_access(current_user, batch.organization_id)
        if batch.status == "DISPATCHED":
            raise HTTPException(status_code=409, detail="Batch is already dispatched")

        if not batch.allocated_vehicle_id or not batch.manifest_id:
            alloc = cls.allocate_vehicle_and_driver_to_batch(db, current_user, batch.id, manual_override_reason="Auto-allocate at dispatch", commit=False)
            if alloc.get("status") == "QUEUED_NO_VEHICLE":
                raise HTTPException(status_code=409, detail="No available linehaul vehicle/driver; batch queued")

        items = (
            db.query(DispatchBatchItem)
            .filter(DispatchBatchItem.batch_id == batch.id, DispatchBatchItem.status.in_(["ACTIVE", "LOADED"]))
            .all()
        )
        if not items:
            raise HTTPException(status_code=400, detail="Batch contains no parcels to dispatch")
        if require_load_scan and any(i.status != "LOADED" for i in items):
            unloaded = [i.parcel.tracking_number for i in items if i.status != "LOADED" and i.parcel]
            raise HTTPException(
                status_code=400,
                detail=f"QR load scan incomplete before departure for: {', '.join(unloaded[:5])}",
            )

        now = datetime.now(timezone.utc)
        manifest = db.query(LinehaulManifest).filter(LinehaulManifest.id == batch.manifest_id).first()
        vehicle = _lock_by_id(db, Vehicle, batch.allocated_vehicle_id) if batch.allocated_vehicle_id else None
        dest_branch = db.query(Branch).filter(Branch.id == (batch.next_hub_id or batch.final_dest_hub_id)).first()

        # Store multi-stop itinerary order if provided or derive from parcel next_hub/dest_hub
        stops = [int(s) for s in stop_hub_ids] if stop_hub_ids else ([int(batch.next_hub_id)] if batch.next_hub_id else [])
        if manifest:
            manifest.status = ManifestStatus.IN_TRANSIT
            manifest.dispatched_at = now
            manifest.seal_verified = True
            manifest.notes = json.dumps({"stops": stops, "batch_code": batch.batch_code})

        if vehicle:
            vehicle.status = VehicleStatus.IN_TRANSIT
            vehicle.current_load_kg = batch.total_weight_kg

        resv = (
            db.query(VehicleCapacityReservation)
            .filter(VehicleCapacityReservation.batch_id == batch.id, VehicleCapacityReservation.status == "ACTIVE")
            .first()
        )
        if resv:
            resv.status = "IN_TRANSIT"

        for bi in items:
            p = _lock_by_id(db, Parcel, bi.parcel_id)
            if p and p.delivery_status != ParcelStatus.IN_TRANSIT and ShipmentStateMachine.is_transition_allowed(
                p.delivery_status, ParcelStatus.IN_TRANSIT
            ):
                ShipmentStateMachine.transition(
                    db=db,
                    current_user=current_user,
                    parcel=p,
                    to_status=ParcelStatus.IN_TRANSIT,
                    remarks=f"Dispatched in batch {batch.batch_code} to {dest_branch.branch_name if dest_branch else 'Next Hub'}",
                    location_name=dest_branch.branch_name if dest_branch else "Linehaul Corridor",
                    branch_id=batch.origin_hub_id,
                    source="BATCH_LINEHAUL",
                    commit=False,
                    allow_system_transition=True,
                )
            if p:
                p.current_vehicle_id = vehicle.id if vehicle else None
            inv = (
                db.query(HubInventory)
                .filter(HubInventory.parcel_id == bi.parcel_id, HubInventory.status.in_(["RECEIVED", "SORTED", "STAGED", "BATCHED"]))
                .first()
            )
            if inv:
                inv.status = "DISPATCHED"
                inv.dispatched_at = now

            leg = (
                db.query(ShipmentLeg)
                .join(ShipmentJourney, ShipmentJourney.id == ShipmentLeg.journey_id)
                .filter(
                    ShipmentJourney.parcel_id == bi.parcel_id,
                    ShipmentLeg.leg_type == "HUB_TO_HUB",
                    ShipmentLeg.origin_branch_id == batch.origin_hub_id,
                    ShipmentLeg.status != "COMPLETED",
                )
                .first()
            )
            if leg:
                leg.status = "IN_PROGRESS"
                leg.started_at = leg.started_at or now

        batch.status = "DISPATCHED"
        OutboxService.enqueue(
            db,
            event_type="BATCH_DISPATCHED",
            aggregate_type="DISPATCH_BATCH",
            aggregate_id=batch.id,
            organization_id=batch.organization_id,
            branch_id=batch.origin_hub_id,
            actor_user_id=current_user.id,
            idempotency_key=f"batch-dispatched:{batch.id}",
            payload={
                "batch_code": batch.batch_code,
                "stops": stops,
                "vehicle_id": vehicle.id if vehicle else None,
                "manifest_number": manifest.manifest_number if manifest else None,
            },
        )
        if commit:
            db.commit()
        return {"status": "DISPATCHED", "stops": stops, "batch": cls.serialize_batch(db, batch)}

    @classmethod
    def unload_at_intermediate_or_dest_hub(
        cls,
        db: Session,
        current_user: User,
        batch_id: int,
        hub_id: int,
        *,
        tracking_numbers: Optional[Sequence[str]] = None,
        measured_weights: Optional[Dict[str, float]] = None,
        commit: bool = True,
    ) -> Dict[str, Any]:
        """
        Multi-hub trip unloading guard:
        - Unloads parcels destined for `hub_id` (or completing their HUB_TO_HUB leg ending at `hub_id`).
        - Blocks premature unloading of parcels destined only for later hubs!
        - Releases vehicle/driver reservation once all active parcels in batch are unloaded.
        """
        if current_user.role not in OPERATOR_ROLES:
            raise HTTPException(status_code=403, detail="Unauthorized role for linehaul hub unload")

        batch = _lock_by_id(db, DispatchBatch, batch_id)
        if not batch:
            raise HTTPException(status_code=404, detail="Dispatch batch not found")
        HubOrchestrationService._assert_org_access(current_user, batch.organization_id)

        hub = db.query(Branch).filter(Branch.id == hub_id, Branch.organization_id == batch.organization_id).first()
        if not hub:
            raise HTTPException(status_code=404, detail="Unload hub not found")

        active_items = (
            db.query(DispatchBatchItem)
            .filter(DispatchBatchItem.batch_id == batch.id, DispatchBatchItem.status.in_(["ACTIVE", "LOADED"]))
            .all()
        )
        requested_tns = {t.strip().upper() for t in tracking_numbers} if tracking_numbers else None
        unloaded: List[str] = []
        retained_on_truck: List[str] = []
        now = datetime.now(timezone.utc)

        for bi in active_items:
            p = bi.parcel
            if not p:
                continue
            tn = p.tracking_number
            journey = db.query(ShipmentJourney).filter(ShipmentJourney.parcel_id == p.id).first()
            matching_leg = None
            if journey:
                matching_leg = (
                    db.query(ShipmentLeg)
                    .filter(
                        ShipmentLeg.journey_id == journey.id,
                        ShipmentLeg.leg_type == "HUB_TO_HUB",
                        ShipmentLeg.dest_branch_id == hub_id,
                        ShipmentLeg.status != "COMPLETED",
                    )
                    .first()
                )
            should_unload_here = (
                matching_leg is not None
                or (journey and journey.dest_hub_id == hub_id)
                or p.dest_branch_id == hub_id
                or batch.next_hub_id == hub_id
            )

            if requested_tns is not None and tn not in requested_tns:
                retained_on_truck.append(tn)
                continue
            if requested_tns is not None and not should_unload_here:
                raise HTTPException(
                    status_code=409,
                    detail=f"Premature unload prevented: parcel {tn} is scheduled for a downstream hub stop, not {hub.branch_code}",
                )
            if not should_unload_here:
                retained_on_truck.append(tn)
                continue

            mw = (measured_weights or {}).get(tn)
            HubOrchestrationService.receive_at_hub(
                db,
                current_user,
                parcel_ref=p.id,
                hub_id=hub_id,
                measured_weight_kg=mw,
                condition_notes=f"Unloaded from batch {batch.batch_code} at {hub.branch_code}",
                commit=False,
            )
            bi.status = "UNLOADED"
            if batch.manifest_id:
                mi = (
                    db.query(LinehaulManifestItem)
                    .filter(LinehaulManifestItem.manifest_id == batch.manifest_id, LinehaulManifestItem.parcel_id == p.id)
                    .first()
                )
                if mi:
                    mi.status = ManifestItemStatus.RECEIVED
                    mi.is_active = False
                    mi.scanned_in_at = now
                    mi.scanned_in_by_id = current_user.id
            unloaded.append(tn)

        db.flush()
        remaining = (
            db.query(DispatchBatchItem)
            .filter(DispatchBatchItem.batch_id == batch.id, DispatchBatchItem.status.in_(["ACTIVE", "LOADED"]))
            .count()
        )
        vehicle_released = False
        if remaining == 0:
            batch.status = "COMPLETED"
            if batch.manifest_id:
                manifest = db.query(LinehaulManifest).filter(LinehaulManifest.id == batch.manifest_id).first()
                if manifest:
                    manifest.status = ManifestStatus.RECONCILED
                    manifest.arrived_at = manifest.arrived_at or now
                    manifest.reconciled_at = now
            resv = (
                db.query(VehicleCapacityReservation)
                .filter(
                    VehicleCapacityReservation.batch_id == batch.id,
                    VehicleCapacityReservation.status.in_(["ACTIVE", "IN_TRANSIT"]),
                )
                .first()
            )
            if resv:
                resv.status = "RELEASED"
                resv.released_at = now
            if batch.allocated_vehicle_id:
                veh = db.query(Vehicle).filter(Vehicle.id == batch.allocated_vehicle_id).first()
                if veh:
                    veh.status = VehicleStatus.AVAILABLE
                    veh.current_load_kg = 0.0
                    veh.branch_id = hub_id
                    vehicle_released = True

        if commit:
            db.commit()
        return {
            "batch_id": batch.id,
            "hub_id": hub_id,
            "unloaded_tracking_numbers": unloaded,
            "retained_on_vehicle": retained_on_truck,
            "remaining_count": remaining,
            "vehicle_released": vehicle_released,
        }

    @staticmethod
    def serialize_batch(db: Session, batch: DispatchBatch) -> Dict[str, Any]:
        items = (
            db.query(DispatchBatchItem)
            .filter(DispatchBatchItem.batch_id == batch.id)
            .order_by(DispatchBatchItem.id.asc())
            .all()
        )
        return {
            "id": batch.id,
            "batch_code": batch.batch_code,
            "organization_id": batch.organization_id,
            "origin_hub_id": batch.origin_hub_id,
            "next_hub_id": batch.next_hub_id,
            "final_dest_hub_id": batch.final_dest_hub_id,
            "delivery_priority": batch.delivery_priority,
            "status": batch.status,
            "total_parcel_count": batch.total_parcel_count,
            "total_weight_kg": batch.total_weight_kg,
            "total_volume_cbm": batch.total_volume_cbm,
            "capacity_utilization_pct": batch.capacity_utilization_pct,
            "allocated_vehicle_id": batch.allocated_vehicle_id,
            "allocated_driver_id": batch.allocated_driver_id,
            "manifest_id": batch.manifest_id,
            "planned_departure_at": batch.planned_departure_at.isoformat() if batch.planned_departure_at else None,
            "items": [
                {
                    "parcel_id": bi.parcel_id,
                    "tracking_number": bi.parcel.tracking_number if bi.parcel else None,
                    "weight_kg": bi.weight_kg,
                    "volume_cbm": bi.volume_cbm,
                    "status": bi.status,
                }
                for bi in items
            ],
        }
