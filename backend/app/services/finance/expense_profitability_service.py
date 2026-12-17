"""Operational expense tracking, transport fuel/EV cost estimation & shipment contribution profitability."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
import secrets
from typing import Any, Dict, Optional
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.enums import UserRole
from app.models.finance import Expense
from app.models.linehaul import LinehaulManifest, LinehaulManifestItem
from app.models.parcel import Parcel
from app.models.user import User
from app.models.vehicle import Vehicle
from app.schemas.finance import ExpenseActionRequest, ExpenseCreateRequest
from app.services.audit_service import record_audit_log
from app.services.finance.ledger_service import LedgerService
from app.services.outbox_service import OutboxService


def _q2(val: object) -> Decimal:
    return Decimal(str(val or "0.00")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class ExpenseAndProfitabilityService:
    """Tracks actual operational expenses separately from theoretical transport cost estimates."""

    @staticmethod
    def record_expense(db: Session, actor: User, org_id: int, data: ExpenseCreateRequest) -> Expense:
        total = _q2(_q2(data.amount) + _q2(data.tax_amount))
        exp = Expense(
            expense_ref=f"EXP-{datetime.now(timezone.utc).strftime('%Y%m%d')}-{secrets.randbelow(900000) + 100000}",
            organization_id=org_id,
            branch_id=data.branch_id or actor.branch_id,
            parcel_id=data.parcel_id,
            manifest_id=data.manifest_id,
            vehicle_id=data.vehicle_id,
            driver_id=data.driver_id,
            category=data.category,
            currency=settings.DEFAULT_CURRENCY,
            amount=_q2(data.amount),
            tax_amount=_q2(data.tax_amount),
            total_amount=total,
            description=data.description,
            receipt_reference=data.receipt_reference,
            receipt_mime_type=data.receipt_mime_type,
            status="RECORDED",
            recorded_by_id=actor.id,
            incurred_at=data.incurred_at or datetime.now(timezone.utc),
        )
        db.add(exp)
        db.flush()

        OutboxService.enqueue(
            db,
            event_type="EXPENSE_RECORDED",
            aggregate_type="EXPENSE",
            aggregate_id=str(exp.id),
            organization_id=org_id,
            branch_id=exp.branch_id,
            actor_user_id=actor.id,
            idempotency_key=f"expense_recorded:{exp.id}",
            payload={"expense_ref": exp.expense_ref, "category": exp.category, "total_amount": str(total)},
            enqueue_notification_job=True,
        )
        record_audit_log(
            db,
            action="FINANCE_EXPENSE_RECORDED",
            resource_type="EXPENSE",
            resource_id=exp.id,
            actor=actor,
            organization_id=org_id,
            details={"expense_ref": exp.expense_ref, "category": exp.category, "total": str(total)},
        )
        db.commit()
        db.refresh(exp)
        return exp

    @staticmethod
    def act_on_expense(db: Session, expense_id: int, actor: User, data: ExpenseActionRequest) -> Expense:
        exp = db.query(Expense).filter(Expense.id == expense_id).first()
        if not exp:
            raise HTTPException(status_code=404, detail="Expense record not found.")
        if actor.role != UserRole.SUPER_ADMIN and actor.organization_id and exp.organization_id != actor.organization_id:
            raise HTTPException(status_code=403, detail="Cross-organization expense approval denied.")
        if exp.status in {"APPROVED", "POSTED", "REJECTED"}:
            return exp

        action = data.action.upper()
        if action == "REJECT":
            exp.status = "REJECTED"
            exp.approved_by_id = actor.id
        else:
            exp.status = "POSTED"
            exp.approved_by_id = actor.id
            LedgerService.post_expense_approval(db, expense=exp, actor=actor)

        record_audit_log(
            db,
            action=f"FINANCE_EXPENSE_{action}",
            resource_type="EXPENSE",
            resource_id=exp.id,
            actor=actor,
            organization_id=exp.organization_id,
            details={"expense_ref": exp.expense_ref, "status": exp.status},
        )
        db.commit()
        db.refresh(exp)
        return exp

    @staticmethod
    def estimate_transport_cost(
        db: Session,
        *,
        organization_id: int,
        distance_km: Decimal,
        vehicle_id: Optional[int] = None,
        manifest_id: Optional[int] = None,
        parcel_count: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Compute non-authoritative estimated fuel/EV/driver cost separated from posted expenses."""
        fuel_type = "DIESEL"
        eff_km_per_unit = Decimal("14.00")  # default van/LCV km/L
        if vehicle_id:
            veh = db.query(Vehicle).filter(Vehicle.id == vehicle_id).first()
            if veh:
                vtype = veh.vehicle_type.value if hasattr(veh.vehicle_type, "value") else str(veh.vehicle_type)
                fuel_type = getattr(veh, "fuel_type", None) or "DIESEL"
                if vtype in {"BIKE", "MOTORCYCLE", "SCOOTER"}:
                    eff_km_per_unit = Decimal("45.00")
                elif vtype in {"TRUCK", "HEAVY_TRUCK", "CONTAINER_TRUCK"}:
                    eff_km_per_unit = Decimal("4.50")

        dist = _q2(distance_km)
        if str(fuel_type).upper() in {"EV", "ELECTRIC"}:
            energy_rate = _q2(settings.DEFAULT_EV_ENERGY_RATE_INR)
            fuel_cost = _q2((dist / Decimal("5.00")) * energy_rate)
        else:
            fuel_price = _q2(settings.DEFAULT_FUEL_PRICE_INR)
            fuel_cost = _q2((dist / eff_km_per_unit) * fuel_price)

        toll_est = _q2(dist * Decimal("0.85")) if dist > Decimal("35.00") else Decimal("0.00")
        allowance_est = _q2(Decimal("120.00") + dist * Decimal("1.10"))
        est_total = _q2(fuel_cost + toll_est + allowance_est)

        posted_expense_total = Decimal("0.00")
        parcel_rev_total = Decimal("0.00")
        resolved_count = parcel_count or 1

        if manifest_id:
            manifest = db.query(LinehaulManifest).filter(LinehaulManifest.id == manifest_id).first()
            if not manifest:
                raise HTTPException(status_code=404, detail="Manifest not found.")
            if manifest.organization_id and manifest.organization_id != organization_id:
                raise HTTPException(status_code=403, detail="Cross-organization manifest analytics denied.")
            items = db.query(LinehaulManifestItem).filter(LinehaulManifestItem.manifest_id == manifest_id).all()
            parcel_ids = [i.parcel_id for i in items if i.parcel_id]
            resolved_count = max(1, len(parcel_ids))
            if parcel_ids:
                parcels = db.query(Parcel).filter(Parcel.id.in_(parcel_ids)).all()
                parcel_rev_total = sum((_q2(p.total_charge - p.tax_amount) for p in parcels), Decimal("0.00"))
            exps = (
                db.query(Expense)
                .filter(Expense.manifest_id == manifest_id, Expense.status.in_(["APPROVED", "POSTED"]))
                .all()
            )
            posted_expense_total = sum((_q2(e.total_amount) for e in exps), Decimal("0.00"))

        cost_per_parcel = _q2(est_total / Decimal(str(max(1, resolved_count))))
        effective_cost = posted_expense_total if posted_expense_total > Decimal("0.00") else est_total
        est_margin = _q2(parcel_rev_total - effective_cost) if parcel_rev_total > Decimal("0.00") else Decimal("0.00")

        return {
            "is_estimated_cost": True,
            "distance_km": str(dist),
            "fuel_type": str(fuel_type),
            "estimated_fuel_or_energy_cost_inr": str(fuel_cost),
            "estimated_toll_inr": str(toll_est),
            "estimated_driver_allowance_inr": str(allowance_est),
            "estimated_total_transport_cost_inr": str(est_total),
            "estimated_cost_per_parcel_inr": str(cost_per_parcel),
            "posted_actual_expenses_inr": str(posted_expense_total),
            "manifest_net_shipping_revenue_inr": str(parcel_rev_total),
            "estimated_contribution_margin_inr": str(est_margin),
        }
