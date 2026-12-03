"""Multi-company onboarding, platform metrics, partner agreements, inter-company transfers, and customer recommendation engine."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import secrets
from typing import Any, Dict, List, Optional

from fastapi import HTTPException, status
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.security import get_password_hash
from app.models.branch import Branch
from app.models.custody import CustodyScan
from app.models.ecosystem import (
    CompanyPricingRule,
    InterCompanyTransfer,
    Invoice,
    PartnerAgreement,
    PartnerSettlement,
)
from app.models.enums import (
    OperatingStatus,
    ParcelStatus,
    ScanType,
    ServiceType,
    UserRole,
)
from app.models.logistics_company import LogisticsCompany
from app.models.organization import Organization
from app.models.parcel import Parcel
from app.models.tracking import TrackingHistory
from app.models.user import User
from app.models.vehicle import Vehicle
from app.services.audit_service import record_audit_log
from app.services.custody_service import CustodyService
from app.services.geography_service import resolve_tamil_nadu_district
from app.services.pricing_service import PricingEngine
from app.services.routing.local import estimate_road_distance_km, haversine_km
from app.schemas.custody import CustodyScanRequest


def _require_not_demo_branch_desk(user: User) -> None:
    if user.is_demo_branch_login:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Shared branch demonstration logins cannot perform organization-wide governance or financial actions.",
        )


def validate_driver_vehicle_eligibility(driver: User, vehicle: Vehicle) -> None:
    """Ensure driver license permits operating the target vehicle category."""
    if not driver.licensed_vehicle_types:
        return
    allowed = {v.strip().upper() for v in driver.licensed_vehicle_types.split(",") if v.strip()}
    if allowed and vehicle.vehicle_type.value.upper() not in allowed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Driver '{driver.full_name}' is not licensed for {vehicle.vehicle_type.value} (licensed: {', '.join(sorted(allowed))}).",
        )


class EcosystemService:
    """Handles platform administration, onboarding, partner agreements, inter-company transfers, and multi-company discovery."""

    @staticmethod
    def get_platform_overview(db: Session) -> Dict[str, Any]:
        """Distinguish directory master counts from active production vs demonstration operational entities."""
        directory_total = db.query(LogisticsCompany).count()
        directory_verified = db.query(LogisticsCompany).filter(LogisticsCompany.verification_status == "VERIFIED").count()

        all_orgs = db.query(Organization).all()
        active_prod_orgs = sum(1 for o in all_orgs if o.is_active and not o.is_demo and o.onboarding_status in {"ACTIVE", "VERIFIED"})
        demo_orgs = sum(1 for o in all_orgs if o.is_demo or o.onboarding_status == "DEMO_ONLY")
        pending_onboarding = sum(1 for o in all_orgs if o.onboarding_status in {"ONBOARDING_PENDING", "VERIFICATION_PENDING"})

        branches_prod = db.query(Branch).filter(Branch.is_active == True, Branch.is_demo == False).count()
        branches_demo = db.query(Branch).filter(Branch.is_active == True, Branch.is_demo == True).count()
        hubs_active = db.query(Branch).filter(Branch.is_active == True, Branch.is_hub == True).count()

        vehicles_prod = db.query(Vehicle).filter(Vehicle.is_active == True, Vehicle.is_demo == False).count()
        vehicles_demo = db.query(Vehicle).filter(Vehicle.is_active == True, Vehicle.is_demo == True).count()

        shipments_total = db.query(Parcel).count()
        shipments_delivered = db.query(Parcel).filter(Parcel.delivery_status == ParcelStatus.DELIVERED).count()
        active_agreements = db.query(PartnerAgreement).filter(PartnerAgreement.status == "ACTIVE").count()
        transfers_total = db.query(InterCompanyTransfer).count()

        return {
            "directory_companies_listed": directory_total,
            "directory_companies_verified_coords": directory_verified,
            "active_production_partners": active_prod_orgs,
            "demonstration_organizations": demo_orgs,
            "pending_onboarding_organizations": pending_onboarding,
            "operational_branches_verified": branches_prod,
            "demonstration_branches": branches_demo,
            "active_hubs": hubs_active,
            "verified_vehicles": vehicles_prod,
            "demonstration_vehicles": vehicles_demo,
            "shipments_total": shipments_total,
            "shipments_delivered": shipments_delivered,
            "active_partner_agreements": active_agreements,
            "inter_company_transfers": transfers_total,
        }

    @staticmethod
    def onboard_directory_company(
        db: Session,
        actor: User,
        cin: str,
        representative_name: str,
        admin_email: str,
        admin_full_name: str,
        admin_password: str,
        serviceable_districts: List[str],
        supported_service_types: List[str],
        activate_immediately: bool = False,
    ) -> Dict[str, Any]:
        """Step through authorized onboarding from directory master entry to active organization."""
        if actor.role != UserRole.SUPER_ADMIN:
            raise HTTPException(status_code=403, detail="Super Admin authorization required for company onboarding")
        _require_not_demo_branch_desk(actor)

        clean_cin = cin.strip().upper()
        comp = db.query(LogisticsCompany).filter(LogisticsCompany.cin == clean_cin).first()
        if not comp:
            raise HTTPException(status_code=404, detail=f"Company with CIN '{clean_cin}' not found in directory")

        existing_org = db.query(Organization).filter(Organization.company_cin == clean_cin).first()
        if existing_org and not existing_org.is_demo and existing_org.onboarding_status == "ACTIVE":
            raise HTTPException(status_code=409, detail="This company is already onboarded as an active partner")

        clean_email = admin_email.strip().lower()
        if db.query(User).filter(User.email == clean_email).first():
            raise HTTPException(status_code=409, detail=f"Email '{clean_email}' is already registered")

        now = datetime.now(timezone.utc)
        target_status = "ACTIVE" if activate_immediately else "VERIFICATION_PENDING"

        if existing_org:
            org = existing_org
            org.is_demo = False
            org.source_type = "VERIFIED_OPERATIONAL"
            org.verification_status = "VERIFIED" if activate_immediately else "PENDING"
            org.onboarding_status = target_status
            org.representative_name = representative_name.strip()
            org.representative_verified = activate_immediately
            org.serviceable_districts = ",".join(serviceable_districts) if serviceable_districts else (comp.district or comp.demo_city)
            org.supported_service_types = ",".join(supported_service_types) if supported_service_types else "STANDARD,EXPRESS"
            org.verified_at = now if activate_immediately else None
            org.verified_by_id = actor.id if activate_immediately else None
        else:
            org = Organization(
                name=comp.company_name[:255],
                code=f"TN-{clean_cin[:14]}",
                company_cin=clean_cin,
                contact_email=clean_email,
                contact_phone="+91-9840000000",
                address=comp.registered_address[:500],
                is_active=True,
                source_type="VERIFIED_OPERATIONAL",
                verification_status="VERIFIED" if activate_immediately else "PENDING",
                onboarding_status=target_status,
                representative_name=representative_name.strip(),
                representative_verified=activate_immediately,
                serviceable_districts=",".join(serviceable_districts) if serviceable_districts else (comp.district or comp.demo_city),
                supported_service_types=",".join(supported_service_types) if supported_service_types else "STANDARD,EXPRESS",
                verified_at=now if activate_immediately else None,
                verified_by_id=actor.id if activate_immediately else None,
                is_demo=False,
            )
            db.add(org)
            db.flush()

        admin_user = User(
            organization_id=org.id,
            email=clean_email,
            hashed_password=get_password_hash(admin_password),
            full_name=admin_full_name.strip(),
            role=UserRole.ORG_ADMIN,
            employee_role_type="ORG_ADMIN",
            is_active=True,
            is_demo=False,
            must_change_password=True,
            source_type="VERIFIED_OPERATIONAL",
            verification_status="VERIFIED",
        )
        db.add(admin_user)

        record_audit_log(
            db,
            action="COMPANY_ONBOARDING_CREATED",
            resource_type="ORGANIZATION",
            resource_id=str(org.id),
            actor=actor,
            organization_id=org.id,
            details={"cin": clean_cin, "onboarding_status": target_status, "representative": representative_name},
        )
        db.commit()
        db.refresh(org)
        return {
            "organization_id": org.id,
            "cin": org.company_cin,
            "name": org.name,
            "onboarding_status": org.onboarding_status,
            "admin_email": admin_user.email,
            "must_change_password": admin_user.must_change_password,
        }

    @staticmethod
    def update_onboarding_status(
        db: Session,
        actor: User,
        org_id: int,
        new_status: str,
        representative_verified: Optional[bool] = None,
    ) -> Organization:
        if actor.role != UserRole.SUPER_ADMIN:
            raise HTTPException(status_code=403, detail="Super Admin authorization required")
        allowed = {"ONBOARDING_PENDING", "VERIFICATION_PENDING", "VERIFIED", "ACTIVE", "SUSPENDED", "DEMO_ONLY"}
        clean = new_status.strip().upper()
        if clean not in allowed:
            raise HTTPException(status_code=400, detail=f"Invalid onboarding status '{new_status}'")

        org = db.query(Organization).filter(Organization.id == org_id).first()
        if not org:
            raise HTTPException(status_code=404, detail="Organization not found")
        org.onboarding_status = clean
        if representative_verified is not None:
            org.representative_verified = representative_verified
        if clean in {"VERIFIED", "ACTIVE"}:
            org.verified_at = datetime.now(timezone.utc)
            org.verified_by_id = actor.id
            org.verification_status = "VERIFIED"
            org.is_active = True
        elif clean == "SUSPENDED":
            org.is_active = False

        record_audit_log(
            db,
            action=f"ONBOARDING_STATUS_{clean}",
            resource_type="ORGANIZATION",
            resource_id=str(org.id),
            actor=actor,
            organization_id=org.id,
            details={"onboarding_status": clean},
        )
        db.commit()
        db.refresh(org)
        return org

    @staticmethod
    def create_partner_agreement(
        db: Session,
        actor: User,
        source_org_id: int,
        partner_org_id: int,
        permitted_services: str = "STANDARD,EXPRESS",
        permitted_districts: str = "ALL",
        allow_hub_sharing: bool = True,
        allow_vehicle_sharing: bool = False,
        allow_last_mile_transfer: bool = True,
        commission_pct: float = 15.0,
        settlement_terms: str = "NET_15_DEMO",
        auto_activate: bool = False,
    ) -> PartnerAgreement:
        _require_not_demo_branch_desk(actor)
        if actor.role != UserRole.SUPER_ADMIN and actor.organization_id != source_org_id:
            raise HTTPException(status_code=403, detail="Unauthorized to initiate agreements on behalf of another organization")
        if source_org_id == partner_org_id:
            raise HTTPException(status_code=400, detail="Source and partner organizations must be distinct")

        src = db.query(Organization).filter(Organization.id == source_org_id, Organization.is_active == True).first()
        dst = db.query(Organization).filter(Organization.id == partner_org_id, Organization.is_active == True).first()
        if not src or not dst:
            raise HTTPException(status_code=404, detail="Source or partner organization not found")

        existing = (
            db.query(PartnerAgreement)
            .filter(
                PartnerAgreement.source_org_id == source_org_id,
                PartnerAgreement.partner_org_id == partner_org_id,
                PartnerAgreement.status.in_(["PENDING", "ACTIVE"]),
            )
            .first()
        )
        if existing:
            raise HTTPException(status_code=409, detail="An active or pending agreement already exists between these companies")

        is_demo = bool(src.is_demo or dst.is_demo)
        now = datetime.now(timezone.utc)
        can_auto_activate = auto_activate and actor.role == UserRole.SUPER_ADMIN
        ag = PartnerAgreement(
            source_org_id=source_org_id,
            partner_org_id=partner_org_id,
            status="ACTIVE" if can_auto_activate else "PENDING",
            permitted_services=permitted_services,
            permitted_districts=permitted_districts,
            allow_hub_sharing=allow_hub_sharing,
            allow_vehicle_sharing=allow_vehicle_sharing,
            allow_last_mile_transfer=allow_last_mile_transfer,
            commission_pct=commission_pct,
            settlement_terms=settlement_terms,
            effective_at=now if can_auto_activate else None,
            requested_by_id=actor.id,
            approved_by_id=actor.id if can_auto_activate else None,
            is_demo=is_demo,
        )
        db.add(ag)
        db.commit()
        db.refresh(ag)
        return ag

    @staticmethod
    def respond_partner_agreement(
        db: Session,
        actor: User,
        agreement_id: int,
        action: str,
        reason: Optional[str] = None,
    ) -> PartnerAgreement:
        _require_not_demo_branch_desk(actor)
        ag = db.query(PartnerAgreement).filter(PartnerAgreement.id == agreement_id).first()
        if not ag:
            raise HTTPException(status_code=404, detail="Partner agreement not found")

        clean = action.strip().upper()
        if clean not in {"APPROVE", "REJECT", "SUSPEND"}:
            raise HTTPException(status_code=400, detail="Invalid agreement response action (APPROVE | REJECT | SUSPEND)")

        if actor.role != UserRole.SUPER_ADMIN:
            if clean in {"APPROVE", "REJECT"} and actor.organization_id != ag.partner_org_id:
                raise HTTPException(status_code=403, detail="Only the invited partner organization or Super Admin may approve/reject")
            if clean == "SUSPEND" and actor.organization_id not in {ag.source_org_id, ag.partner_org_id}:
                raise HTTPException(status_code=403, detail="Unauthorized to suspend unrelated agreement")

        now = datetime.now(timezone.utc)
        if clean == "APPROVE":
            ag.status = "ACTIVE"
            ag.effective_at = now
            ag.approved_by_id = actor.id
        elif clean == "REJECT":
            ag.status = "REJECTED"
            ag.rejection_reason = reason or "Declined by partner administrator"
        elif clean == "SUSPEND":
            ag.status = "SUSPENDED"
            ag.rejection_reason = reason or "Suspended pending operational review"

        db.commit()
        db.refresh(ag)
        return ag

    @staticmethod
    def list_partner_agreements(db: Session, actor: User, org_id: Optional[int] = None) -> List[Dict[str, Any]]:
        q = db.query(PartnerAgreement)
        if actor.role != UserRole.SUPER_ADMIN:
            scoped = actor.organization_id
            if not scoped:
                return []
            q = q.filter(or_(PartnerAgreement.source_org_id == scoped, PartnerAgreement.partner_org_id == scoped))
        elif org_id is not None:
            q = q.filter(or_(PartnerAgreement.source_org_id == org_id, PartnerAgreement.partner_org_id == org_id))

        rows = q.order_by(PartnerAgreement.created_at.desc()).all()
        return [
            {
                "id": r.id,
                "source_org_id": r.source_org_id,
                "source_org_name": r.source_org.name if r.source_org else None,
                "partner_org_id": r.partner_org_id,
                "partner_org_name": r.partner_org.name if r.partner_org else None,
                "status": r.status,
                "permitted_services": r.permitted_services,
                "permitted_districts": r.permitted_districts,
                "allow_hub_sharing": r.allow_hub_sharing,
                "allow_vehicle_sharing": r.allow_vehicle_sharing,
                "allow_last_mile_transfer": r.allow_last_mile_transfer,
                "commission_pct": r.commission_pct,
                "settlement_terms": r.settlement_terms,
                "is_demo": r.is_demo,
                "effective_at": r.effective_at.isoformat() if r.effective_at else None,
            }
            for r in rows
        ]

    @staticmethod
    def recommend_courier_companies(
        db: Session,
        sender_city: str,
        receiver_city: str,
        weight_kg: float,
        length_cm: float = 20.0,
        width_cm: float = 15.0,
        height_cm: float = 10.0,
        service_type: ServiceType = ServiceType.EXPRESS,
        preference: str = "FASTEST",
        include_demo: bool = True,
    ) -> Dict[str, Any]:
        """Discover active participating courier organizations serving origin -> destination without invented prices/ratings."""
        s_lower = sender_city.strip().lower()
        r_lower = receiver_city.strip().lower()
        origin_candidates = (
            db.query(Branch.organization_id)
            .filter(
                Branch.is_active == True,
                Branch.operating_status == OperatingStatus.ACTIVE,
                or_(Branch.city.ilike(f"%{s_lower}%"), Branch.district.ilike(f"%{s_lower}%")),
            )
            .distinct()
            .all()
        )
        candidate_org_ids = [row[0] for row in origin_candidates if row[0] is not None]
        if not candidate_org_ids:
            return {"sender_city": sender_city, "receiver_city": receiver_city, "count": 0, "recommendations": []}

        orgs = (
            db.query(Organization)
            .filter(Organization.is_active == True, Organization.id.in_(candidate_org_ids))
            .all()
        )
        eligible_orgs = [
            o
            for o in orgs
            if (o.onboarding_status in {"ACTIVE", "VERIFIED"} or (include_demo and o.onboarding_status == "DEMO_ONLY"))
        ]
        options: List[Dict[str, Any]] = []

        for org in eligible_orgs:
            supported = {s.strip().upper() for s in (org.supported_service_types or "STANDARD,EXPRESS").split(",")}
            if service_type.value not in supported:
                continue

            branches = (
                db.query(Branch)
                .filter(
                    Branch.organization_id == org.id,
                    Branch.is_active == True,
                    Branch.operating_status == OperatingStatus.ACTIVE,
                )
                .all()
            )
            if not branches:
                continue

            origin_b = next(
                (b for b in branches if s_lower in b.city.lower() or (b.district and s_lower in b.district.lower())),
                None,
            )
            dest_b = next(
                (b for b in branches if r_lower in b.city.lower() or (b.district and r_lower in b.district.lower())),
                None,
            )

            # Check if an ACTIVE PartnerAgreement provides destination coverage when company lacks direct dest branch
            via_partner = None
            if origin_b and not dest_b:
                agreements = (
                    db.query(PartnerAgreement)
                    .filter(
                        PartnerAgreement.source_org_id == org.id,
                        PartnerAgreement.status == "ACTIVE",
                        PartnerAgreement.allow_last_mile_transfer == True,
                    )
                    .all()
                )
                for ag in agreements:
                    p_branches = (
                        db.query(Branch)
                        .filter(
                            Branch.organization_id == ag.partner_org_id,
                            Branch.is_active == True,
                            Branch.operating_status == OperatingStatus.ACTIVE,
                        )
                        .all()
                    )
                    match_p_b = next(
                        (pb for pb in p_branches if r_lower in pb.city.lower() or (pb.district and r_lower in pb.district.lower())),
                        None,
                    )
                    if match_p_b:
                        dest_b = match_p_b
                        via_partner = ag
                        break

            if not origin_b or not dest_b:
                continue

            vehicles_count = (
                db.query(Vehicle)
                .filter(Vehicle.organization_id == org.id, Vehicle.is_active == True)
                .count()
            )
            dist_km = round(
                estimate_road_distance_km(
                    float(origin_b.latitude or 13.08),
                    float(origin_b.longitude or 80.27),
                    float(dest_b.latitude or 13.08),
                    float(dest_b.longitude or 80.27),
                ),
                1,
            )

            # Check company-specific pricing rule or standard configured pricing
            rule = (
                db.query(CompanyPricingRule)
                .filter(
                    CompanyPricingRule.organization_id == org.id,
                    CompanyPricingRule.service_type == service_type.value,
                    CompanyPricingRule.is_active == True,
                )
                .first()
            )
            if rule:
                vol_wt = round((length_cm * width_cm * height_cm) / 5000.0, 2)
                chg_wt = max(weight_kg, vol_wt)
                sub = round(
                    rule.base_charge_inr + chg_wt * rule.per_kg_rate_inr + dist_km * rule.per_km_rate_inr + rule.pickup_fee_inr + rule.handling_fee_inr,
                    2,
                )
                tax = round(sub * (rule.tax_rate_pct / 100.0), 2)
                total_inr = round(sub + tax, 2)
                sla_days = rule.estimated_sla_days
                pricing_source = "COMPANY_CONFIGURED_TARIFF"
            else:
                q = PricingEngine.calculate_quote(weight_kg, length_cm, width_cm, height_cm, service_type)
                total_inr = float(q.total_charge)
                sla_days = int(q.estimated_delivery_days)
                pricing_source = "PLATFORM_STANDARD_TARIFF"

            est_transit_hours = round(max(4.0, dist_km / 38.0 + (12.0 if via_partner else 4.0)), 1)
            options.append(
                {
                    "organization_id": org.id,
                    "company_name": org.name,
                    "cin": org.company_cin,
                    "onboarding_status": org.onboarding_status,
                    "is_demo": org.is_demo,
                    "origin_branch_id": origin_b.id,
                    "origin_branch_name": origin_b.branch_name,
                    "dest_branch_id": dest_b.id,
                    "dest_branch_name": dest_b.branch_name,
                    "uses_partner_network": via_partner is not None,
                    "partner_org_name": via_partner.partner_org.name if (via_partner and via_partner.partner_org) else None,
                    "agreement_id": via_partner.id if via_partner else None,
                    "available_vehicles_count": vehicles_count,
                    "estimated_distance_km": dist_km,
                    "estimated_transit_hours": est_transit_hours,
                    "estimated_sla_days": sla_days,
                    "quoted_price_inr": total_inr,
                    "pricing_source": pricing_source,
                    "explanation": (
                        f"Operates {origin_b.branch_name} -> Partner {via_partner.partner_org.name} ({dest_b.branch_name}); {dist_km} km road corridor."
                        if via_partner and via_partner.partner_org
                        else f"Direct network coverage via {origin_b.branch_name} -> {dest_b.branch_name}; {dist_km} km road corridor."
                    ),
                }
            )

        if preference.upper() == "LOWEST_PRICE":
            options.sort(key=lambda o: (o["quoted_price_inr"], o["estimated_transit_hours"]))
        else:
            options.sort(key=lambda o: (o["estimated_transit_hours"], o["quoted_price_inr"]))

        return {
            "count": len(options),
            "preference": preference.upper(),
            "recommendations": options,
        }

    @staticmethod
    def initiate_inter_company_transfer(
        db: Session,
        actor: User,
        parcel_id: int,
        partner_org_id: int,
        to_branch_id: int,
        transfer_fee_inr: float = 120.0,
        notes: Optional[str] = None,
    ) -> InterCompanyTransfer:
        """Create an authorized inter-company transfer request only when an ACTIVE PartnerAgreement permits it."""
        _require_not_demo_branch_desk(actor)
        parcel = db.query(Parcel).filter(Parcel.id == parcel_id).first()
        if not parcel:
            raise HTTPException(status_code=404, detail="Parcel not found")

        source_org_id = parcel.current_owner_organization_id or (
            parcel.origin_branch.organization_id if parcel.origin_branch else actor.organization_id
        )
        if actor.role != UserRole.SUPER_ADMIN and actor.organization_id != source_org_id:
            raise HTTPException(status_code=403, detail="Unauthorized: parcel belongs to another company")

        ag = (
            db.query(PartnerAgreement)
            .filter(
                PartnerAgreement.source_org_id == source_org_id,
                PartnerAgreement.partner_org_id == partner_org_id,
                PartnerAgreement.status == "ACTIVE",
                PartnerAgreement.allow_last_mile_transfer == True,
            )
            .first()
        )
        if not ag:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Unauthorized inter-company transfer: no ACTIVE PartnerAgreement exists between companies.",
            )

        to_branch = (
            db.query(Branch)
            .filter(Branch.id == to_branch_id, Branch.organization_id == partner_org_id, Branch.is_active == True)
            .first()
        )
        if not to_branch:
            raise HTTPException(status_code=400, detail="Destination partner branch not found or does not belong to partner organization")

        code = f"ICT-{datetime.now().year}-{secrets.randbelow(900000) + 100000}"
        transfer = InterCompanyTransfer(
            transfer_code=code,
            parcel_id=parcel.id,
            agreement_id=ag.id,
            source_org_id=source_org_id,
            partner_org_id=partner_org_id,
            from_branch_id=parcel.current_branch_id or parcel.origin_branch_id,
            to_branch_id=to_branch.id,
            status="REQUESTED",
            transfer_fee_inr=transfer_fee_inr,
            notes=notes,
            requested_by_id=actor.id,
            is_demo=ag.is_demo,
        )
        db.add(transfer)
        db.commit()
        db.refresh(transfer)
        return transfer

    @staticmethod
    def accept_and_handover_transfer(
        db: Session,
        actor: User,
        transfer_id: int,
        action: str,
        vehicle_id: Optional[int] = None,
        driver_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Execute ACCEPTED -> DISPATCHED -> RECEIVED_BY_PARTNER with QR custody continuity & settlement creation."""
        _require_not_demo_branch_desk(actor)
        tr = db.query(InterCompanyTransfer).filter(InterCompanyTransfer.id == transfer_id).first()
        if not tr:
            raise HTTPException(status_code=404, detail="Inter-company transfer not found")
        parcel = db.query(Parcel).filter(Parcel.id == tr.parcel_id).first()
        if not parcel:
            raise HTTPException(status_code=404, detail="Parcel not found")

        clean = action.strip().upper()
        if clean == "ACCEPT":
            if actor.role != UserRole.SUPER_ADMIN and actor.organization_id != tr.partner_org_id:
                raise HTTPException(status_code=403, detail="Only receiving partner or Super Admin can accept transfer")
            if tr.status != "REQUESTED":
                raise HTTPException(status_code=409, detail=f"Transfer status '{tr.status}' cannot be accepted")
            tr.status = "ACCEPTED"
            tr.accepted_by_id = actor.id

        elif clean == "DISPATCH":
            if actor.role != UserRole.SUPER_ADMIN and actor.organization_id != tr.source_org_id:
                raise HTTPException(status_code=403, detail="Only source organization or Super Admin can dispatch transfer")
            if tr.status != "ACCEPTED":
                raise HTTPException(status_code=409, detail="Transfer must be ACCEPTED before dispatching")
            if vehicle_id:
                veh = db.query(Vehicle).filter(Vehicle.id == vehicle_id, Vehicle.is_active == True).first()
                if not veh or (veh.organization_id not in {tr.source_org_id, tr.partner_org_id}):
                    raise HTTPException(status_code=403, detail="Vehicle not authorized for transfer companies")
                if driver_id:
                    drv = db.query(User).filter(User.id == driver_id, User.is_active == True).first()
                    if not drv or drv.organization_id != veh.organization_id:
                        raise HTTPException(status_code=403, detail="Driver must belong to authorized vehicle organization")
                    validate_driver_vehicle_eligibility(drv, veh)
                tr.assigned_vehicle_id = vehicle_id
                tr.assigned_driver_id = driver_id
            tr.status = "DISPATCHED"
            db.add(
                TrackingHistory(
                    parcel_id=parcel.id,
                    from_status=parcel.delivery_status,
                    status=parcel.delivery_status,
                    source="INTER_COMPANY_DISPATCH",
                    branch_id=tr.from_branch_id,
                    employee_id=actor.id,
                    location_name=f"Handover in transit -> Partner Org #{tr.partner_org_id}",
                    remarks=f"Transfer {tr.transfer_code} dispatched to partner network.",
                )
            )

        elif clean == "RECEIVE_HANDOVER":
            if actor.role != UserRole.SUPER_ADMIN and actor.organization_id != tr.partner_org_id:
                raise HTTPException(status_code=403, detail="Only partner organization or Super Admin can receive handover")
            if tr.status != "DISPATCHED":
                raise HTTPException(status_code=409, detail="Transfer must be DISPATCHED before partner handover")

            tr.status = "RECEIVED_BY_PARTNER"
            tr.handover_qr_verified = True
            tr.received_by_id = actor.id

            # Transfer responsible company & custody continuously under single tracking_number
            parcel.current_owner_organization_id = tr.partner_org_id
            parcel.dest_branch_id = tr.to_branch_id or parcel.dest_branch_id
            parcel.current_branch_id = tr.to_branch_id
            parcel.current_custodian_id = actor.id

            to_branch = db.query(Branch).filter(Branch.id == tr.to_branch_id).first() if tr.to_branch_id else None
            db.add(
                CustodyScan(
                    parcel_id=parcel.id,
                    scanned_by_id=actor.id,
                    branch_id=tr.to_branch_id,
                    new_custodian_id=actor.id,
                    new_location=to_branch.branch_name if to_branch else f"Partner Branch #{tr.to_branch_id}",
                    employee_role=actor.role.value,
                    scan_type=ScanType.DEST_INWARD,
                    is_successful=True,
                    latitude=to_branch.latitude if to_branch else None,
                    longitude=to_branch.longitude if to_branch else None,
                    notes=f"Authorized inter-company QR handover ({tr.transfer_code}) verified.",
                )
            )
            db.add(
                TrackingHistory(
                    parcel_id=parcel.id,
                    from_status=parcel.delivery_status,
                    status=ParcelStatus.AT_DESTINATION_BRANCH if parcel.delivery_status in {ParcelStatus.IN_TRANSIT, ParcelStatus.AT_DESTINATION_HUB, ParcelStatus.AT_ORIGIN_BRANCH, ParcelStatus.PICKED_UP, ParcelStatus.BOOKED} else parcel.delivery_status,
                    source="INTER_COMPANY_HANDOVER",
                    branch_id=tr.to_branch_id,
                    employee_id=actor.id,
                    location_name=to_branch.branch_name if to_branch else "Partner Facility",
                    remarks=f"Custody transferred to partner company ({to_branch.city if to_branch else ''}) under global tracking {parcel.tracking_number}.",
                )
            )
            if parcel.delivery_status in {ParcelStatus.IN_TRANSIT, ParcelStatus.AT_DESTINATION_HUB, ParcelStatus.AT_ORIGIN_BRANCH, ParcelStatus.PICKED_UP, ParcelStatus.BOOKED}:
                parcel.delivery_status = ParcelStatus.AT_DESTINATION_BRANCH

            # Generate unique PartnerSettlement ledger row (prevents duplicate settlement via unique transfer_id)
            ag = db.query(PartnerAgreement).filter(PartnerAgreement.id == tr.agreement_id).first()
            gross = float(tr.transfer_fee_inr or 120.0)
            comm_pct = float(ag.commission_pct if ag else 15.0)
            commission = round(gross * (comm_pct / 100.0), 2)
            net = round(gross - commission, 2)
            if not db.query(PartnerSettlement).filter(PartnerSettlement.transfer_id == tr.id).first():
                db.add(
                    PartnerSettlement(
                        settlement_ref=f"STL-{datetime.now().year}-{secrets.randbelow(900000) + 100000}",
                        transfer_id=tr.id,
                        agreement_id=tr.agreement_id,
                        source_org_id=tr.source_org_id,
                        partner_org_id=tr.partner_org_id,
                        gross_amount_inr=gross,
                        commission_inr=commission,
                        net_payable_inr=net,
                        status="PENDING_APPROVAL",
                        is_demo=tr.is_demo,
                    )
                )
        else:
            raise HTTPException(status_code=400, detail="Unsupported transfer action (ACCEPT | DISPATCH | RECEIVE_HANDOVER)")

        db.commit()
        db.refresh(tr)
        return {
            "transfer_id": tr.id,
            "transfer_code": tr.transfer_code,
            "parcel_id": tr.parcel_id,
            "tracking_number": parcel.tracking_number,
            "status": tr.status,
            "current_owner_organization_id": parcel.current_owner_organization_id,
            "handover_qr_verified": tr.handover_qr_verified,
        }
