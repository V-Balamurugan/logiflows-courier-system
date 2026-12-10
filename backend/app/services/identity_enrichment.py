"""Shared entity identification helpers for companies, branches, employees, and fleet vehicles."""
from __future__ import annotations

from typing import Any, Dict, Optional
from sqlalchemy.orm import Session

from app.models.assignment import DeliveryAssignment
from app.models.branch import Branch
from app.models.enums import AssignmentStatus
from app.models.organization import Organization
from app.models.parcel import Parcel
from app.models.user import User


def format_employee_identity(user: Optional[User]) -> Dict[str, Any]:
    """Return actual stored employee identity with explicit incomplete-profile fallback (never fabricates names)."""
    if not user:
        return {
            "id": None,
            "name": None,
            "employee_code": None,
            "display": None,
            "profile_incomplete": False,
        }
    code = (user.employee_code or "").strip() or f"EMP-{user.id:04d}"
    raw_name = (user.full_name or "").strip()
    if raw_name:
        return {
            "id": user.id,
            "name": raw_name,
            "employee_code": code,
            "display": f"{raw_name} ({code})",
            "profile_incomplete": False,
        }
    return {
        "id": user.id,
        "name": f"{code} (Profile Incomplete)",
        "employee_code": code,
        "display": f"{code} (Profile Incomplete)",
        "profile_incomplete": True,
    }


def format_public_agent_label(user: Optional[User]) -> Dict[str, Optional[str]]:
    """Return customer-safe employee identifier (name + employee code; excludes email/phone/credentials)."""
    ident = format_employee_identity(user)
    return {
        "name": ident["name"],
        "employee_code": ident["employee_code"],
    }


def resolve_branch_label(branch: Optional[Branch]) -> Optional[str]:
    if not branch:
        return None
    name = (branch.branch_name or "").strip()
    city = (branch.city or "").strip()
    if name and city and city.lower() not in name.lower():
        return f"{name}, {city}"
    return name or (branch.branch_code or None)


def build_parcel_enriched_payload(db: Session, parcel: Parcel) -> Dict[str, Any]:
    """Build enriched parcel representation with real company, branch, hub, reviewer, and assignment metadata."""
    orig = parcel.origin_branch or (
        db.query(Branch).filter(Branch.id == parcel.origin_branch_id).first() if parcel.origin_branch_id else None
    )
    dest = parcel.dest_branch or (
        db.query(Branch).filter(Branch.id == parcel.dest_branch_id).first() if parcel.dest_branch_id else None
    )
    org_id = parcel.current_owner_organization_id or parcel.booking_organization_id or (orig.organization_id if orig else None)
    org = db.query(Organization).filter(Organization.id == org_id).first() if org_id else None

    orig_hub = db.query(Branch).filter(Branch.id == parcel.origin_hub_id).first() if getattr(parcel, "origin_hub_id", None) else None
    dest_hub = db.query(Branch).filter(Branch.id == parcel.dest_hub_id).first() if getattr(parcel, "dest_hub_id", None) else None

    user_ids = {
        uid
        for uid in (
            getattr(parcel, "reviewed_by_id", None),
            getattr(parcel, "approved_by_id", None),
            getattr(parcel, "sorted_by_id", None),
            getattr(parcel, "origin_received_by_id", None),
            getattr(parcel, "dest_received_by_id", None),
        )
        if uid
    }
    active_assign = (
        db.query(DeliveryAssignment)
        .filter(
            DeliveryAssignment.parcel_id == parcel.id,
            DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS]),
        )
        .order_by(DeliveryAssignment.id.desc())
        .first()
    )
    if active_assign:
        user_ids.add(active_assign.employee_id)
        if active_assign.assigned_by_id:
            user_ids.add(active_assign.assigned_by_id)

    users_map: Dict[int, User] = {}
    if user_ids:
        for u in db.query(User).filter(User.id.in_(list(user_ids))).all():
            users_map[u.id] = u

    rev_ident = format_employee_identity(users_map.get(getattr(parcel, "reviewed_by_id", None)))
    app_ident = format_employee_identity(users_map.get(getattr(parcel, "approved_by_id", None)))
    sort_ident = format_employee_identity(users_map.get(getattr(parcel, "sorted_by_id", None)))
    agent_ident = format_employee_identity(users_map.get(active_assign.employee_id)) if active_assign else format_employee_identity(None)

    base = {
        "id": parcel.id,
        "tracking_number": parcel.tracking_number,
        "customer_id": parcel.customer_id,
        "origin_branch_id": parcel.origin_branch_id,
        "dest_branch_id": parcel.dest_branch_id,
        "origin_hub_id": getattr(parcel, "origin_hub_id", None),
        "dest_hub_id": getattr(parcel, "dest_hub_id", None),
        "company_name": org.name if org else None,
        "company_code": org.code if org else None,
        "origin_branch_name": orig.branch_name if orig else None,
        "origin_branch_code": orig.branch_code if orig else None,
        "dest_branch_name": dest.branch_name if dest else None,
        "dest_branch_code": dest.branch_code if dest else None,
        "origin_hub_name": orig_hub.branch_name if orig_hub else None,
        "dest_hub_name": dest_hub.branch_name if dest_hub else None,
        "sender_name": parcel.sender_name,
        "sender_phone": parcel.sender_phone,
        "sender_email": parcel.sender_email,
        "sender_address": parcel.sender_address,
        "sender_city": parcel.sender_city,
        "sender_state": parcel.sender_state,
        "sender_pincode": parcel.sender_pincode,
        "sender_district": parcel.sender_district,
        "receiver_name": parcel.receiver_name,
        "receiver_phone": parcel.receiver_phone,
        "receiver_email": parcel.receiver_email,
        "receiver_address": parcel.receiver_address,
        "receiver_city": parcel.receiver_city,
        "receiver_state": parcel.receiver_state,
        "receiver_pincode": parcel.receiver_pincode,
        "receiver_district": parcel.receiver_district,
        "origin_latitude": parcel.origin_latitude,
        "origin_longitude": parcel.origin_longitude,
        "dest_latitude": parcel.dest_latitude,
        "dest_longitude": parcel.dest_longitude,
        "weight_kg": parcel.weight_kg,
        "length_cm": parcel.length_cm,
        "width_cm": parcel.width_cm,
        "height_cm": parcel.height_cm,
        "volumetric_weight_kg": parcel.volumetric_weight_kg,
        "service_type": parcel.service_type,
        "base_charge": parcel.base_charge,
        "weight_charge": parcel.weight_charge,
        "service_charge": parcel.service_charge,
        "tax_amount": parcel.tax_amount,
        "total_charge": parcel.total_charge,
        "payment_status": parcel.payment_status,
        "payment_method": parcel.payment_method,
        "payment_method_preference": getattr(parcel, "payment_method_preference", "ONLINE"),
        "quotation_id": getattr(parcel, "quotation_id", None),
        "is_cod": bool(getattr(parcel, "is_cod", False)),
        "cod_amount": float(getattr(parcel, "cod_amount", 0.0) or 0.0),
        "cod_service_fee": float(getattr(parcel, "cod_service_fee", 0.0) or 0.0),
        "discount_amount": float(getattr(parcel, "discount_amount", 0.0) or 0.0),
        "cgst_amount": float(getattr(parcel, "cgst_amount", 0.0) or 0.0),
        "sgst_amount": float(getattr(parcel, "sgst_amount", 0.0) or 0.0),
        "igst_amount": float(getattr(parcel, "igst_amount", 0.0) or 0.0),
        "dispatch_held_for_payment": bool(getattr(parcel, "dispatch_held_for_payment", False)),
        "transaction_reference": parcel.transaction_reference,
        "paid_at": parcel.paid_at,
        "delivery_status": parcel.delivery_status,
        "direct_delivery_authorized": bool(parcel.direct_delivery_authorized),
        "direct_delivery_reason": parcel.direct_delivery_reason,
        "review_status": getattr(parcel, "review_status", "PENDING_REVIEW") or "PENDING_REVIEW",
        "reviewed_by_id": rev_ident["id"],
        "reviewed_by_name": rev_ident["name"],
        "reviewed_by_employee_code": rev_ident["employee_code"],
        "reviewed_at": getattr(parcel, "reviewed_at", None),
        "approved_by_id": app_ident["id"],
        "approved_by_name": app_ident["name"],
        "approved_by_employee_code": app_ident["employee_code"],
        "approved_at": getattr(parcel, "approved_at", None),
        "review_notes": getattr(parcel, "review_notes", None),
        "shipment_plan_confirmed": bool(getattr(parcel, "shipment_plan_confirmed", False)),
        "sorted_by_id": sort_ident["id"],
        "sorted_by_name": sort_ident["name"],
        "sorted_by_employee_code": sort_ident["employee_code"],
        "sorted_at": getattr(parcel, "sorted_at", None),
        "assigned_agent_id": agent_ident["id"],
        "assigned_agent_name": agent_ident["name"],
        "assigned_agent_employee_code": agent_ident["employee_code"],
        "assigned_vehicle_number": active_assign.vehicle.vehicle_number if active_assign and active_assign.vehicle else None,
        "assigned_vehicle_type": (
            active_assign.vehicle.vehicle_type.value
            if active_assign and active_assign.vehicle and active_assign.vehicle.vehicle_type
            else None
        ),
        "active_assignment_id": active_assign.id if active_assign else None,
        "active_assignment_type": active_assign.assignment_type.value if active_assign else None,
        "active_assignment_stage": getattr(active_assign, "workflow_stage", None) if active_assign else None,
        "current_location": parcel.current_location,
        "qr_code_data": parcel.qr_code_data,
        "notes": parcel.notes,
        "booking_date": parcel.booking_date,
        "expected_delivery_date": parcel.expected_delivery_date,
        "actual_delivery_date": parcel.actual_delivery_date,
        "cancellation_reason": parcel.cancellation_reason,
        "created_at": parcel.created_at,
        "updated_at": parcel.updated_at,
        "tracking_history": list(parcel.tracking_history or []),
    }
    return base
