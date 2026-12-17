"""Centralized resource querying, server-side pagination, cascading filters, users/access, and audit service."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import secrets
from typing import Any, Dict, List, Optional, Tuple
import uuid

from fastapi import HTTPException, status
import jwt
from sqlalchemy import asc, desc, func, or_
from sqlalchemy.orm import Session, aliased

from app.core.config import settings
from app.core.security import get_password_hash
from app.models.audit_log import AuditLog
from app.models.branch import Branch
from app.models.enums import (
    OperatingStatus,
    ParcelStatus,
    RouteStatus,
    UserRole,
    VehicleStatus,
    VehicleType,
)
from app.models.logistics_company import LogisticsCompany
from app.models.organization import Organization
from app.models.parcel import Parcel
from app.models.route import DeliveryRoute
from app.models.user import AccountInvitation, User
from app.models.vehicle import Vehicle
from app.services.audit_service import record_audit_log

ALL_38_TN_DISTRICTS: Tuple[str, ...] = (
    "Ariyalur",
    "Chengalpattu",
    "Chennai",
    "Coimbatore",
    "Cuddalore",
    "Dharmapuri",
    "Dindigul",
    "Erode",
    "Kallakurichi",
    "Kanchipuram",
    "Kanyakumari",
    "Karur",
    "Krishnagiri",
    "Madurai",
    "Mayiladuthurai",
    "Nagapattinam",
    "Namakkal",
    "Nilgiris",
    "Perambalur",
    "Pudukkottai",
    "Ramanathapuram",
    "Ranipet",
    "Salem",
    "Sivaganga",
    "Tenkasi",
    "Thanjavur",
    "Theni",
    "Thoothukudi",
    "Tiruchirappalli",
    "Tirunelveli",
    "Tirupathur",
    "Tiruppur",
    "Tiruvallur",
    "Tiruvannamalai",
    "Tiruvarur",
    "Vellore",
    "Viluppuram",
    "Virudhunagar",
)


def _paginate_query(query, page: int, page_size: int) -> Tuple[List[Any], int, int]:
    """Execute bounded server-side COUNT + OFFSET/LIMIT query."""
    clean_page = max(1, page)
    clean_size = min(max(1, page_size), 100)
    total = query.count()
    items = query.offset((clean_page - 1) * clean_size).limit(clean_size).all()
    return items, total, clean_size


def _effective_org_scope(actor: User, requested_company_id: Optional[int]) -> Optional[int]:
    """Derive enforced company boundary strictly from backend identity without trusting client spoofing."""
    if actor.role == UserRole.SUPER_ADMIN:
        return requested_company_id
    if requested_company_id is not None and actor.organization_id != requested_company_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cross-company filter override is prohibited for your role",
        )
    return actor.organization_id


class CentralizedService:
    """Powers unified single-dashboard management pages for LogiFlows Global Limited."""

    @staticmethod
    def get_filter_options(
        db: Session,
        actor: User,
        company_id: Optional[int] = None,
        district: Optional[str] = None,
        city: Optional[str] = None,
    ) -> Dict[str, Any]:
        eff_org_id = _effective_org_scope(actor, company_id)

        # Companies dropdown (active verified first, followed by top demo partners)
        org_q = db.query(Organization).filter(Organization.is_active == True)
        if eff_org_id is not None:
            org_q = org_q.filter(Organization.id == eff_org_id)
        orgs = (
            org_q.order_by(Organization.is_demo.asc(), Organization.name.asc())
            .limit(150)
            .all()
        )
        total_orgs = org_q.count()

        # Dependent branch query for districts/cities/branches/hubs
        br_q = db.query(Branch).filter(Branch.is_active == True)
        if eff_org_id is not None:
            br_q = br_q.filter(Branch.organization_id == eff_org_id)
        if actor.role in {UserRole.BRANCH_MANAGER, UserRole.DELIVERY_AGENT} and actor.branch_id:
            br_q = br_q.filter(Branch.id == actor.branch_id)

        from app.services.regional_service import RegionalActivationService

        region_pol = RegionalActivationService.get_effective_policy(db)
        active_district_set = {d.strip().upper() for d in region_pol.get("active_districts", [])}
        allow_all_districts = "ALL" in active_district_set or not region_pol.get("enforcement_enabled", False)

        # Count branches per district across all authorized facilities
        dist_counts = (
            br_q.with_entities(Branch.district, Branch.is_hub, func.count(Branch.id))
            .group_by(Branch.district, Branch.is_hub)
            .all()
        )
        district_map: Dict[str, Dict[str, Any]] = {
            d: {
                "name": d,
                "branch_count": 0,
                "hub_count": 0,
                "is_active": allow_all_districts or (d.strip().upper() in active_district_set),
            }
            for d in ALL_38_TN_DISTRICTS
        }
        for d_name, is_hub, cnt in dist_counts:
            if not d_name:
                continue
            key = d_name.strip()
            entry = district_map.setdefault(
                key,
                {
                    "name": key,
                    "branch_count": 0,
                    "hub_count": 0,
                    "is_active": allow_all_districts or (key.upper() in active_district_set),
                },
            )
            if is_hub:
                entry["hub_count"] += int(cnt)
            else:
                entry["branch_count"] += int(cnt)

        # Filter branches down by selected district/city for dependent selectors
        dep_q = br_q
        if district:
            dep_q = dep_q.filter(Branch.district.ilike(f"%{district.strip()}%"))

        cities_rows = (
            dep_q.with_entities(Branch.city)
            .distinct()
            .order_by(Branch.city.asc())
            .limit(200)
            .all()
        )
        cities = [r[0] for r in cities_rows if r[0]]

        if city:
            dep_q = dep_q.filter(Branch.city.ilike(f"%{city.strip()}%"))

        dep_hubs = (
            dep_q.filter(Branch.is_hub == True)
            .order_by(Branch.branch_name.asc())
            .limit(100)
            .all()
        )
        dep_branches = (
            dep_q.filter(Branch.is_hub == False)
            .order_by(Branch.branch_name.asc())
            .limit(100)
            .all()
        )

        return {
            "total_companies": total_orgs,
            "deployment_profile": region_pol.get("deployment_profile", "virudhunagar_prototype"),
            "active_districts": region_pol.get("active_districts", ["VIRUDHUNAGAR"]),
            "workflow_mode": region_pol.get("workflow_mode", "manual"),
            "companies": [
                {
                    "id": o.id,
                    "name": o.name,
                    "code": o.code,
                    "cin": o.company_cin,
                    "onboarding_status": o.onboarding_status,
                    "is_demo": o.is_demo,
                }
                for o in orgs
            ],
            "districts": sorted(
                district_map.values(),
                key=lambda d: (0 if d.get("is_active") else 1, d["name"]),
            ),
            "cities": cities,
            "hubs": [
                {
                    "id": h.id,
                    "branch_name": h.branch_name,
                    "branch_code": h.branch_code,
                    "city": h.city,
                    "district": h.district,
                    "organization_id": h.organization_id,
                }
                for h in dep_hubs
            ],
            "branches": [
                {
                    "id": b.id,
                    "branch_name": b.branch_name,
                    "branch_code": b.branch_code,
                    "city": b.city,
                    "district": b.district,
                    "organization_id": b.organization_id,
                }
                for b in dep_branches
            ],
        }

    @staticmethod
    def list_companies(
        db: Session,
        actor: User,
        q: Optional[str] = None,
        district: Optional[str] = None,
        city: Optional[str] = None,
        service_category: Optional[str] = None,
        verification_status: Optional[str] = None,
        onboarding_status: Optional[str] = None,
        is_active: Optional[bool] = None,
        page: int = 1,
        page_size: int = 25,
        sort_by: str = "company_name",
        sort_order: str = "asc",
    ) -> Dict[str, Any]:
        """Centralized paginated Companies view linking directory records, operational Orgs, and resource counts."""
        comp_q = db.query(LogisticsCompany, Organization).outerjoin(
            Organization, Organization.company_cin == LogisticsCompany.cin
        )

        if actor.role != UserRole.SUPER_ADMIN and actor.organization_id:
            comp_q = comp_q.filter(Organization.id == actor.organization_id)

        if q and q.strip():
            pat = f"%{q.strip()}%"
            comp_q = comp_q.filter(
                or_(
                    LogisticsCompany.company_name.ilike(pat),
                    LogisticsCompany.cin.ilike(pat),
                    LogisticsCompany.demo_city.ilike(pat),
                    LogisticsCompany.pincode.ilike(pat),
                )
            )
        if district:
            comp_q = comp_q.filter(LogisticsCompany.district.ilike(f"%{district.strip()}%"))
        if city:
            comp_q = comp_q.filter(LogisticsCompany.demo_city.ilike(f"%{city.strip()}%"))
        if service_category:
            comp_q = comp_q.filter(LogisticsCompany.service_category.ilike(f"%{service_category.strip()}%"))
        if verification_status:
            comp_q = comp_q.filter(LogisticsCompany.verification_status == verification_status.strip().upper())
        if onboarding_status:
            clean_onb = onboarding_status.strip().upper()
            if clean_onb == "DIRECTORY_LISTED":
                comp_q = comp_q.filter(Organization.id.is_(None))
            else:
                comp_q = comp_q.filter(Organization.onboarding_status == clean_onb)
        if is_active is not None:
            comp_q = comp_q.filter(Organization.is_active == is_active)

        sort_col = {
            "company_name": LogisticsCompany.company_name,
            "cin": LogisticsCompany.cin,
            "district": LogisticsCompany.district,
            "city": LogisticsCompany.demo_city,
            "verification_status": LogisticsCompany.verification_status,
        }.get(sort_by, LogisticsCompany.company_name)
        order_fn = desc if sort_order.lower() == "desc" else asc
        comp_q = comp_q.order_by(order_fn(sort_col))

        rows, total, clean_size = _paginate_query(comp_q, page, page_size)
        org_ids = [org.id for _, org in rows if org is not None]

        # Batch-aggregate counts for the current page only
        branch_counts: Dict[int, int] = {}
        hub_counts: Dict[int, int] = {}
        emp_counts: Dict[int, int] = {}
        veh_counts: Dict[int, int] = {}
        if org_ids:
            for oid, is_hub, cnt in (
                db.query(Branch.organization_id, Branch.is_hub, func.count(Branch.id))
                .filter(Branch.organization_id.in_(org_ids), Branch.is_active == True)
                .group_by(Branch.organization_id, Branch.is_hub)
                .all()
            ):
                if is_hub:
                    hub_counts[oid] = int(cnt)
                else:
                    branch_counts[oid] = int(cnt)
            for oid, cnt in (
                db.query(User.organization_id, func.count(User.id))
                .filter(User.organization_id.in_(org_ids), User.role != UserRole.CUSTOMER)
                .group_by(User.organization_id)
                .all()
            ):
                emp_counts[oid] = int(cnt)
            for oid, cnt in (
                db.query(Vehicle.organization_id, func.count(Vehicle.id))
                .filter(Vehicle.organization_id.in_(org_ids), Vehicle.is_active == True)
                .group_by(Vehicle.organization_id)
                .all()
            ):
                veh_counts[oid] = int(cnt)

        items = []
        for comp, org in rows:
            oid = org.id if org else None
            items.append(
                {
                    "id": comp.id,
                    "organization_id": oid,
                    "cin": comp.cin,
                    "company_name": comp.company_name,
                    "service_category": comp.service_category,
                    "registered_address": comp.registered_address,
                    "district": comp.district,
                    "city": comp.demo_city,
                    "pincode": comp.pincode,
                    "company_email": org.contact_email if org else None,
                    "contact_phone": org.contact_phone if org else None,
                    "operational_status": ("ACTIVE" if (org and org.is_active) else ("SUSPENDED" if org else "DIRECTORY_ONLY")),
                    "verification_status": comp.verification_status,
                    "onboarding_status": org.onboarding_status if org else "DIRECTORY_LISTED",
                    "gps_label": comp.gps_label,
                    "effective_latitude": comp.effective_latitude,
                    "effective_longitude": comp.effective_longitude,
                    "is_demo": bool(org.is_demo if org else comp.is_demo),
                    "branch_count": branch_counts.get(oid, 0) if oid else 0,
                    "hub_count": hub_counts.get(oid, 0) if oid else 0,
                    "employee_count": emp_counts.get(oid, 0) if oid else 0,
                    "vehicle_count": veh_counts.get(oid, 0) if oid else 0,
                }
            )

        return {
            "total": total,
            "page": max(1, page),
            "page_size": clean_size,
            "total_pages": max(1, (total + clean_size - 1) // clean_size),
            "items": items,
        }

    @staticmethod
    def create_central_company(
        db: Session,
        actor: User,
        cin: str,
        company_name: str,
        service_category: str,
        registered_address: str,
        pincode: str,
        city: str,
        district: str,
        contact_email: str,
        contact_phone: Optional[str] = None,
        latitude: float = 13.0827,
        longitude: float = 80.2707,
        activate_org: bool = True,
    ) -> Dict[str, Any]:
        if actor.role != UserRole.SUPER_ADMIN:
            raise HTTPException(status_code=403, detail="Super Admin role required to add companies")
        clean_cin = cin.strip().upper()
        if db.query(LogisticsCompany).filter(LogisticsCompany.cin == clean_cin).first():
            raise HTTPException(status_code=409, detail=f"Company CIN '{clean_cin}' already exists")

        comp = LogisticsCompany(
            cin=clean_cin,
            company_name=company_name.strip(),
            service_category=service_category.strip() or "Courier",
            cin_activity_code="53200",
            registration_date=datetime.now(timezone.utc).strftime("%Y-%m-%d"),
            registered_address=registered_address.strip(),
            normalized_address=f"{registered_address}, {city}, Tamil Nadu - {pincode}".upper()[:1000],
            pincode=pincode.strip(),
            is_valid_pincode=True,
            state="Tamil Nadu",
            district=district.strip(),
            status="Active",
            roc="RoC-Chennai",
            data_source="CENTRAL_ADMIN_ENTRY",
            classification_method="MANUAL_VERIFIED",
            location_verification="verified_manual",
            demo_city=city.strip(),
            latitude=latitude,
            longitude=longitude,
            resolved_latitude=latitude,
            resolved_longitude=longitude,
            coordinate_source="MANUAL_PIN",
            verification_status="VERIFIED",
            geocoding_confidence=1.0,
            last_verified_at=datetime.now(timezone.utc),
            verified_by_id=actor.id,
            gps_accuracy="verified",
            gps_is_synthetic=False,
            gps_method="manual_admin_pin",
            is_demo=False,
            source_type="VERIFIED_OPERATIONAL",
            source_reference="LogiFlows Global Limited Console",
        )
        db.add(comp)

        org = Organization(
            name=company_name.strip(),
            code=f"TN-{clean_cin[:45]}",
            company_cin=clean_cin,
            contact_email=contact_email.strip().lower(),
            contact_phone=contact_phone,
            address=registered_address.strip()[:500],
            is_active=activate_org,
            source_type="VERIFIED_OPERATIONAL",
            verification_status="VERIFIED",
            onboarding_status="ACTIVE" if activate_org else "VERIFICATION_PENDING",
            representative_verified=activate_org,
            serviceable_districts=district.strip(),
            supported_service_types="STANDARD,EXPRESS",
            verified_at=datetime.now(timezone.utc) if activate_org else None,
            verified_by_id=actor.id if activate_org else None,
            is_demo=False,
        )
        db.add(org)
        db.flush()
        record_audit_log(
            db,
            action="COMPANY_CREATED",
            resource_type="COMPANY",
            resource_id=clean_cin,
            actor=actor,
            organization_id=org.id,
            details={"company_name": comp.company_name, "district": comp.district},
        )
        db.commit()
        return {"id": comp.id, "organization_id": org.id, "cin": comp.cin, "company_name": comp.company_name}

    @staticmethod
    def update_central_company(
        db: Session,
        actor: User,
        company_id: int,
        updates: Dict[str, Any],
    ) -> Dict[str, Any]:
        comp = db.query(LogisticsCompany).filter(LogisticsCompany.id == company_id).first()
        if not comp:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Logistics company not found")
        org = db.query(Organization).filter(Organization.company_cin == comp.cin).first()
        if actor.role != UserRole.SUPER_ADMIN:
            if not org or actor.organization_id != org.id or actor.role != UserRole.ORG_ADMIN:
                raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions for this company")

        for field in ("company_name", "service_category", "registered_address", "city", "district", "pincode", "verification_status"):
            val = updates.get(field)
            if val is not None:
                if field == "city":
                    comp.demo_city = str(val).strip()
                else:
                    setattr(comp, field, str(val).strip())

        if org is not None:
            if updates.get("company_name"):
                org.name = str(updates["company_name"]).strip()
            if updates.get("registered_address"):
                org.address = str(updates["registered_address"]).strip()[:500]
            if updates.get("contact_email"):
                org.contact_email = str(updates["contact_email"]).strip().lower()
            if updates.get("contact_phone") is not None:
                org.contact_phone = updates["contact_phone"]
            if updates.get("serviceable_districts") is not None:
                org.serviceable_districts = str(updates["serviceable_districts"]).strip() or None
            if updates.get("is_active") is not None:
                if actor.role != UserRole.SUPER_ADMIN:
                    raise HTTPException(status_code=403, detail="Super Admin privilege required to suspend or activate a company")
                org.is_active = bool(updates["is_active"])
                org.onboarding_status = "ACTIVE" if org.is_active else "SUSPENDED"

        record_audit_log(
            db,
            action="COMPANY_UPDATED",
            resource_type="COMPANY",
            resource_id=comp.cin,
            actor=actor,
            organization_id=org.id if org else None,
            details={"company_name": comp.company_name, "city": comp.demo_city, "district": comp.district},
        )
        db.commit()
        return {
            "id": comp.id,
            "organization_id": org.id if org else None,
            "cin": comp.cin,
            "company_name": comp.company_name,
            "service_category": comp.service_category,
            "city": comp.demo_city,
            "district": comp.district,
            "is_active": bool(org.is_active) if org else False,
        }

    @staticmethod
    def delete_central_company(db: Session, actor: User, company_id: int) -> Dict[str, Any]:
        if actor.role != UserRole.SUPER_ADMIN:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Super Admin privileges required")
        comp = db.query(LogisticsCompany).filter(LogisticsCompany.id == company_id).first()
        if not comp:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Logistics company not found")
        org = db.query(Organization).filter(Organization.company_cin == comp.cin).first()
        if org is not None:
            branches_cnt = db.query(Branch.id).filter(Branch.organization_id == org.id).count()
            users_cnt = db.query(User.id).filter(User.organization_id == org.id).count()
            veh_cnt = db.query(Vehicle.id).filter(Vehicle.organization_id == org.id).count()
            if any([branches_cnt, users_cnt, veh_cnt]):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=(
                        f"Cannot hard-delete company with active infrastructure "
                        f"({branches_cnt} branches, {users_cnt} users, {veh_cnt} vehicles). Suspend company instead."
                    ),
                )
            db.delete(org)
        cid, cin, cname = comp.id, comp.cin, comp.company_name
        db.delete(comp)
        record_audit_log(
            db,
            action="COMPANY_DELETED",
            resource_type="COMPANY",
            resource_id=cin,
            actor=actor,
            details={"company_name": cname},
        )
        db.commit()
        return {"id": cid, "cin": cin, "deleted": True, "message": f"Company '{cname}' deleted cleanly."}

    @staticmethod
    def list_organizations_paginated(
        db: Session,
        actor: User,
        search: Optional[str] = None,
        is_active: Optional[bool] = None,
        page: int = 1,
        page_size: int = 25,
    ) -> Dict[str, Any]:
        eff_org = _effective_org_scope(actor, None)
        q = db.query(Organization)
        if eff_org is not None:
            q = q.filter(Organization.id == eff_org)
        if is_active is not None:
            q = q.filter(Organization.is_active == is_active)
        if search and search.strip():
            pat = f"%{search.strip()}%"
            q = q.filter(
                or_(
                    Organization.name.ilike(pat),
                    Organization.code.ilike(pat),
                    Organization.company_cin.ilike(pat),
                    Organization.contact_email.ilike(pat),
                )
            )
        q = q.order_by(Organization.is_demo.asc(), Organization.name.asc())
        orgs, total, clean_size = _paginate_query(q, page, page_size)
        org_ids = [o.id for o in orgs]
        branch_counts = (
            dict(db.query(Branch.organization_id, func.count(Branch.id)).filter(Branch.organization_id.in_(org_ids), Branch.is_hub.is_(False)).group_by(Branch.organization_id).all())
            if org_ids else {}
        )
        hub_counts = (
            dict(db.query(Branch.organization_id, func.count(Branch.id)).filter(Branch.organization_id.in_(org_ids), Branch.is_hub.is_(True)).group_by(Branch.organization_id).all())
            if org_ids else {}
        )
        emp_counts = (
            dict(db.query(User.organization_id, func.count(User.id)).filter(User.organization_id.in_(org_ids), User.role != UserRole.CUSTOMER).group_by(User.organization_id).all())
            if org_ids else {}
        )
        veh_counts = (
            dict(db.query(Vehicle.organization_id, func.count(Vehicle.id)).filter(Vehicle.organization_id.in_(org_ids)).group_by(Vehicle.organization_id).all())
            if org_ids else {}
        )
        return {
            "total": total,
            "page": max(1, page),
            "page_size": clean_size,
            "total_pages": max(1, (total + clean_size - 1) // clean_size),
            "items": [
                {
                    "id": o.id,
                    "name": o.name,
                    "code": o.code,
                    "company_cin": o.company_cin,
                    "contact_email": o.contact_email,
                    "contact_phone": o.contact_phone,
                    "address": o.address,
                    "onboarding_status": o.onboarding_status,
                    "serviceable_districts": o.serviceable_districts,
                    "is_active": o.is_active,
                    "is_demo": bool(o.is_demo),
                    "branch_count": int(branch_counts.get(o.id, 0)),
                    "hub_count": int(hub_counts.get(o.id, 0)),
                    "employee_count": int(emp_counts.get(o.id, 0)),
                    "vehicle_count": int(veh_counts.get(o.id, 0)),
                    "created_at": o.created_at.isoformat() if o.created_at else None,
                }
                for o in orgs
            ],
        }

    @staticmethod
    def list_customers_paginated(
        db: Session,
        actor: User,
        company_id: Optional[int] = None,
        is_active: Optional[bool] = None,
        search: Optional[str] = None,
        page: int = 1,
        page_size: int = 25,
    ) -> Dict[str, Any]:
        eff_org = _effective_org_scope(actor, company_id)
        q = db.query(User).filter(User.role == UserRole.CUSTOMER)
        if eff_org is not None:
            org_branch_ids = [b.id for b in db.query(Branch.id).filter(Branch.organization_id == eff_org).all()]
            if org_branch_ids:
                cust_subq = (
                    db.query(Parcel.customer_id)
                    .filter((Parcel.origin_branch_id.in_(org_branch_ids)) | (Parcel.dest_branch_id.in_(org_branch_ids)))
                    .distinct()
                )
                q = q.filter(or_(User.organization_id == eff_org, User.id.in_(cust_subq)))
            else:
                q = q.filter(User.organization_id == eff_org)
        if is_active is not None:
            q = q.filter(User.is_active == is_active)
        if search and search.strip():
            pat = f"%{search.strip()}%"
            q = q.filter(or_(User.full_name.ilike(pat), User.email.ilike(pat), User.phone.ilike(pat)))
        q = q.order_by(User.created_at.desc())
        custs, total, clean_size = _paginate_query(q, page, page_size)
        cust_ids = [c.id for c in custs]
        parcel_counts = (
            dict(db.query(Parcel.customer_id, func.count(Parcel.id)).filter(Parcel.customer_id.in_(cust_ids)).group_by(Parcel.customer_id).all())
            if cust_ids else {}
        )
        return {
            "total": total,
            "page": max(1, page),
            "page_size": clean_size,
            "total_pages": max(1, (total + clean_size - 1) // clean_size),
            "items": [
                {
                    "id": c.id,
                    "full_name": c.full_name,
                    "email": c.email,
                    "phone": c.phone,
                    "is_active": c.is_active,
                    "email_verified": bool(c.email_verified),
                    "company_name": c.customer_profile.company_name if c.customer_profile else None,
                    "gst_number": c.customer_profile.gst_number if c.customer_profile else None,
                    "default_pickup_address": c.customer_profile.default_pickup_address if c.customer_profile else None,
                    "default_delivery_address": c.customer_profile.default_delivery_address if c.customer_profile else None,
                    "parcel_count": int(parcel_counts.get(c.id, 0)),
                    "last_login_at": c.last_login_at.isoformat() if c.last_login_at else None,
                    "created_at": c.created_at.isoformat() if c.created_at else None,
                }
                for c in custs
            ],
        }

    @staticmethod
    def list_branches_paginated(
        db: Session,
        actor: User,
        is_hub: Optional[bool] = None,
        company_id: Optional[int] = None,
        district: Optional[str] = None,
        city: Optional[str] = None,
        hub_id: Optional[int] = None,
        hub_type: Optional[str] = None,
        operating_status: Optional[str] = None,
        search: Optional[str] = None,
        page: int = 1,
        page_size: int = 25,
        sort_by: str = "branch_name",
        sort_order: str = "asc",
    ) -> Dict[str, Any]:
        eff_org = _effective_org_scope(actor, company_id)
        HubAlias = aliased(Branch)
        ManagerAlias = aliased(User)

        q = (
            db.query(Branch, Organization, HubAlias, ManagerAlias)
            .join(Organization, Organization.id == Branch.organization_id)
            .outerjoin(HubAlias, HubAlias.id == Branch.parent_hub_id)
            .outerjoin(ManagerAlias, ManagerAlias.id == Branch.manager_id)
        )
        if eff_org is not None:
            q = q.filter(Branch.organization_id == eff_org)
        if actor.role in {UserRole.BRANCH_MANAGER, UserRole.DELIVERY_AGENT} and actor.branch_id:
            if is_hub:
                q = q.filter(or_(Branch.id == actor.branch_id, Branch.branches.any(Branch.id == actor.branch_id)))
            else:
                q = q.filter(Branch.id == actor.branch_id)
        if is_hub is not None:
            q = q.filter(Branch.is_hub == is_hub)
        if district:
            q = q.filter(Branch.district.ilike(f"%{district.strip()}%"))
        if city:
            q = q.filter(Branch.city.ilike(f"%{city.strip()}%"))
        if hub_id is not None:
            q = q.filter(Branch.parent_hub_id == hub_id)
        if hub_type:
            q = q.filter(Branch.hub_type == hub_type.strip().upper())
        if operating_status:
            try:
                q = q.filter(Branch.operating_status == OperatingStatus(operating_status.strip().upper()))
            except ValueError:
                pass
        if search and search.strip():
            pat = f"%{search.strip()}%"
            q = q.filter(
                or_(
                    Branch.branch_name.ilike(pat),
                    Branch.branch_code.ilike(pat),
                    Branch.pincode.ilike(pat),
                    Branch.city.ilike(pat),
                    Organization.name.ilike(pat),
                )
            )

        sort_col = {
            "branch_name": Branch.branch_name,
            "branch_code": Branch.branch_code,
            "district": Branch.district,
            "city": Branch.city,
            "company_name": Organization.name,
            "created_at": Branch.created_at,
        }.get(sort_by, Branch.branch_name)
        q = q.order_by(desc(sort_col) if sort_order.lower() == "desc" else asc(sort_col))

        rows, total, clean_size = _paginate_query(q, page, page_size)
        branch_ids = [b.id for b, _, _, _ in rows]

        emp_map: Dict[int, int] = {}
        veh_map: Dict[int, int] = {}
        conn_map: Dict[int, int] = {}
        in_map: Dict[int, int] = {}
        out_map: Dict[int, int] = {}
        if branch_ids:
            for bid, cnt in db.query(User.branch_id, func.count(User.id)).filter(User.branch_id.in_(branch_ids)).group_by(User.branch_id).all():
                emp_map[bid] = int(cnt)
            for bid, cnt in db.query(Vehicle.branch_id, func.count(Vehicle.id)).filter(Vehicle.branch_id.in_(branch_ids)).group_by(Vehicle.branch_id).all():
                veh_map[bid] = int(cnt)
            if is_hub:
                for pid, cnt in db.query(Branch.parent_hub_id, func.count(Branch.id)).filter(Branch.parent_hub_id.in_(branch_ids)).group_by(Branch.parent_hub_id).all():
                    conn_map[pid] = int(cnt)
                for did, cnt in (
                    db.query(Parcel.dest_branch_id, func.count(Parcel.id))
                    .filter(Parcel.dest_branch_id.in_(branch_ids), Parcel.delivery_status != ParcelStatus.DELIVERED)
                    .group_by(Parcel.dest_branch_id)
                    .all()
                ):
                    in_map[did] = int(cnt)
                for oid, cnt in (
                    db.query(Parcel.origin_branch_id, func.count(Parcel.id))
                    .filter(Parcel.origin_branch_id.in_(branch_ids), Parcel.delivery_status != ParcelStatus.DELIVERED)
                    .group_by(Parcel.origin_branch_id)
                    .all()
                ):
                    out_map[oid] = int(cnt)

        items = []
        for b, org, p_hub, mgr in rows:
            items.append(
                {
                    "id": b.id,
                    "branch_code": b.branch_code,
                    "branch_name": b.branch_name,
                    "organization_id": b.organization_id,
                    "company_name": org.name,
                    "company_cin": org.company_cin,
                    "is_hub": b.is_hub,
                    "hub_type": b.hub_type,
                    "parent_hub_id": b.parent_hub_id,
                    "parent_hub_name": p_hub.branch_name if p_hub else None,
                    "district": b.district,
                    "city": b.city,
                    "address": b.address,
                    "pincode": b.pincode,
                    "latitude": b.latitude,
                    "longitude": b.longitude,
                    "verification_status": b.verification_status,
                    "operating_status": b.operating_status.value if b.operating_status else "ACTIVE",
                    "operating_hours": b.operating_hours,
                    "contact_email": b.contact_email,
                    "contact_phone": b.contact_phone,
                    "handling_capacity_kg": b.handling_capacity_kg,
                    "manager_id": b.manager_id,
                    "manager_name": mgr.full_name if mgr else None,
                    "employee_count": emp_map.get(b.id, 0),
                    "vehicle_count": veh_map.get(b.id, 0),
                    "connected_branches_count": conn_map.get(b.id, 0),
                    "incoming_shipments_count": in_map.get(b.id, 0),
                    "outgoing_shipments_count": out_map.get(b.id, 0),
                    "is_active": b.is_active,
                    "is_demo": b.is_demo,
                }
            )

        return {
            "total": total,
            "page": max(1, page),
            "page_size": clean_size,
            "total_pages": max(1, (total + clean_size - 1) // clean_size),
            "items": items,
        }

    @staticmethod
    def list_employees_paginated(
        db: Session,
        actor: User,
        company_id: Optional[int] = None,
        district: Optional[str] = None,
        city: Optional[str] = None,
        branch_id: Optional[int] = None,
        hub_id: Optional[int] = None,
        role: Optional[str] = None,
        designation: Optional[str] = None,
        availability: Optional[str] = None,
        account_status: Optional[str] = None,
        search: Optional[str] = None,
        page: int = 1,
        page_size: int = 25,
        sort_by: str = "full_name",
        sort_order: str = "asc",
    ) -> Dict[str, Any]:
        eff_org = _effective_org_scope(actor, company_id)
        q = (
            db.query(User, Organization, Branch)
            .outerjoin(Organization, Organization.id == User.organization_id)
            .outerjoin(Branch, Branch.id == User.branch_id)
            .filter(User.role != UserRole.CUSTOMER)
        )
        if eff_org is not None:
            q = q.filter(User.organization_id == eff_org)
        if actor.role == UserRole.BRANCH_MANAGER and actor.branch_id:
            q = q.filter(User.branch_id == actor.branch_id)
        elif branch_id is not None:
            q = q.filter(User.branch_id == branch_id)
        if hub_id is not None:
            q = q.filter(or_(User.branch_id == hub_id, Branch.parent_hub_id == hub_id))
        if district:
            q = q.filter(Branch.district.ilike(f"%{district.strip()}%"))
        if city:
            q = q.filter(Branch.city.ilike(f"%{city.strip()}%"))
        if role:
            try:
                q = q.filter(User.role == UserRole(role.strip().upper()))
            except ValueError:
                pass
        if designation:
            q = q.filter(
                or_(
                    User.designation.ilike(f"%{designation.strip()}%"),
                    User.employee_role_type.ilike(f"%{designation.strip()}%"),
                )
            )
        if availability:
            q = q.filter(User.availability_status == availability.strip().upper())
        if account_status:
            st = account_status.strip().upper()
            if st == "ACTIVE":
                q = q.filter(User.is_active == True, User.email_verified == True)
            elif st == "SUSPENDED":
                q = q.filter(User.is_active == False)
            elif st == "PENDING":
                q = q.filter(User.email_verified == False)
        if search and search.strip():
            pat = f"%{search.strip()}%"
            q = q.filter(
                or_(
                    User.full_name.ilike(pat),
                    User.email.ilike(pat),
                    User.employee_code.ilike(pat),
                    User.designation.ilike(pat),
                    Organization.name.ilike(pat),
                    Branch.branch_name.ilike(pat),
                )
            )

        sort_col = {
            "full_name": User.full_name,
            "email": User.email,
            "role": User.role,
            "company_name": Organization.name,
            "availability_status": User.availability_status,
            "created_at": User.created_at,
        }.get(sort_by, User.full_name)
        q = q.order_by(desc(sort_col) if sort_order.lower() == "desc" else asc(sort_col))

        rows, total, clean_size = _paginate_query(q, page, page_size)
        emp_ids = [u.id for u, _, _ in rows]

        veh_map: Dict[int, str] = {}
        if emp_ids:
            for eid, v_num in (
                db.query(Vehicle.assigned_employee_id, Vehicle.vehicle_number)
                .filter(Vehicle.assigned_employee_id.in_(emp_ids), Vehicle.is_active == True)
                .all()
            ):
                veh_map[eid] = v_num

        items = []
        for u, org, br in rows:
            items.append(
                {
                    "id": u.id,
                    "employee_code": u.employee_code,
                    "full_name": u.full_name,
                    "email": u.email,
                    "phone": u.phone,
                    "role": u.role.value,
                    "designation": u.designation,
                    "employee_role_type": u.employee_role_type,
                    "department": u.department,
                    "organization_id": u.organization_id,
                    "company_name": org.name if org else "LogiFlows Global Limited",
                    "branch_id": u.branch_id,
                    "branch_name": br.branch_name if br else None,
                    "district": br.district if br else None,
                    "city": br.city if br else None,
                    "availability_status": u.availability_status,
                    "shift_start": u.shift_start,
                    "shift_end": u.shift_end,
                    "licensed_vehicle_types": u.licensed_vehicle_types,
                    "assigned_vehicle_number": veh_map.get(u.id),
                    "is_active": u.is_active,
                    "email_verified": u.email_verified,
                    "is_demo_branch_login": u.is_demo_branch_login,
                    "is_demo": u.is_demo,
                    "last_login_at": u.last_login_at.isoformat() if u.last_login_at else None,
                }
            )

        return {
            "total": total,
            "page": max(1, page),
            "page_size": clean_size,
            "total_pages": max(1, (total + clean_size - 1) // clean_size),
            "items": items,
        }

    @staticmethod
    def list_vehicles_paginated(
        db: Session,
        actor: User,
        company_id: Optional[int] = None,
        district: Optional[str] = None,
        city: Optional[str] = None,
        branch_id: Optional[int] = None,
        hub_id: Optional[int] = None,
        vehicle_type: Optional[str] = None,
        status_filter: Optional[str] = None,
        search: Optional[str] = None,
        page: int = 1,
        page_size: int = 25,
        sort_by: str = "vehicle_number",
        sort_order: str = "asc",
    ) -> Dict[str, Any]:
        eff_org = _effective_org_scope(actor, company_id)
        DriverAlias = aliased(User)
        q = (
            db.query(Vehicle, Organization, Branch, DriverAlias)
            .join(Organization, Organization.id == Vehicle.organization_id)
            .outerjoin(Branch, Branch.id == Vehicle.branch_id)
            .outerjoin(DriverAlias, DriverAlias.id == Vehicle.assigned_employee_id)
        )
        if eff_org is not None:
            q = q.filter(Vehicle.organization_id == eff_org)
        if actor.role == UserRole.BRANCH_MANAGER and actor.branch_id:
            q = q.filter(Vehicle.branch_id == actor.branch_id)
        elif branch_id is not None:
            q = q.filter(Vehicle.branch_id == branch_id)
        if hub_id is not None:
            q = q.filter(or_(Vehicle.branch_id == hub_id, Branch.parent_hub_id == hub_id))
        if district:
            q = q.filter(Branch.district.ilike(f"%{district.strip()}%"))
        if city:
            q = q.filter(Branch.city.ilike(f"%{city.strip()}%"))
        if vehicle_type:
            try:
                q = q.filter(Vehicle.vehicle_type == VehicleType(vehicle_type.strip().upper()))
            except ValueError:
                pass
        if status_filter:
            try:
                q = q.filter(Vehicle.status == VehicleStatus(status_filter.strip().upper()))
            except ValueError:
                pass
        if search and search.strip():
            pat = f"%{search.strip()}%"
            q = q.filter(
                or_(
                    Vehicle.vehicle_number.ilike(pat),
                    Vehicle.vehicle_code.ilike(pat),
                    Vehicle.model.ilike(pat),
                    Organization.name.ilike(pat),
                    Branch.branch_name.ilike(pat),
                    DriverAlias.full_name.ilike(pat),
                )
            )

        sort_col = {
            "vehicle_number": Vehicle.vehicle_number,
            "vehicle_type": Vehicle.vehicle_type,
            "status": Vehicle.status,
            "company_name": Organization.name,
            "max_weight_kg": Vehicle.max_weight_kg,
        }.get(sort_by, Vehicle.vehicle_number)
        q = q.order_by(desc(sort_col) if sort_order.lower() == "desc" else asc(sort_col))

        rows, total, clean_size = _paginate_query(q, page, page_size)
        veh_ids = [v.id for v, _, _, _ in rows]

        route_map: Dict[int, Dict[str, Any]] = {}
        if veh_ids:
            for r in (
                db.query(DeliveryRoute)
                .filter(
                    DeliveryRoute.vehicle_id.in_(veh_ids),
                    DeliveryRoute.status.in_([RouteStatus.PLANNED, RouteStatus.DISPATCHED, RouteStatus.IN_PROGRESS]),
                )
                .all()
            ):
                route_map[r.vehicle_id] = {"id": r.id, "route_code": r.route_code, "status": r.status.value}

        items = []
        for v, org, br, drv in rows:
            ar = route_map.get(v.id)
            items.append(
                {
                    "id": v.id,
                    "vehicle_number": v.vehicle_number,
                    "vehicle_code": v.vehicle_code,
                    "vehicle_type": v.vehicle_type.value,
                    "model": v.model,
                    "organization_id": v.organization_id,
                    "company_name": org.name,
                    "branch_id": v.branch_id,
                    "branch_name": br.branch_name if br else None,
                    "district": br.district if br else None,
                    "city": br.city if br else None,
                    "assigned_employee_id": v.assigned_employee_id,
                    "assigned_driver_name": drv.full_name if drv else None,
                    "max_weight_kg": v.max_weight_kg,
                    "max_volume_cbm": v.max_volume_cbm,
                    "current_load_kg": v.current_load_kg,
                    "status": v.status.value,
                    "active_route_id": ar["id"] if ar else None,
                    "active_route_code": ar["route_code"] if ar else None,
                    "current_latitude": v.current_latitude,
                    "current_longitude": v.current_longitude,
                    "last_telemetry_at": v.last_telemetry_at.isoformat() if v.last_telemetry_at else None,
                    "verification_status": v.verification_status,
                    "is_active": v.is_active,
                    "is_demo": v.is_demo,
                }
            )

        return {
            "total": total,
            "page": max(1, page),
            "page_size": clean_size,
            "total_pages": max(1, (total + clean_size - 1) // clean_size),
            "items": items,
        }

    @staticmethod
    def list_shipments_paginated(
        db: Session,
        actor: User,
        company_id: Optional[int] = None,
        district: Optional[str] = None,
        city: Optional[str] = None,
        branch_id: Optional[int] = None,
        status_filter: Optional[str] = None,
        priority: Optional[str] = None,
        search: Optional[str] = None,
        page: int = 1,
        page_size: int = 25,
    ) -> Dict[str, Any]:
        eff_org = _effective_org_scope(actor, company_id)
        OrigBranch = aliased(Branch)
        DestBranch = aliased(Branch)
        BookOrg = aliased(Organization)
        OwnerOrg = aliased(Organization)

        q = (
            db.query(Parcel, OrigBranch, DestBranch, BookOrg, OwnerOrg)
            .join(OrigBranch, OrigBranch.id == Parcel.origin_branch_id)
            .join(DestBranch, DestBranch.id == Parcel.dest_branch_id)
            .outerjoin(BookOrg, BookOrg.id == Parcel.booking_organization_id)
            .outerjoin(OwnerOrg, OwnerOrg.id == Parcel.current_owner_organization_id)
        )
        if actor.role == UserRole.CUSTOMER:
            q = q.filter(Parcel.customer_id == actor.id)
        elif actor.role == UserRole.BRANCH_MANAGER and actor.branch_id:
            q = q.filter(
                or_(
                    Parcel.origin_branch_id == actor.branch_id,
                    Parcel.dest_branch_id == actor.branch_id,
                    Parcel.current_branch_id == actor.branch_id,
                )
            )
        elif eff_org is not None:
            q = q.filter(
                or_(
                    Parcel.booking_organization_id == eff_org,
                    Parcel.current_owner_organization_id == eff_org,
                    OrigBranch.organization_id == eff_org,
                    DestBranch.organization_id == eff_org,
                )
            )

        if branch_id is not None:
            q = q.filter(or_(Parcel.origin_branch_id == branch_id, Parcel.dest_branch_id == branch_id, Parcel.current_branch_id == branch_id))
        if district:
            d_pat = f"%{district.strip()}%"
            q = q.filter(or_(Parcel.sender_district.ilike(d_pat), Parcel.receiver_district.ilike(d_pat), OrigBranch.district.ilike(d_pat)))
        if city:
            c_pat = f"%{city.strip()}%"
            q = q.filter(or_(Parcel.sender_city.ilike(c_pat), Parcel.receiver_city.ilike(c_pat)))
        if status_filter:
            try:
                q = q.filter(Parcel.delivery_status == ParcelStatus(status_filter.strip().upper()))
            except ValueError:
                pass
        if priority:
            q = q.filter(Parcel.priority == priority.strip().upper())
        if search and search.strip():
            pat = f"%{search.strip()}%"
            q = q.filter(
                or_(
                    Parcel.tracking_number.ilike(pat),
                    Parcel.sender_name.ilike(pat),
                    Parcel.receiver_name.ilike(pat),
                    Parcel.sender_city.ilike(pat),
                    Parcel.receiver_city.ilike(pat),
                )
            )

        q = q.order_by(Parcel.created_at.desc())
        rows, total, clean_size = _paginate_query(q, page, page_size)

        items = [
            {
                "id": p.id,
                "tracking_number": p.tracking_number,
                "booking_organization_id": p.booking_organization_id,
                "booking_company_name": b_org.name if b_org else None,
                "current_owner_organization_id": p.current_owner_organization_id,
                "current_owner_company_name": o_org.name if o_org else None,
                "company_name": (o_org.name if o_org else (b_org.name if b_org else None)),
                "origin_branch_id": p.origin_branch_id,
                "origin_branch_name": ob.branch_name,
                "origin_branch_code": ob.branch_code,
                "dest_branch_id": p.dest_branch_id,
                "dest_branch_name": db_br.branch_name,
                "dest_branch_code": db_br.branch_code,
                "sender_name": p.sender_name,
                "sender_city": p.sender_city,
                "sender_district": p.sender_district,
                "receiver_name": p.receiver_name,
                "receiver_city": p.receiver_city,
                "receiver_district": p.receiver_district,
                "service_type": p.service_type.value,
                "delivery_status": p.delivery_status.value,
                "review_status": getattr(p, "review_status", "PENDING_REVIEW") or "PENDING_REVIEW",
                "shipment_plan_confirmed": bool(getattr(p, "shipment_plan_confirmed", False)),
                "priority": p.priority,
                "payment_status": p.payment_status.value,
                "weight_kg": p.weight_kg,
                "total_charge": p.total_charge,
                "booking_date": p.booking_date.isoformat() if p.booking_date else None,
            }
            for p, ob, db_br, b_org, o_org in rows
        ]
        return {
            "total": total,
            "page": max(1, page),
            "page_size": clean_size,
            "total_pages": max(1, (total + clean_size - 1) // clean_size),
            "items": items,
        }

    @staticmethod
    def list_users_access(
        db: Session,
        actor: User,
        company_id: Optional[int] = None,
        branch_id: Optional[int] = None,
        role: Optional[str] = None,
        is_active: Optional[bool] = None,
        email_verified: Optional[bool] = None,
        search: Optional[str] = None,
        page: int = 1,
        page_size: int = 25,
    ) -> Dict[str, Any]:
        eff_org = _effective_org_scope(actor, company_id)
        q = (
            db.query(User, Organization, Branch)
            .outerjoin(Organization, Organization.id == User.organization_id)
            .outerjoin(Branch, Branch.id == User.branch_id)
        )
        if eff_org is not None:
            q = q.filter(User.organization_id == eff_org)
        if actor.role == UserRole.BRANCH_MANAGER and actor.branch_id:
            q = q.filter(User.branch_id == actor.branch_id)
        elif branch_id is not None:
            q = q.filter(User.branch_id == branch_id)
        if role:
            try:
                q = q.filter(User.role == UserRole(role.strip().upper()))
            except ValueError:
                pass
        if is_active is not None:
            q = q.filter(User.is_active == is_active)
        if email_verified is not None:
            q = q.filter(User.email_verified == email_verified)
        if search and search.strip():
            pat = f"%{search.strip()}%"
            q = q.filter(
                or_(
                    User.full_name.ilike(pat),
                    User.email.ilike(pat),
                    Organization.name.ilike(pat),
                    Branch.branch_name.ilike(pat),
                )
            )

        q = q.order_by(User.created_at.desc())
        rows, total, clean_size = _paginate_query(q, page, page_size)
        return {
            "total": total,
            "page": max(1, page),
            "page_size": clean_size,
            "total_pages": max(1, (total + clean_size - 1) // clean_size),
            "items": [
                {
                    "id": u.id,
                    "full_name": u.full_name,
                    "email": u.email,
                    "role": u.role.value,
                    "designation": u.designation,
                    "organization_id": u.organization_id,
                    "company_name": org.name if org else "LogiFlows Global Limited",
                    "branch_id": u.branch_id,
                    "branch_name": br.branch_name if br else None,
                    "is_active": u.is_active,
                    "email_verified": u.email_verified,
                    "must_change_password": u.must_change_password,
                    "is_demo": u.is_demo,
                    "is_demo_branch_login": u.is_demo_branch_login,
                    "last_login_at": u.last_login_at.isoformat() if u.last_login_at else None,
                    "created_at": u.created_at.isoformat() if u.created_at else None,
                }
                for u, org, br in rows
            ],
        }

    @staticmethod
    def invite_user_account(
        db: Session,
        actor: User,
        email: str,
        full_name: str,
        role: UserRole,
        organization_id: Optional[int] = None,
        branch_id: Optional[int] = None,
        designation: Optional[str] = None,
        phone: Optional[str] = None,
        licensed_vehicle_types: Optional[str] = None,
    ) -> Dict[str, Any]:
        if actor.role not in {UserRole.SUPER_ADMIN, UserRole.ORG_ADMIN, UserRole.BRANCH_MANAGER}:
            raise HTTPException(status_code=403, detail="Unauthorized to invite accounts")
        if role == UserRole.SUPER_ADMIN and actor.role != UserRole.SUPER_ADMIN:
            raise HTTPException(status_code=403, detail="Only Super Admin can invite platform administrators")
        if actor.role == UserRole.BRANCH_MANAGER and role != UserRole.DELIVERY_AGENT:
            raise HTTPException(status_code=403, detail="Branch Managers may only invite Delivery Agents")

        eff_org = organization_id if actor.role == UserRole.SUPER_ADMIN else actor.organization_id
        clean_email = email.strip().lower()
        if db.query(User).filter(User.email == clean_email).first():
            raise HTTPException(status_code=409, detail=f"Account '{clean_email}' already exists")

        user = User(
            email=clean_email,
            hashed_password=get_password_hash(secrets.token_urlsafe(24)),
            full_name=full_name.strip(),
            phone=phone.strip() if phone else None,
            role=role,
            designation=designation or role.value.replace("_", " ").title(),
            organization_id=eff_org,
            branch_id=branch_id if actor.role != UserRole.BRANCH_MANAGER else actor.branch_id,
            licensed_vehicle_types=licensed_vehicle_types,
            is_active=True,
            email_verified=False,
            must_change_password=True,
            is_demo=False,
        )
        db.add(user)
        db.flush()

        now = datetime.now(timezone.utc)
        expires_at = now + timedelta(hours=24)
        jti = uuid.uuid4().hex
        token = jwt.encode(
            {"sub": str(user.id), "email": user.email, "type": "invite", "jti": jti, "exp": int(expires_at.timestamp())},
            settings.SECRET_KEY,
            algorithm=settings.ALGORITHM,
        )
        db.add(
            AccountInvitation(
                user_id=user.id,
                email=user.email,
                token_jti=jti,
                purpose="INVITE",
                invited_by_id=actor.id,
                expires_at=expires_at,
            )
        )
        record_audit_log(
            db,
            action="USER_INVITED",
            resource_type="USER",
            resource_id=str(user.id),
            actor=actor,
            organization_id=eff_org,
            details={"email": user.email, "role": role.value},
        )
        db.commit()
        return {
            "user_id": user.id,
            "email": user.email,
            "role": user.role.value,
            "invite_token": token,
            "invite_url": f"/set-password?token={token}",
            "expires_at": expires_at.isoformat(),
        }

    @staticmethod
    def update_user_access(
        db: Session,
        actor: User,
        target_user_id: int,
        role: Optional[UserRole] = None,
        is_active: Optional[bool] = None,
        organization_id: Optional[int] = None,
        branch_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        if actor.role not in {UserRole.SUPER_ADMIN, UserRole.ORG_ADMIN}:
            raise HTTPException(status_code=403, detail="Admin privilege required")
        target = db.query(User).filter(User.id == target_user_id).first()
        if not target:
            raise HTTPException(status_code=404, detail="User not found")
        if actor.role != UserRole.SUPER_ADMIN:
            if target.organization_id != actor.organization_id or target.role == UserRole.SUPER_ADMIN:
                raise HTTPException(status_code=403, detail="Cross-company user modification is prohibited")
            if role == UserRole.SUPER_ADMIN:
                raise HTTPException(status_code=403, detail="Cannot promote user to Super Admin")

        if role is not None:
            target.role = role
        if is_active is not None:
            target.is_active = is_active
        if organization_id is not None and actor.role == UserRole.SUPER_ADMIN:
            target.organization_id = organization_id
        if branch_id is not None:
            target.branch_id = branch_id

        record_audit_log(
            db,
            action="USER_ACCESS_UPDATED",
            resource_type="USER",
            resource_id=str(target.id),
            actor=actor,
            organization_id=target.organization_id,
            details={"role": target.role.value, "is_active": target.is_active},
        )
        db.commit()
        return {"id": target.id, "email": target.email, "role": target.role.value, "is_active": target.is_active}

    @staticmethod
    def revoke_user_sessions(db: Session, actor: User, target_user_id: int) -> Dict[str, Any]:
        if actor.role not in {UserRole.SUPER_ADMIN, UserRole.ORG_ADMIN}:
            raise HTTPException(status_code=403, detail="Admin privilege required")
        target = db.query(User).filter(User.id == target_user_id).first()
        if not target:
            raise HTTPException(status_code=404, detail="User not found")
        if actor.role != UserRole.SUPER_ADMIN and target.organization_id != actor.organization_id:
            raise HTTPException(status_code=403, detail="Unauthorized cross-company session revocation")

        now = datetime.now(timezone.utc)
        target.tokens_valid_after = now + timedelta(seconds=1)
        record_audit_log(
            db,
            action="USER_SESSIONS_REVOKED",
            resource_type="USER",
            resource_id=str(target.id),
            actor=actor,
            organization_id=target.organization_id,
            details={"revoked_before": now.isoformat()},
        )
        db.commit()
        return {"id": target.id, "email": target.email, "status": "ALL_SESSIONS_REVOKED"}

    @staticmethod
    def initiate_password_reset(db: Session, actor: User, target_user_id: int) -> Dict[str, Any]:
        if actor.role not in {UserRole.SUPER_ADMIN, UserRole.ORG_ADMIN, UserRole.BRANCH_MANAGER}:
            raise HTTPException(status_code=403, detail="Admin privilege required")
        target = db.query(User).filter(User.id == target_user_id).first()
        if not target:
            raise HTTPException(status_code=404, detail="User not found")
        if actor.role != UserRole.SUPER_ADMIN and target.organization_id != actor.organization_id:
            raise HTTPException(status_code=403, detail="Unauthorized password reset")

        now = datetime.now(timezone.utc)
        expires_at = now + timedelta(hours=12)
        jti = uuid.uuid4().hex
        token = jwt.encode(
            {"sub": str(target.id), "email": target.email, "type": "password_reset", "jti": jti, "exp": int(expires_at.timestamp())},
            settings.SECRET_KEY,
            algorithm=settings.ALGORITHM,
        )
        target.must_change_password = True
        db.add(
            AccountInvitation(
                user_id=target.id,
                email=target.email,
                token_jti=jti,
                purpose="PASSWORD_RESET",
                invited_by_id=actor.id,
                expires_at=expires_at,
            )
        )
        record_audit_log(
            db,
            action="USER_PASSWORD_RESET_INITIATED",
            resource_type="USER",
            resource_id=str(target.id),
            actor=actor,
            organization_id=target.organization_id,
            details={"email": target.email},
        )
        db.commit()
        return {
            "user_id": target.id,
            "email": target.email,
            "reset_token": token,
            "reset_url": f"/set-password?token={token}",
            "expires_at": expires_at.isoformat(),
        }

    @staticmethod
    def list_audit_logs(
        db: Session,
        actor: User,
        company_id: Optional[int] = None,
        action: Optional[str] = None,
        resource_type: Optional[str] = None,
        search: Optional[str] = None,
        page: int = 1,
        page_size: int = 25,
    ) -> Dict[str, Any]:
        if actor.role not in {UserRole.SUPER_ADMIN, UserRole.ORG_ADMIN}:
            raise HTTPException(status_code=403, detail="Admin role required to inspect audit logs")
        eff_org = _effective_org_scope(actor, company_id)

        ActorAlias = aliased(User)
        OrgAlias = aliased(Organization)
        q = (
            db.query(AuditLog, ActorAlias, OrgAlias)
            .outerjoin(ActorAlias, ActorAlias.id == AuditLog.actor_id)
            .outerjoin(OrgAlias, OrgAlias.id == AuditLog.organization_id)
        )
        if eff_org is not None:
            q = q.filter(AuditLog.organization_id == eff_org)
        if action:
            q = q.filter(AuditLog.action.ilike(f"%{action.strip()}%"))
        if resource_type:
            q = q.filter(AuditLog.resource_type.ilike(f"%{resource_type.strip()}%"))
        if search and search.strip():
            pat = f"%{search.strip()}%"
            q = q.filter(
                or_(
                    AuditLog.action.ilike(pat),
                    AuditLog.resource_type.ilike(pat),
                    AuditLog.resource_id.ilike(pat),
                    AuditLog.details.ilike(pat),
                    ActorAlias.email.ilike(pat),
                )
            )
        q = q.order_by(AuditLog.created_at.desc())
        rows, total, clean_size = _paginate_query(q, page, page_size)
        return {
            "total": total,
            "page": max(1, page),
            "page_size": clean_size,
            "total_pages": max(1, (total + clean_size - 1) // clean_size),
            "items": [
                {
                    "id": log.id,
                    "organization_id": log.organization_id,
                    "company_name": org.name if org else "Platform Global",
                    "actor_id": log.actor_id,
                    "actor_email": act_u.email if act_u else None,
                    "actor_role": log.actor_role,
                    "action": log.action,
                    "resource_type": log.resource_type,
                    "resource_id": log.resource_id,
                    "details": log.details,
                    "created_at": log.created_at.isoformat() if log.created_at else None,
                }
                for log, act_u, org in rows
            ],
        }
