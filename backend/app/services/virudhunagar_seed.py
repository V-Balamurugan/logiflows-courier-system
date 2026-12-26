"""Deterministic, idempotent Virudhunagar district prototype seeder (isolated dev/demo only)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
import random
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import get_password_hash
from app.models.assignment import DeliveryAssignment
from app.models.auto_dispatch import DispatchPolicy
from app.models.branch import Branch
from app.models.custody import CustodyScan
from app.models.dispatch_network import AgentPresence, HubConnection, HubInventory, ServiceArea
from app.models.ecosystem import Invoice
from app.models.enums import (
    AssignmentStatus,
    AssignmentType,
    CoordinateSource,
    CoordinateVerificationStatus,
    ManifestStatus,
    OperatingStatus,
    ParcelStatus,
    PaymentStatus,
    ScanType,
    ServiceType,
    UserRole,
    VehicleStatus,
    VehicleType,
)
from app.models.finance import (
    CODCollection,
    CashRemittance,
    InvoiceLineItem,
    Payment,
    TariffPolicy,
    TariffVersion,
    TaxConfiguration,
)
from app.models.linehaul import LinehaulManifest, LinehaulManifestItem
from app.models.logistics_company import LogisticsCompany
from app.models.organization import Organization
from app.models.parcel import Parcel
from app.models.proof_of_delivery import ProofOfDelivery
from app.models.region import (
    BranchServiceArea,
    GeoDistrict,
    GeoLocality,
    OrganizationServiceRegion,
    ServiceZone,
)
from app.models.customer_ops import (
    CustomerAddress,
    CustomerFeedback,
    ReturnRequest,
    SupportTicket,
    SupportTicketMessage,
)
from app.models.operations_extended import (
    EmployeeAttendance,
    EmployeeLeaveRequest,
    EmployeeShift,
    IncidentClaim,
    RescheduleRequest,
    SLAPolicy,
    SLAViolation,
    ShipmentIncident,
    VehicleMaintenanceRecord,
    WarehouseStorageLocation,
    WeightDiscrepancy,
)
from app.models.tracking import TrackingHistory
from app.models.user import CustomerProfile, User
from app.models.vehicle import Vehicle
from app.services.finance.ledger_service import LedgerService
from app.services.geography_service import point_in_district_boundary
from app.services.pricing_service import PricingEngine
from app.services.regional_service import (
    RegionalActivationService,
    _load_virudhunagar_localities_file,
)
from app.services.routing.local import haversine_km
from app.utils.qr_security import generate_secure_qr_code


PROTOTYPE_COMPANIES: Tuple[Dict[str, Any], ...] = (
    {
        "code": "LF-EXP",
        "name": "LogiFlows Express",
        "cin": "U64120TN2026PTC900001",
        "gstin": "33LFEXP1001A1Z5",
        "email": "express-ops@vnr-demo.logiflows.example",
        "phone": "+91-4562-200101",
        "address": "14 Madurai Main Road, Virudhunagar, TN 626001",
        "hub": ("EXP-VNR-HUB", "LogiFlows Express Virudhunagar Hub", "Virudhunagar", "626001"),
        "branches": (
            ("EXP-SVK-BR01", "LogiFlows Express Sivakasi Branch", "Sivakasi", "626123"),
            ("EXP-STR-BR01", "LogiFlows Express Sattur Branch", "Sattur", "626203"),
            ("EXP-APK-BR01", "LogiFlows Express Aruppukkottai Branch", "Aruppukkottai", "626101"),
        ),
        "base_charge": Decimal("45.00"),
        "per_kg": Decimal("18.00"),
        "per_km": Decimal("2.25"),
    },
    {
        "code": "LF-RPD",
        "name": "LogiFlows Rapid",
        "cin": "U64120TN2026PTC900002",
        "gstin": "33LFRPD2002B1Z8",
        "email": "rapid-ops@vnr-demo.logiflows.example",
        "phone": "+91-4562-200201",
        "address": "82 Tenkasi Highway, Rajapalayam, TN 626117",
        "hub": ("RPD-VNR-HUB", "LogiFlows Rapid Virudhunagar Hub", "Virudhunagar", "626001"),
        "branches": (
            ("RPD-RJP-BR01", "LogiFlows Rapid Rajapalayam Branch", "Rajapalayam", "626117"),
            ("RPD-SRP-BR01", "LogiFlows Rapid Srivilliputhur Branch", "Srivilliputhur", "626125"),
            ("RPD-WTP-BR01", "LogiFlows Rapid Watrap Branch", "Watrap", "626132"),
        ),
        "base_charge": Decimal("50.00"),
        "per_kg": Decimal("20.00"),
        "per_km": Decimal("2.50"),
    },
    {
        "code": "LF-CNT",
        "name": "LogiFlows Connect",
        "cin": "U64120TN2026PTC900003",
        "gstin": "33LFCNT3003C1Z2",
        "email": "connect-ops@vnr-demo.logiflows.example",
        "phone": "+91-4562-200301",
        "address": "29 Collectorate Ring Road, Virudhunagar, TN 626001",
        "hub": ("CNT-VNR-HUB", "LogiFlows Connect Virudhunagar Hub", "Virudhunagar", "626001"),
        "branches": (
            ("CNT-KPT-BR01", "LogiFlows Connect Kariapatti Branch", "Kariapatti", "626106"),
            ("CNT-TCL-BR01", "LogiFlows Connect Tiruchuli Branch", "Tiruchuli", "626129"),
            ("CNT-VBK-BR01", "LogiFlows Connect Vembakottai Branch", "Vembakottai", "626128"),
        ),
        "base_charge": Decimal("40.00"),
        "per_kg": Decimal("16.50"),
        "per_km": Decimal("2.00"),
    },
)

FIRST_NAMES_EN = [
    "Karthik", "Murugan", "Selvam", "Priya", "Divya", "Suresh", "Ramesh", "Kavitha",
    "Arun", "Anitha", "Vignesh", "Deepa", "Bala", "Meenakshi", "Senthil", "Lakshmi",
    "Prakash", "Nithya", "Saravanan", "Revathi", "Ganesan", "Gayathri", "Manikandan", "Radhika",
]
LAST_NAMES = ["Rajan", "Sundaram", "Pandian", "Subramanian", "Natarajan", "Perumal", "Kumar", "Velu"]


def _small_offset(rng: random.Random, lat: float, lng: float, max_deg: float = 0.008) -> Tuple[float, float]:
    """Perturb coordinates slightly while keeping verified Virudhunagar polygon membership."""
    for _ in range(12):
        clat = round(lat + rng.uniform(-max_deg, max_deg), 6)
        clng = round(lng + rng.uniform(-max_deg, max_deg), 6)
        if point_in_district_boundary(clat, clng, "VIRUDHUNAGAR"):
            return clat, clng
    return lat, lng


class VirudhunagarPrototypeSeeder:
    """Builds the complete isolated Virudhunagar district prototype dataset safely and idempotently."""

    @staticmethod
    def ensure_environment_safe() -> None:
        if (settings.ENVIRONMENT or "").strip().lower() == "production":
            raise RuntimeError(
                "REFUSED: 'seed-region --profile virudhunagar_prototype' cannot execute in ENVIRONMENT=production."
            )

    @staticmethod
    def validate_only(db: Session) -> Dict[str, Any]:
        locs = _load_virudhunagar_localities_file()
        all_ok = all(point_in_district_boundary(float(l["lat"]), float(l["lng"]), "VIRUDHUNAGAR", db=db) for l in locs)
        return {
            "profile": "virudhunagar_prototype",
            "localities_count": len(locs),
            "all_localities_inside_polygon": all_ok,
            "companies_planned": len(PROTOTYPE_COMPANIES),
            "facilities_planned": 12,
            "employees_planned": 60,
            "vehicles_planned": 36,
            "customers_planned": 50,
            "shipments_planned": 150,
            "status": "READY" if (len(locs) == 11 and all_ok) else "INVALID_GEODATA",
        }

    @staticmethod
    def seed(
        db: Session,
        *,
        profile: str = "virudhunagar_prototype",
        seed_value: int = 1812026,
        parcel_count: int = 150,
        customer_count: int = 50,
        dry_run: bool = False,
        train_ml: bool = True,
    ) -> Dict[str, Any]:
        VirudhunagarPrototypeSeeder.ensure_environment_safe()
        if profile != "virudhunagar_prototype":
            raise ValueError(f"Unsupported prototype profile '{profile}'; expected 'virudhunagar_prototype'.")
        if dry_run:
            return VirudhunagarPrototypeSeeder.validate_only(db)

        rng = random.Random(seed_value)
        now = datetime.now(timezone.utc)
        demo_pw_hash = get_password_hash("Logi@123", rounds=10)

        # 1. Master Geography + VIRUDHUNAGAR-only RegionActivationPolicy (Manual-First!)
        geo_summary = RegionalActivationService.ensure_master_geography(
            db, activate_districts=["VIRUDHUNAGAR"], include_inactive_tn=True
        )
        RegionalActivationService.ensure_policy(
            db,
            deployment_profile="virudhunagar_prototype",
            active_districts=["VIRUDHUNAGAR"],
            allow_inter_district=False,
            enforcement_enabled=True,
        )
        vnr_district = db.query(GeoDistrict).filter(GeoDistrict.code == "VIRUDHUNAGAR").first()
        zone_by_code = {z.code: z for z in db.query(ServiceZone).filter(ServiceZone.district_id == vnr_district.id).all()}
        loc_list = _load_virudhunagar_localities_file()
        loc_by_name = {l["name"]: l for l in loc_list}

        # Ensure Super Admin
        superadmin = db.query(User).filter(User.email == settings.FIRST_SUPERADMIN_EMAIL).first()
        if not superadmin:
            superadmin = User(
                email=settings.FIRST_SUPERADMIN_EMAIL,
                hashed_password=demo_pw_hash,
                full_name="LogiFlows Platform Super Admin",
                phone="+91-4562-200000",
                role=UserRole.SUPER_ADMIN,
                employee_code="LF-SA-001",
                designation="Platform Super Administrator",
                department="Platform Governance",
                is_active=True,
                email_verified=True,
                is_demo=True,
                source_type="PROTOTYPE_DEMO_USER",
            )
            db.add(superadmin)
            db.flush()

        # 2. Companies, Facilities (3 Hubs + 9 Branches), Employees (60), Vehicles (36)
        org_records: List[Dict[str, Any]] = []
        created_facilities = 0
        created_employees = 0
        created_vehicles = 0

        for org_idx, cdef in enumerate(PROTOTYPE_COMPANIES):
            # Operational demo courier Organization (kept separate from 2,238 TN MCA LogisticsCompany directory)
            org = db.query(Organization).filter(Organization.code == cdef["code"]).first()
            if not org:
                org = Organization(
                    name=cdef["name"],
                    code=cdef["code"],
                    company_cin=None,
                    contact_email=cdef["email"],
                    contact_phone=cdef["phone"],
                    address=cdef["address"],
                    is_active=True,
                    source_type="PROTOTYPE_DEMO_COMPANY",
                    source_reference="Phase 18.1 Virudhunagar Prototype",
                    verification_status="VERIFIED",
                    onboarding_status="ACTIVE",
                    representative_name=f"{FIRST_NAMES_EN[org_idx]} {LAST_NAMES[org_idx]}",
                    representative_verified=True,
                    serviceable_districts="Virudhunagar",
                    supported_service_types="STANDARD,EXPRESS,SAME_DAY",
                    is_demo=True,
                )
                db.add(org)
                db.flush()

            # Authorize company exclusively for VIRUDHUNAGAR district in OrganizationServiceRegion
            osr = (
                db.query(OrganizationServiceRegion)
                .filter(
                    OrganizationServiceRegion.organization_id == org.id,
                    OrganizationServiceRegion.district_id == vnr_district.id,
                )
                .first()
            )
            if not osr:
                db.add(
                    OrganizationServiceRegion(
                        organization_id=org.id,
                        district_id=vnr_district.id,
                        is_active=True,
                        allow_pickup=True,
                        allow_delivery=True,
                        effective_from=now,
                        is_demo=True,
                    )
                )

            # DispatchPolicy (Manual default!)
            dpol = db.query(DispatchPolicy).filter(DispatchPolicy.organization_id == org.id).first()
            if not dpol:
                db.add(
                    DispatchPolicy(
                        organization_id=org.id,
                        auto_dispatch_enabled=False,
                        initial_radius_meters=1000,
                        max_radius_meters=5000,
                        radius_steps_meters="1000,2000,3000,5000",
                        offer_batch_size=5,
                        offer_timeout_seconds=15,
                        max_dispatch_duration_seconds=900,
                        eta_weight=0.40,
                        workload_weight=0.30,
                        idle_weight=0.20,
                        fairness_weight=0.10,
                    )
                )

            # Tax, Tariff & Ledger setup (Phase 18)
            LedgerService.ensure_org_accounts(db, org.id)
            tax_cfg = db.query(TaxConfiguration).filter(TaxConfiguration.organization_id == org.id, TaxConfiguration.is_active == True).first()
            if not tax_cfg:
                db.add(
                    TaxConfiguration(
                        organization_id=org.id,
                        gst_registered=True,
                        legal_entity_name=f"{cdef['name']} Pvt Ltd (Demo)",
                        legal_entity_address=cdef["address"],
                        seller_gstin=cdef["gstin"],
                        place_of_supply_state="Tamil Nadu",
                        hsn_sac_code="996812",
                        cgst_rate_pct=Decimal("9.00"),
                        sgst_rate_pct=Decimal("9.00"),
                        igst_rate_pct=Decimal("18.00"),
                        default_tax_rate_pct=Decimal("18.00"),
                        effective_from=now - timedelta(days=30),
                        is_active=True,
                        is_demo=True,
                        created_at=now,
                    )
                )

            tariff_versions_map: Dict[str, TariffVersion] = {}
            for svc_type in (ServiceType.STANDARD, ServiceType.EXPRESS, ServiceType.SAME_DAY):
                tcode = f"{cdef['code']}-{svc_type.value}-VNR"
                tp = db.query(TariffPolicy).filter(TariffPolicy.organization_id == org.id, TariffPolicy.code == tcode).first()
                mult = Decimal("1.00") if svc_type == ServiceType.STANDARD else (Decimal("1.35") if svc_type == ServiceType.EXPRESS else Decimal("1.65"))
                if not tp:
                    tp = TariffPolicy(
                        organization_id=org.id,
                        code=tcode,
                        name=f"{cdef['name']} {svc_type.value.title()} Demo Tariff",
                        service_type=svc_type.value,
                        currency="INR",
                        is_active=True,
                        is_demo=True,
                        created_at=now,
                        updated_at=now,
                    )
                    db.add(tp)
                    db.flush()
                    tv = TariffVersion(
                        tariff_policy_id=tp.id,
                        version_number=1,
                        base_charge=(cdef["base_charge"] * mult).quantize(Decimal("0.01")),
                        minimum_charge=Decimal("50.00"),
                        per_kg_rate=(cdef["per_kg"] * mult).quantize(Decimal("0.01")),
                        per_km_rate=cdef["per_km"],
                        volumetric_divisor=5000,
                        express_surcharge=Decimal("30.00") if svc_type != ServiceType.STANDARD else Decimal("0.00"),
                        fragile_surcharge=Decimal("25.00"),
                        cod_fee_flat=Decimal("30.00"),
                        cod_fee_pct=Decimal("1.50"),
                        effective_from=now - timedelta(days=30),
                        is_active=True,
                        notes="Phase 18.1 Virudhunagar Demonstration Tariff",
                        created_at=now,
                    )
                    db.add(tv)
                    db.flush()
                else:
                    tv = db.query(TariffVersion).filter(TariffVersion.tariff_policy_id == tp.id, TariffVersion.is_active == True).first()
                tariff_versions_map[svc_type.value] = tv

            # Facilities: 1 Hub + 3 Branches per company
            h_code, h_name, h_city, h_pin = cdef["hub"]
            h_loc = loc_by_name[h_city]
            h_lat, h_lng = _small_offset(rng, h_loc["lat"], h_loc["lng"], 0.004)
            hub = db.query(Branch).filter(Branch.branch_code == h_code).first()
            if not hub:
                hub = Branch(
                    organization_id=org.id,
                    branch_code=h_code,
                    branch_name=h_name,
                    is_hub=True,
                    hub_type="DISTRICT_SORTING_HUB",
                    facility_type="HUB",
                    district_id=vnr_district.id,
                    service_zone_id=zone_by_code[h_loc["zone_code"]].id,
                    handling_capacity_kg=12000.0,
                    sorting_capacity_per_hr=600.0,
                    operating_hours="06:00-23:00",
                    serviceable_pincodes="626001,626002,626003,626106",
                    address=f"Central Hub Campus, {h_city}, Virudhunagar, TN",
                    pincode=h_pin,
                    city=h_city,
                    district="Virudhunagar",
                    state="Tamil Nadu",
                    country="India",
                    contact_email=f"{h_code.lower()}@vnr-demo.logiflows.example",
                    contact_phone=f"+91-4562-210{org_idx}00",
                    latitude=h_lat,
                    longitude=h_lng,
                    operating_status=OperatingStatus.ACTIVE,
                    is_active=True,
                    source_type="PROTOTYPE_DEMO_FACILITY",
                    is_demo=True,
                )
                db.add(hub)
                db.flush()
                created_facilities += 1

            org_branches: List[Branch] = [hub]
            for b_idx, (b_code, b_name, b_city, b_pin) in enumerate(cdef["branches"]):
                bloc = loc_by_name[b_city]
                blat, blng = _small_offset(rng, bloc["lat"], bloc["lng"], 0.003)
                br = db.query(Branch).filter(Branch.branch_code == b_code).first()
                if not br:
                    br = Branch(
                        organization_id=org.id,
                        branch_code=b_code,
                        branch_name=b_name,
                        is_hub=False,
                        facility_type="BRANCH",
                        parent_hub_id=hub.id,
                        district_id=vnr_district.id,
                        service_zone_id=zone_by_code[bloc["zone_code"]].id,
                        handling_capacity_kg=4000.0,
                        sorting_capacity_per_hr=200.0,
                        operating_hours="08:00-21:00",
                        serviceable_pincodes=f"{b_pin},626607" if b_city == "Tiruchuli" else b_pin,
                        address=f"Main Bazaar Road, {b_city}, Virudhunagar, TN",
                        pincode=b_pin,
                        city=b_city,
                        district="Virudhunagar",
                        state="Tamil Nadu",
                        country="India",
                        contact_email=f"{b_code.lower()}@vnr-demo.logiflows.example",
                        contact_phone=f"+91-4562-220{org_idx}{b_idx}0",
                        latitude=blat,
                        longitude=blng,
                        operating_status=OperatingStatus.ACTIVE,
                        is_active=True,
                        source_type="PROTOTYPE_DEMO_FACILITY",
                        is_demo=True,
                    )
                    db.add(br)
                    db.flush()
                    created_facilities += 1
                org_branches.append(br)

                bsa = db.query(BranchServiceArea).filter(
                    BranchServiceArea.branch_id == br.id, BranchServiceArea.locality_name == b_city
                ).first()
                if not bsa:
                    db.add(
                        BranchServiceArea(
                            branch_id=br.id,
                            district_id=vnr_district.id,
                            service_zone_id=zone_by_code[bloc["zone_code"]].id,
                            locality_name=b_city,
                            postal_code=b_pin,
                            coverage_radius_km=16.0,
                            is_primary_for_locality=True,
                            is_active=True,
                        )
                    )

            # Ensure ServiceArea for Virudhunagar district only
            sa = db.query(ServiceArea).filter(ServiceArea.organization_id == org.id, ServiceArea.district == "Virudhunagar").first()
            if not sa:
                db.add(
                    ServiceArea(
                        organization_id=org.id,
                        district="Virudhunagar",
                        city="Virudhunagar",
                        pincode="626001",
                        primary_hub_id=hub.id,
                        fallback_hub_id=hub.id,
                        is_serviceable=True,
                        service_radius_km=55.0,
                    )
                )

            # Employees (20 per company = 60 total)
            # 1 Org Admin, 4 Branch Managers, 3 Sorting/Ops, 8 Delivery Agents, 2 Linehaul Drivers, 1 Finance Officer, 1 Dispatch Coord
            role_specs: List[Tuple[str, UserRole, str, str, int]] = [
                ("admin", UserRole.ORG_ADMIN, "ORG_ADMIN", "Courier Company Administrator", 0),
                ("bm1", UserRole.BRANCH_MANAGER, "BRANCH_MANAGER", "Hub Branch Manager", 0),
                ("bm2", UserRole.BRANCH_MANAGER, "BRANCH_MANAGER", "Branch Manager", 1),
                ("bm3", UserRole.BRANCH_MANAGER, "BRANCH_MANAGER", "Branch Manager", 2),
                ("bm4", UserRole.BRANCH_MANAGER, "BRANCH_MANAGER", "Branch Manager", 3),
                ("ops1", UserRole.BRANCH_MANAGER, "OPERATIONS_SORTING", "Hub Sorting Supervisor", 0),
                ("ops2", UserRole.BRANCH_MANAGER, "OPERATIONS_SORTING", "Parcel Sorting Officer", 1),
                ("ops3", UserRole.BRANCH_MANAGER, "OPERATIONS_SORTING", "Inward Receiving Officer", 2),
                ("fin1", UserRole.ORG_ADMIN, "FINANCE_OFFICER", "Finance & COD Settlement Officer", 0),
                ("dsp1", UserRole.BRANCH_MANAGER, "DISPATCH_COORDINATOR", "Regional Dispatch Coordinator", 0),
            ]
            for a_i in range(8):
                role_specs.append(
                    (f"agent{a_i+1}", UserRole.DELIVERY_AGENT, "PICKUP_DELIVERY_AGENT", "Pickup & Delivery Agent", a_i % len(org_branches))
                )
            for d_i in range(2):
                role_specs.append(
                    (f"driver{d_i+1}", UserRole.DELIVERY_AGENT, "LINEHAUL_DRIVER", "Inter-Branch Linehaul Driver", 0)
                )

            org_agents: List[User] = []
            org_drivers: List[User] = []
            org_managers: List[User] = []
            org_admin_user: Optional[User] = None
            for e_idx, (suffix, urole, erole_type, desig, br_slot) in enumerate(role_specs):
                email = f"{cdef['code'].lower()}.{suffix}@vnr-demo.logiflows.example"
                usr = db.query(User).filter(User.email == email).first()
                branch_ref = org_branches[br_slot]
                if not usr:
                    fname = FIRST_NAMES_EN[(org_idx * 20 + e_idx) % len(FIRST_NAMES_EN)]
                    lname = LAST_NAMES[(org_idx + e_idx) % len(LAST_NAMES)]
                    usr = User(
                        organization_id=org.id,
                        branch_id=branch_ref.id,
                        employee_code=f"{cdef['code']}-EMP-{e_idx+1:03d}",
                        designation=desig,
                        employee_role_type=erole_type,
                        department="Finance" if erole_type == "FINANCE_OFFICER" else ("Transport" if erole_type == "LINEHAUL_DRIVER" else "Logistics Operations"),
                        availability_status="AVAILABLE",
                        email=email,
                        hashed_password=demo_pw_hash,
                        full_name=f"{fname} {lname}",
                        phone=f"+91-9842{org_idx}{e_idx:02d}{seed_value % 1000:03d}"[:14],
                        role=urole,
                        is_active=True,
                        email_verified=True,
                        licensed_vehicle_types="MOTORCYCLE,VAN" if erole_type == "PICKUP_DELIVERY_AGENT" else ("LIGHT_COMMERCIAL,MEDIUM_TRUCK" if erole_type == "LINEHAUL_DRIVER" else None),
                        shift_start="08:00:00",
                        shift_end="20:00:00",
                        preferred_language="ta" if e_idx % 2 == 1 else "en",
                        source_type="PROTOTYPE_DEMO_EMPLOYEE",
                        is_demo=True,
                    )
                    db.add(usr)
                    db.flush()
                    created_employees += 1
                if suffix == "bm1":
                    branch_ref.manager_id = usr.id
                elif suffix in {"bm2", "bm3", "bm4"}:
                    branch_ref.manager_id = usr.id
                if suffix == "admin":
                    org_admin_user = usr
                elif urole == UserRole.BRANCH_MANAGER:
                    org_managers.append(usr)
                if erole_type == "PICKUP_DELIVERY_AGENT":
                    org_agents.append(usr)
                elif erole_type == "LINEHAUL_DRIVER":
                    org_drivers.append(usr)

            # Vehicles (12 per company = 36 total): 6 motorcycles, 3 vans, 2 LCV, 1 medium truck
            veh_specs = (
                [VehicleType.MOTORCYCLE] * 6
                + [VehicleType.VAN] * 3
                + [VehicleType.LIGHT_COMMERCIAL] * 2
                + [VehicleType.MEDIUM_TRUCK] * 1
            )
            org_vehicles: List[Vehicle] = []
            for v_idx, vtype in enumerate(veh_specs):
                vnum = f"TN-67-LF-{org_idx+1}{v_idx+1:03d}"
                veh = db.query(Vehicle).filter(Vehicle.vehicle_number == vnum).first()
                br_ref = org_branches[v_idx % len(org_branches)]
                driver_pool = org_drivers if vtype in {VehicleType.LIGHT_COMMERCIAL, VehicleType.MEDIUM_TRUCK} else org_agents
                assigned_u = driver_pool[v_idx % len(driver_pool)] if driver_pool else None
                if not veh:
                    max_kg = {
                        VehicleType.MOTORCYCLE: 40.0,
                        VehicleType.VAN: 650.0,
                        VehicleType.LIGHT_COMMERCIAL: 1800.0,
                        VehicleType.MEDIUM_TRUCK: 5000.0,
                    }[vtype]
                    veh = Vehicle(
                        organization_id=org.id,
                        branch_id=br_ref.id,
                        vehicle_number=vnum,
                        vehicle_code=f"{cdef['code']}-VEH-{v_idx+1:02d}",
                        vehicle_type=vtype,
                        model=f"{vtype.value.replace('_', ' ').title()} Fleet Unit",
                        max_weight_kg=max_kg,
                        max_volume_cbm=1.0 if vtype == VehicleType.MOTORCYCLE else 8.0,
                        fuel_type="PETROL" if vtype == VehicleType.MOTORCYCLE else "DIESEL",
                        mileage_kmpl=45.0 if vtype == VehicleType.MOTORCYCLE else 14.0,
                        status=VehicleStatus.AVAILABLE,
                        assigned_employee_id=assigned_u.id if assigned_u else None,
                        current_latitude=br_ref.latitude,
                        current_longitude=br_ref.longitude,
                        last_telemetry_at=now,
                        is_active=True,
                        source_type="PROTOTYPE_DEMO_VEHICLE",
                        is_demo=True,
                    )
                    db.add(veh)
                    db.flush()
                    created_vehicles += 1
                org_vehicles.append(veh)

            # Register live AgentPresence inside Virudhunagar polygon for field agents
            for ag_i, ag in enumerate(org_agents):
                pres = db.query(AgentPresence).filter(AgentPresence.user_id == ag.id).first()
                br_ref = db.query(Branch).filter(Branch.id == ag.branch_id).first() or hub
                alat, alng = _small_offset(rng, float(br_ref.latitude), float(br_ref.longitude), 0.005)
                if not pres:
                    db.add(
                        AgentPresence(
                            organization_id=org.id,
                            user_id=ag.id,
                            branch_id=br_ref.id,
                            vehicle_id=org_vehicles[ag_i % 9].id,
                            is_online=True,
                            is_available=True,
                            availability_state="AVAILABLE",
                            shift_active=True,
                            current_latitude=alat,
                            current_longitude=alng,
                            gps_accuracy_m=10.0,
                            device_recorded_at=now,
                            server_received_at=now,
                            last_heartbeat_at=now,
                            available_since_at=now - timedelta(minutes=20 + ag_i * 5),
                            location_source="DEMO_PROTOTYPE_GPS",
                            last_gps_at=now,
                            active_task_count=0,
                            max_concurrent_tasks=3,
                        )
                    )

            org_records.append(
                {
                    "org": org,
                    "hub": hub,
                    "branches": org_branches,
                    "admin": org_admin_user,
                    "managers": org_managers,
                    "agents": org_agents,
                    "drivers": org_drivers,
                    "vehicles": org_vehicles,
                    "tariffs": tariff_versions_map,
                }
            )

        # 3. 50 Virudhunagar Customer Accounts
        customers: List[User] = []
        for c_i in range(customer_count):
            c_email = f"vnr.customer{c_i+1:02d}@customer-demo.logiflows.example"
            cust = db.query(User).filter(User.email == c_email).first()
            loc_entry = loc_list[c_i % len(loc_list)]
            if not cust:
                fname = FIRST_NAMES_EN[c_i % len(FIRST_NAMES_EN)]
                lname = LAST_NAMES[(c_i * 3) % len(LAST_NAMES)]
                cust = User(
                    email=c_email,
                    hashed_password=demo_pw_hash,
                    full_name=f"{fname} {lname}",
                    phone=f"+91-90000{c_i+1:05d}",
                    role=UserRole.CUSTOMER,
                    preferred_language="ta" if c_i % 3 == 0 else "en",
                    is_active=True,
                    email_verified=True,
                    source_type="PROTOTYPE_DEMO_CUSTOMER",
                    is_demo=True,
                )
                db.add(cust)
                db.flush()
                db.add(
                    CustomerProfile(
                        user_id=cust.id,
                        company_name=f"{loc_entry['name']} Traders (Demo)" if c_i % 4 == 0 else None,
                        default_pickup_address=f"{10 + c_i} Gandhi Nagar, {loc_entry['name']}, Virudhunagar",
                        default_delivery_address=f"{50 + c_i} Main Bazaar, {loc_list[(c_i + 3) % len(loc_list)]['name']}, Virudhunagar",
                    )
                )
            customers.append(cust)

        # 4. 150 Consistent Shipments inside Virudhunagar district
        existing_vnr_parcels = (
            db.query(Parcel).filter(Parcel.tracking_number.like("LF-VNR-%")).count()
        )
        parcels_created = 0
        if existing_vnr_parcels < parcel_count:
            raw_buckets: List[ParcelStatus] = (
                [ParcelStatus.BOOKED] * 18
                + [ParcelStatus.PICKUP_SCHEDULED] * 24
                + [ParcelStatus.PICKED_UP] * 14
                + [ParcelStatus.AT_ORIGIN_BRANCH] * 8
                + [ParcelStatus.SORTED] * 7
                + [ParcelStatus.IN_TRANSIT] * 14
                + [ParcelStatus.AT_DESTINATION_BRANCH] * 14
                + [ParcelStatus.OUT_FOR_DELIVERY] * 9
                + [ParcelStatus.DELIVERED] * 20
                + [ParcelStatus.DELIVERY_FAILED] * 6
                + [ParcelStatus.RETURN_TO_ORIGIN] * 4
                + [ParcelStatus.RETURNED_TO_SENDER] * 4
                + [ParcelStatus.ON_HOLD] * 4
                + [ParcelStatus.CANCELLED] * 4
            )
            # Interleave deterministic order so smaller parcel_count runs still cover all stages incl. DELIVERED + COD
            step_stride = max(1, len(raw_buckets) // 10)
            status_buckets: List[ParcelStatus] = []
            for offset in range(step_stride):
                status_buckets.extend(raw_buckets[offset::step_stride])
            while len(status_buckets) < parcel_count:
                status_buckets.append(ParcelStatus.DELIVERED)

            for p_i in range(existing_vnr_parcels, parcel_count):
                tnum = f"LF-VNR-2026-{p_i+1001:05d}"
                if db.query(Parcel.id).filter(Parcel.tracking_number == tnum).first():
                    continue
                target_status = status_buckets[p_i % len(status_buckets)]
                orec = org_records[p_i % len(org_records)]
                org = orec["org"]
                branches_pool = orec["branches"]
                orig_br = branches_pool[p_i % len(branches_pool)]
                dest_br = branches_pool[(p_i + 1 + (p_i % 2)) % len(branches_pool)]
                sender_user = customers[p_i % len(customers)]
                recv_user = customers[(p_i + 7) % len(customers)]

                s_loc = loc_by_name.get(orig_br.city, loc_list[p_i % len(loc_list)])
                r_loc = loc_by_name.get(dest_br.city, loc_list[(p_i + 4) % len(loc_list)])
                s_lat, s_lng = _small_offset(rng, s_loc["lat"], s_loc["lng"], 0.006)
                r_lat, r_lng = _small_offset(rng, r_loc["lat"], r_loc["lng"], 0.006)

                wt = round(rng.uniform(0.5, 18.0), 2)
                svc = [ServiceType.STANDARD, ServiceType.EXPRESS, ServiceType.SAME_DAY][p_i % 3]
                quote = PricingEngine.calculate_quote(wt, 25.0, 20.0, 15.0, svc)
                is_cod = (p_i % 5 == 0)
                cod_amt = Decimal(str(round(rng.uniform(450.0, 3200.0), 2))) if is_cod else Decimal("0.00")
                pay_pref = "COD" if is_cod else ("UPI" if p_i % 2 == 0 else "ONLINE")
                is_delivered = target_status == ParcelStatus.DELIVERED
                pay_status = PaymentStatus.PAID if (is_delivered or (not is_cod and p_i % 3 != 0)) else PaymentStatus.PENDING

                _, qr_payload = generate_secure_qr_code(tnum)
                booked_at = now - timedelta(hours=(parcel_count - p_i) + 4)
                tv = orec["tariffs"][svc.value]

                parcel = Parcel(
                    tracking_number=tnum,
                    customer_id=sender_user.id,
                    origin_branch_id=orig_br.id,
                    dest_branch_id=dest_br.id,
                    origin_hub_id=orec["hub"].id,
                    dest_hub_id=orec["hub"].id,
                    booking_organization_id=org.id,
                    current_owner_organization_id=org.id,
                    sender_name=sender_user.full_name,
                    sender_phone=sender_user.phone or "+91-9000010001",
                    sender_email=sender_user.email,
                    sender_address=f"{12 + (p_i % 80)} South Car Street, {orig_br.city}, Virudhunagar",
                    sender_city=orig_br.city,
                    sender_state="Tamil Nadu",
                    sender_pincode=orig_br.pincode,
                    sender_district="Virudhunagar",
                    receiver_name=recv_user.full_name,
                    receiver_phone=recv_user.phone or "+91-9000010002",
                    receiver_email=recv_user.email,
                    receiver_address=f"{34 + (p_i % 70)} Temple View Road, {dest_br.city}, Virudhunagar",
                    receiver_city=dest_br.city,
                    receiver_state="Tamil Nadu",
                    receiver_pincode=dest_br.pincode,
                    receiver_district="Virudhunagar",
                    origin_latitude=s_lat,
                    origin_longitude=s_lng,
                    dest_latitude=r_lat,
                    dest_longitude=r_lng,
                    origin_coordinate_source=CoordinateSource.VERIFIED_GEOCODING,
                    origin_confidence=0.95,
                    origin_verification_status=CoordinateVerificationStatus.VERIFIED,
                    dest_coordinate_source=CoordinateSource.VERIFIED_GEOCODING,
                    dest_confidence=0.95,
                    dest_verification_status=CoordinateVerificationStatus.VERIFIED,
                    weight_kg=wt,
                    length_cm=25.0,
                    width_cm=20.0,
                    height_cm=15.0,
                    volumetric_weight_kg=quote.volumetric_weight_kg,
                    service_type=svc,
                    base_charge=quote.base_charge,
                    weight_charge=quote.weight_charge,
                    service_charge=quote.service_charge,
                    tax_amount=quote.tax_amount,
                    cgst_amount=Decimal(str(round(quote.tax_amount / 2.0, 2))),
                    sgst_amount=Decimal(str(round(quote.tax_amount - round(quote.tax_amount / 2.0, 2), 2))),
                    igst_amount=Decimal("0.00"),
                    total_charge=quote.total_charge,
                    tariff_version_id=tv.id if tv else None,
                    payment_status=pay_status,
                    payment_method=pay_pref,
                    payment_method_preference=pay_pref,
                    is_cod=is_cod,
                    cod_amount=cod_amt,
                    paid_at=now if pay_status == PaymentStatus.PAID else None,
                    delivery_status=target_status,
                    current_location=f"{dest_br.city} Branch" if target_status in {ParcelStatus.AT_DESTINATION_BRANCH, ParcelStatus.OUT_FOR_DELIVERY, ParcelStatus.DELIVERED} else f"{orig_br.city}, Virudhunagar",
                    current_branch_id=dest_br.id if target_status == ParcelStatus.AT_DESTINATION_BRANCH else orig_br.id,
                    parcel_category=["GENERAL", "ELECTRONICS", "DOCUMENTS", "APPAREL"][p_i % 4],
                    location_confirmed=True,
                    review_status="PENDING_REVIEW" if target_status == ParcelStatus.BOOKED else "APPROVED",
                    shipment_plan_confirmed=target_status != ParcelStatus.BOOKED,
                    qr_code_data=qr_payload,
                    booking_date=booked_at,
                    expected_delivery_date=booked_at + timedelta(days=quote.estimated_delivery_days),
                    actual_delivery_date=(booked_at + timedelta(hours=14)) if is_delivered else None,
                    source_type="PROTOTYPE_DEMO_PARCEL",
                    is_demo=True,
                )
                db.add(parcel)
                db.flush()

                # Tracking entry
                db.add(
                    TrackingHistory(
                        parcel_id=parcel.id,
                        status=target_status,
                        branch_id=orig_br.id,
                        employee_id=orec["agents"][p_i % len(orec["agents"])].id,
                        location_name=parcel.current_location or orig_br.city,
                        latitude=s_lat,
                        longitude=s_lng,
                        remarks=f"Prototype parcel state: {target_status.value}",
                        created_at=booked_at,
                    )
                )

                # Agent assignment for active pickup / delivery stages
                ag = orec["agents"][p_i % len(orec["agents"])]
                veh = orec["vehicles"][1 + (p_i % 8)] if len(orec["vehicles"]) >= 9 else orec["vehicles"][p_i % len(orec["vehicles"])]
                if target_status in {ParcelStatus.PICKUP_SCHEDULED, ParcelStatus.PICKED_UP, ParcelStatus.OUT_FOR_DELIVERY, ParcelStatus.DELIVERED}:
                    atype = AssignmentType.LAST_MILE if target_status in {ParcelStatus.OUT_FOR_DELIVERY, ParcelStatus.DELIVERED} else AssignmentType.PICKUP
                    astatus = AssignmentStatus.COMPLETED if target_status in {ParcelStatus.PICKED_UP, ParcelStatus.DELIVERED} else AssignmentStatus.ASSIGNED
                    db.add(
                        DeliveryAssignment(
                            parcel_id=parcel.id,
                            employee_id=ag.id,
                            vehicle_id=veh.id,
                            assignment_type=atype,
                            status=astatus,
                            assigned_at=booked_at + timedelta(minutes=30),
                            completed_at=(booked_at + timedelta(hours=2)) if astatus == AssignmentStatus.COMPLETED else None,
                            notes=f"{org.name} — {ag.full_name} ({ag.employee_code})",
                        )
                    )

                # QR Custody scans for post-pickup stages
                if target_status not in {ParcelStatus.BOOKED, ParcelStatus.PICKUP_SCHEDULED, ParcelStatus.CANCELLED}:
                    db.add(
                        CustodyScan(
                            parcel_id=parcel.id,
                            scanned_by_id=ag.id,
                            branch_id=orig_br.id,
                            new_custodian_id=ag.id,
                            scan_type=ScanType.PICKUP_VERIFICATION,
                            scan_reference=f"SCAN-VNR-{parcel.id:05d}",
                            new_location=orig_br.city,
                            latitude=s_lat,
                            longitude=s_lng,
                            notes="QR pickup scan verified (Virudhunagar prototype)",
                            created_at=booked_at + timedelta(hours=1),
                        )
                    )

                if target_status in {ParcelStatus.IN_TRANSIT, ParcelStatus.AT_DESTINATION_BRANCH, ParcelStatus.OUT_FOR_DELIVERY, ParcelStatus.DELIVERED}:
                    # Linehaul manifest linkage for inter-branch Virudhunagar movements
                    m_code = f"MAN-VNR-{org.code}-{p_i // 5:04d}"
                    manifest = db.query(LinehaulManifest).filter(LinehaulManifest.manifest_number == m_code).first()
                    if not manifest:
                        drv = orec["drivers"][0]
                        truck = orec["vehicles"][-1]
                        manifest = LinehaulManifest(
                            manifest_number=m_code,
                            organization_id=org.id,
                            origin_branch_id=orig_br.id,
                            dest_branch_id=dest_br.id,
                            driver_id=drv.id,
                            vehicle_id=truck.id,
                            status=ManifestStatus.IN_TRANSIT if target_status == ParcelStatus.IN_TRANSIT else ManifestStatus.ARRIVED,
                            dispatched_at=booked_at + timedelta(hours=3),
                            created_by_id=orec["managers"][0].id if orec["managers"] else superadmin.id,
                        )
                        db.add(manifest)
                        db.flush()
                    db.add(
                        LinehaulManifestItem(
                            manifest_id=manifest.id,
                            parcel_id=parcel.id,
                        )
                    )

                # Delivered shipments: POD + Invoice + Payment + Balanced Double-Entry Ledger (+ COD remittance)
                if is_delivered:
                    db.add(
                        ProofOfDelivery(
                            organization_id=org.id,
                            parcel_id=parcel.id,
                            driver_id=ag.id,
                            recipient_name=parcel.receiver_name,
                            otp_verified=True,
                            otp_verified_at=booked_at + timedelta(hours=14),
                            confirmation_method="PROTOTYPE_OTP_POD",
                            signature_url="data:image/svg+xml;base64,PHN2Zy8+",
                            latitude=r_lat,
                            longitude=r_lng,
                            notes="Delivered cleanly inside Virudhunagar prototype",
                            delivered_at=booked_at + timedelta(hours=14),
                        )
                    )
                    inv_no = f"INV-VNR-{parcel.id:06d}"
                    sub_dec = Decimal(str(round(quote.base_charge + quote.weight_charge + quote.service_charge, 2)))
                    tax_dec = Decimal(str(round(quote.tax_amount, 2)))
                    tot_dec = sub_dec + tax_dec
                    inv = Invoice(
                        invoice_number=inv_no,
                        organization_id=org.id,
                        parcel_id=parcel.id,
                        customer_id=sender_user.id,
                        subtotal_inr=float(sub_dec),
                        tax_inr=float(tax_dec),
                        total_inr=float(tot_dec),
                        payment_method=pay_pref,
                        cgst_amount=parcel.cgst_amount,
                        sgst_amount=parcel.sgst_amount,
                        igst_amount=Decimal("0.00"),
                        taxable_subtotal=sub_dec,
                        cod_amount=cod_amt,
                        currency="INR",
                        status="PAID",
                        is_demo=True,
                        issued_at=booked_at,
                        paid_at=booked_at + timedelta(hours=14),
                    )
                    db.add(inv)
                    db.flush()
                    db.add(
                        InvoiceLineItem(
                            invoice_id=inv.id,
                            item_code=f"SHIP-{svc.value}",
                            description=f"Virudhunagar {svc.value} Courier ({orig_br.city} -> {dest_br.city})",
                            quantity=Decimal("1.000"),
                            unit_price=sub_dec,
                            taxable_amount=sub_dec,
                            cgst_amount=parcel.cgst_amount,
                            sgst_amount=parcel.sgst_amount,
                            igst_amount=Decimal("0.00"),
                            total_amount=tot_dec,
                            sort_order=0,
                        )
                    )
                    pay = Payment(
                        payment_ref=f"PAYREF-VNR-{parcel.id:06d}",
                        parcel_id=parcel.id,
                        organization_id=org.id,
                        customer_id=sender_user.id,
                        payment_method=pay_pref,
                        provider="SANDBOX_UPI" if not is_cod else "CASH_COD",
                        status="CAPTURED",
                        expected_amount=tot_dec,
                        authorized_amount=tot_dec,
                        captured_amount=tot_dec,
                        currency="INR",
                        provider_payment_id=f"PAY-VNR-{parcel.id:06d}",
                        authorized_at=booked_at + timedelta(hours=13),
                        captured_at=booked_at + timedelta(hours=14),
                        is_demo=True,
                    )
                    db.add(pay)
                    db.flush()

                    # Balanced JournalEntry (Dr Asset 1020/1010 = Cr 4010 Shipping Rev + Cr 2100 GST Tax Payable)
                    debit_acct = "1010" if is_cod else "1020"
                    LedgerService.post_journal_entry(
                        db,
                        organization_id=org.id,
                        reference_type="PROTOTYPE_PAYMENT",
                        reference_id=inv_no,
                        description=f"Prototype revenue & GST for {tnum}",
                        lines=[
                            (debit_acct, "DEBIT", tot_dec, f"Collection for {tnum}"),
                            ("4010", "CREDIT", sub_dec, f"Shipping revenue {tnum}"),
                            ("2100", "CREDIT", tax_dec, f"GST payable {tnum}"),
                        ],
                        parcel_id=parcel.id,
                        actor=ag,
                        idempotency_key=f"vnr-pay-{parcel.id}",
                        is_demo=True,
                    )
                    if is_cod and cod_amt > 0:
                        remit = CashRemittance(
                            remittance_ref=f"REM-VNR-{parcel.id:05d}",
                            organization_id=org.id,
                            branch_id=dest_br.id,
                            agent_id=ag.id,
                            received_by_id=orec["managers"][0].id if orec["managers"] else superadmin.id,
                            declared_cod_cash=cod_amt,
                            declared_total=cod_amt,
                            verified_total=cod_amt,
                            status="VERIFIED",
                            submitted_at=booked_at + timedelta(hours=15),
                            acknowledged_at=booked_at + timedelta(hours=16),
                            is_demo=True,
                        )
                        db.add(remit)
                        db.flush()
                        db.add(
                            CODCollection(
                                cod_ref=f"CODREF-VNR-{parcel.id:05d}",
                                parcel_id=parcel.id,
                                organization_id=org.id,
                                branch_id=dest_br.id,
                                collected_by_id=ag.id,
                                expected_merchant_cod_amount=cod_amt,
                                collected_merchant_cod_amount=cod_amt,
                                receipt_number=f"RCPT-COD-{parcel.id:05d}",
                                status="REMITTED",
                                remittance_id=remit.id,
                                collected_at=booked_at + timedelta(hours=14),
                                is_demo=True,
                            )
                        )
                        LedgerService.post_journal_entry(
                            db,
                            organization_id=org.id,
                            reference_type="PROTOTYPE_COD",
                            reference_id=f"COD-{parcel.id}",
                            description=f"Prototype merchant COD collection for {tnum}",
                            lines=[
                                ("1010", "DEBIT", cod_amt, f"COD cash collected {tnum}"),
                                ("2300", "CREDIT", cod_amt, f"Merchant COD liability {tnum}"),
                            ],
                            parcel_id=parcel.id,
                            actor=ag,
                            idempotency_key=f"vnr-cod-{parcel.id}",
                            is_demo=True,
                        )

                parcels_created += 1

        # Seed bidirectional weighted HubConnection edges across each company's facilities cleanly
        hub_connections_seeded = 0
        seen_conn_keys = set()
        for rec in org_records:
            o_id = rec["org"].id
            facs = [rec["hub"]] + list(rec["branches"])
            for a in facs:
                for b in facs:
                    if a.id == b.id:
                        continue
                    key = (o_id, a.id, b.id)
                    if key in seen_conn_keys:
                        continue
                    seen_conn_keys.add(key)
                    exists_conn = (
                        db.query(HubConnection.id)
                        .filter(
                            HubConnection.organization_id == o_id,
                            HubConnection.origin_hub_id == a.id,
                            HubConnection.dest_hub_id == b.id,
                        )
                        .first()
                    )
                    if not exists_conn and a.latitude and a.longitude and b.latitude and b.longitude:
                        road_km = round(haversine_km(float(a.latitude), float(a.longitude), float(b.latitude), float(b.longitude)) * 1.28, 2)
                        dur_min = round(max(15.0, (road_km / 42.0) * 60.0), 1)
                        db.add(
                            HubConnection(
                                organization_id=o_id,
                                origin_hub_id=a.id,
                                dest_hub_id=b.id,
                                road_distance_km=road_km,
                                estimated_duration_min=dur_min,
                                transportation_cost_inr=Decimal(str(round(road_km * 14.5, 2))),
                                handling_delay_min=20.0,
                                departure_times_json=json.dumps(["07:30", "11:30", "15:30", "19:30"]),
                                max_weight_kg=1800.0,
                                max_volume_cbm=14.0,
                                allowed_vehicle_types_json=json.dumps(["VAN", "MINI_TRUCK", "TRUCK"]),
                                reliability_score=0.96,
                                is_active=True,
                            )
                        )
                        hub_connections_seeded += 1

        # Seed Phase 20 operational entities idempotently (Warehouse racks, SLA, Shifts/Leaves, Maintenance, Address Book, NDR/RTO/Incidents/Support)
        seen_wh_keys = set()
        seen_sla_keys = set()
        seen_shift_keys = set()
        seen_att_keys = set()
        seen_maint_vehs = set()
        for rec in org_records:
            o_id = rec["org"].id
            hub = rec["hub"]
            facs = [hub] + list(rec["branches"])

            # Warehouse Storage Locations across branches/hubs
            for fac in facs:
                for z_code, r_code, b_code in (
                    ("SORT", "R1", "B01"),
                    ("DISPATCH", "R2", "B01"),
                    ("HOLD", "R3", "B01"),
                    ("DAMAGED", "R3", "B02"),
                    ("RETURNS", "R4", "B01"),
                ):
                    loc_code = f"{z_code}-{r_code}-{b_code}"
                    wkey = (fac.id, loc_code)
                    if wkey in seen_wh_keys:
                        continue
                    seen_wh_keys.add(wkey)
                    if not db.query(WarehouseStorageLocation.id).filter(
                        WarehouseStorageLocation.branch_id == fac.id,
                        WarehouseStorageLocation.location_code == loc_code,
                    ).first():
                        db.add(
                            WarehouseStorageLocation(
                                organization_id=o_id,
                                branch_id=fac.id,
                                zone_code=z_code,
                                rack_code=r_code,
                                bin_code=b_code,
                                location_code=loc_code,
                                capacity_parcels=60,
                                current_occupancy=0,
                                is_active=True,
                            )
                        )

            # Default SLA Policies per ServiceType
            for stype, p_hrs, d_hrs in (
                (ServiceType.STANDARD.value, 8, 12),
                (ServiceType.EXPRESS.value, 4, 6),
                (ServiceType.SAME_DAY.value, 2, 4),
                (ServiceType.OVERNIGHT.value, 4, 6),
            ):
                skey = (o_id, stype)
                if skey in seen_sla_keys:
                    continue
                seen_sla_keys.add(skey)
                if not db.query(SLAPolicy.id).filter(
                    SLAPolicy.organization_id == o_id,
                    SLAPolicy.service_type == stype,
                ).first():
                    db.add(
                        SLAPolicy(
                            organization_id=o_id,
                            service_type=stype,
                            pickup_hours=p_hrs,
                            origin_processing_hours=4,
                            sorting_hours=4,
                            linehaul_hours=18,
                            dest_processing_hours=4,
                            delivery_hours=d_hrs,
                            return_hours=48,
                            support_response_hours=4,
                            is_active=True,
                        )
                    )

            # Employee Shifts, Attendance & Leave sample
            today_d = now.date()
            for emp in rec["agents"] + rec["drivers"]:
                sh_key = (emp.id, today_d)
                if sh_key not in seen_shift_keys:
                    seen_shift_keys.add(sh_key)
                    if not db.query(EmployeeShift.id).filter(
                        EmployeeShift.employee_id == emp.id,
                        EmployeeShift.shift_date == today_d,
                    ).first():
                        db.add(
                            EmployeeShift(
                                organization_id=o_id,
                                branch_id=emp.branch_id,
                                employee_id=emp.id,
                                shift_date=today_d,
                                shift_name="DAY_SHIFT",
                                start_time="08:00:00",
                                end_time="20:00:00",
                                status="ACTIVE",
                                created_by_id=superadmin.id,
                            )
                        )
                if sh_key not in seen_att_keys:
                    seen_att_keys.add(sh_key)
                    if not db.query(EmployeeAttendance.id).filter(
                        EmployeeAttendance.employee_id == emp.id,
                        EmployeeAttendance.attendance_date == today_d,
                    ).first():
                        db.add(
                            EmployeeAttendance(
                                organization_id=o_id,
                                branch_id=emp.branch_id,
                                employee_id=emp.id,
                                attendance_date=today_d,
                                status="PRESENT",
                                check_in_at=now - timedelta(hours=2),
                            )
                        )
            if rec["agents"] and not db.query(EmployeeLeaveRequest.id).filter(
                EmployeeLeaveRequest.organization_id == o_id,
            ).first():
                sample_emp = rec["agents"][-1]
                db.add(
                    EmployeeLeaveRequest(
                        organization_id=o_id,
                        branch_id=sample_emp.branch_id,
                        employee_id=sample_emp.id,
                        leave_type="CASUAL",
                        start_date=today_d + timedelta(days=5),
                        end_date=today_d + timedelta(days=6),
                        reason="Scheduled family event (upcoming)",
                        status="PENDING",
                    )
                )

            # Vehicle Maintenance sample records
            for m_idx, veh in enumerate(rec["vehicles"][:2]):
                if veh.id in seen_maint_vehs:
                    continue
                seen_maint_vehs.add(veh.id)
                if not db.query(VehicleMaintenanceRecord.id).filter(
                    VehicleMaintenanceRecord.vehicle_id == veh.id,
                ).first():
                    db.add(
                        VehicleMaintenanceRecord(
                            organization_id=o_id,
                            branch_id=veh.branch_id,
                            vehicle_id=veh.id,
                            maintenance_type="ROUTINE_SERVICE" if m_idx == 0 else "BRAKE_INSPECTION",
                            status="COMPLETED" if m_idx == 0 else "SCHEDULED",
                            scheduled_date=today_d + timedelta(days=(-7 if m_idx == 0 else 7)),
                            completed_date=(today_d - timedelta(days=7)) if m_idx == 0 else None,
                            odometer_km=18400.0 + m_idx * 4200.0,
                            cost_inr=Decimal("2450.00") if m_idx == 0 else Decimal("0.00"),
                            vendor_name="Virudhunagar Fleet Service Center",
                            notes="Periodic preventative maintenance check",
                            created_by_id=superadmin.id,
                        )
                    )

        # Customer Address Book entries for first 15 seeded customers
        for c_idx, cust in enumerate(customers[:15]):
            if not db.query(CustomerAddress.id).filter(CustomerAddress.user_id == cust.id).first():
                loc_e = loc_list[c_idx % len(loc_list)]
                db.add(
                    CustomerAddress(
                        user_id=cust.id,
                        label="Home / Office",
                        contact_name=cust.full_name,
                        contact_phone=cust.phone or "+91-9000010001",
                        address_line=f"{10 + c_idx} Gandhi Nagar, {loc_e['name']}, Virudhunagar",
                        city=loc_e["name"],
                        district="Virudhunagar",
                        state="Tamil Nadu",
                        pincode=str(loc_e.get("pincode") or (loc_e.get("pincodes") or ["626001"])[0]),
                        latitude=Decimal(str(loc_e["lat"])),
                        longitude=Decimal(str(loc_e["lng"])),
                        is_default_pickup=True,
                        is_default_delivery=True,
                        is_active=True,
                    )
                )

        # Operational scenarios on seeded Virudhunagar parcels: NDR, RTO, Lost/Damaged Incidents, Weight Discrepancy, Support & Feedback
        seeded_vnr = db.query(Parcel).filter(Parcel.tracking_number.like("LF-VNR-%")).order_by(Parcel.id.asc()).all()
        if seeded_vnr and not db.query(SupportTicket.id).filter(SupportTicket.ticket_code.like("LF-TKT-VNR-%")).first():
            failed_p = next((p for p in seeded_vnr if p.delivery_status == ParcelStatus.DELIVERY_FAILED), seeded_vnr[0])
            rto_p = next((p for p in seeded_vnr if p.delivery_status in {ParcelStatus.RETURN_TO_ORIGIN, ParcelStatus.RETURNED_TO_SENDER}), seeded_vnr[min(1, len(seeded_vnr) - 1)])
            hold_p = next((p for p in seeded_vnr if p.delivery_status == ParcelStatus.ON_HOLD), seeded_vnr[min(2, len(seeded_vnr) - 1)])
            deliv_p = next((p for p in seeded_vnr if p.delivery_status == ParcelStatus.DELIVERED), seeded_vnr[min(3, len(seeded_vnr) - 1)])

            db.add(
                RescheduleRequest(
                    organization_id=failed_p.booking_organization_id,
                    parcel_id=failed_p.id,
                    branch_id=failed_p.dest_branch_id,
                    requested_by_id=failed_p.customer_id,
                    requester_role="CUSTOMER",
                    request_type="DELIVERY",
                    status="REQUESTED",
                    requested_date=now.date() + timedelta(days=1),
                    time_window="AFTERNOON_12_16",
                    reason="Receiver unavailable during morning shift; deliver tomorrow afternoon.",
                )
            )
            db.add(
                ReturnRequest(
                    return_code=f"RTO-VNR-{rto_p.id:05d}",
                    organization_id=rto_p.booking_organization_id,
                    parcel_id=rto_p.id,
                    requested_by_id=rto_p.customer_id,
                    return_type="RTO_FAILED_DELIVERY",
                    status="IN_TRANSIT" if rto_p.delivery_status == ParcelStatus.RETURN_TO_ORIGIN else "COMPLETED",
                    reason_code="MAX_ATTEMPTS_EXCEEDED",
                    reason_notes="Receiver unreachable after 3 attempts in Virudhunagar.",
                    pickup_branch_id=rto_p.dest_branch_id,
                    origin_branch_id=rto_p.origin_branch_id,
                    return_charge_inr=Decimal("35.00"),
                    refund_amount_inr=Decimal("0.00"),
                    completed_at=now if rto_p.delivery_status == ParcelStatus.RETURNED_TO_SENDER else None,
                )
            )
            inc = ShipmentIncident(
                incident_code=f"INC-VNR-{hold_p.id:05d}",
                organization_id=hold_p.booking_organization_id,
                branch_id=hold_p.origin_branch_id,
                parcel_id=hold_p.id,
                reported_by_id=superadmin.id,
                category="DAMAGED_PARCEL",
                severity="HIGH",
                status="UNDER_INVESTIGATION",
                last_known_custody=f"{hold_p.sender_city} Branch Hold Zone",
                description="Outer carton crushed during transit inspection; awaiting surveyor review.",
            )
            db.add(inc)
            db.flush()
            db.add(
                IncidentClaim(
                    claim_code=f"CLM-VNR-{hold_p.id:05d}",
                    incident_id=inc.id,
                    organization_id=hold_p.booking_organization_id,
                    parcel_id=hold_p.id,
                    claimant_id=hold_p.customer_id,
                    claimed_amount_inr=Decimal("500.00"),
                    approved_amount_inr=Decimal("0.00"),
                    status="UNDER_REVIEW",
                    justification="Damaged packaging reported at branch inspection.",
                )
            )
            db.add(
                WeightDiscrepancy(
                    organization_id=hold_p.booking_organization_id,
                    parcel_id=hold_p.id,
                    branch_id=hold_p.origin_branch_id,
                    recorded_by_id=superadmin.id,
                    declared_weight_kg=float(hold_p.weight_kg or 1.0),
                    measured_weight_kg=round(float(hold_p.weight_kg or 1.0) + 1.5, 2),
                    volumetric_weight_kg=float(hold_p.volumetric_weight_kg or 1.5),
                    chargeable_weight_kg=round(float(hold_p.weight_kg or 1.0) + 1.5, 2),
                    additional_charge_inr=Decimal("42.00"),
                    evidence_notes="Branch calibrated scale verification",
                    status="DETECTED",
                )
            )
            tkt = SupportTicket(
                ticket_code=f"LF-TKT-VNR-{failed_p.id:05d}",
                organization_id=failed_p.booking_organization_id,
                branch_id=failed_p.dest_branch_id,
                parcel_id=failed_p.id,
                customer_id=failed_p.customer_id,
                category="DELAYED_DELIVERY",
                priority="MEDIUM",
                status="OPEN",
                subject=f"Reschedule request for {failed_p.tracking_number}",
                description="Please arrange re-delivery tomorrow afternoon.",
                sla_due_at=now + timedelta(hours=4),
            )
            db.add(tkt)
            db.flush()
            db.add(
                SupportTicketMessage(
                    ticket_id=tkt.id,
                    sender_id=failed_p.customer_id,
                    message_body="Receiver will be home between 12:00 PM and 4:00 PM.",
                    is_internal_note=False,
                )
            )
            if not db.query(CustomerFeedback.id).filter(
                CustomerFeedback.parcel_id == deliv_p.id,
                CustomerFeedback.customer_id == deliv_p.customer_id,
            ).first():
                db.add(
                    CustomerFeedback(
                        organization_id=deliv_p.booking_organization_id,
                        parcel_id=deliv_p.id,
                        customer_id=deliv_p.customer_id,
                        branch_id=deliv_p.dest_branch_id,
                        delivery_rating=5,
                        service_rating=5,
                        comments="Fast same-district delivery across Virudhunagar.",
                    )
                )
            if not db.query(SLAViolation.id).filter(SLAViolation.parcel_id == failed_p.id).first():
                db.add(
                    SLAViolation(
                        organization_id=failed_p.booking_organization_id,
                        branch_id=failed_p.dest_branch_id,
                        parcel_id=failed_p.id,
                        stage_name="LAST_MILE_DELIVERY",
                        deadline_at=now - timedelta(hours=2),
                        breached_at=now,
                        delay_minutes=120,
                        severity="MEDIUM",
                        status="OPEN",
                        delay_reason="Receiver unavailable during first delivery attempt",
                    )
                )

        db.commit()

        # Optional isolated synthetic ML dataset training for Virudhunagar prototype
        ml_summary = None
        if train_ml and settings.ml_synthetic_permitted and org_records:
            try:
                import secrets
                from app.ml.training import execute_training_run
                from app.models.ml import MLTrainingRun

                first_org = org_records[0]["org"]
                run = MLTrainingRun(
                    run_code=f"MLVNR-{now.strftime('%Y%m%d%H%M%S')}-{secrets.token_hex(2).upper()}",
                    organization_id=first_org.id,
                    task_type="FULL_SUITE",
                    status="QUEUED",
                    data_source="VIRUDHUNAGAR_SYNTHETIC_PROTOTYPE",
                    is_synthetic=True,
                    random_seed=seed_value,
                    triggered_by_id=superadmin.id,
                )
                db.add(run)
                db.commit()
                db.refresh(run)
                done = execute_training_run(
                    db,
                    training_run_id=run.id,
                    actor=superadmin,
                    allow_synthetic_fallback=True,
                    synthetic_shipment_count=600,
                    allow_cross_company=False,
                    auto_activate_if_better=True,
                )
                ml_summary = {
                    "run_code": done.run_code,
                    "status": done.status,
                    "summary": json.loads(done.comparison_summary_json or "{}"),
                }
            except Exception as exc:
                ml_summary = {"skipped": True, "reason": str(exc)}

        return {
            "profile": profile,
            "seed": seed_value,
            "environment": settings.ENVIRONMENT,
            "geography": geo_summary,
            "created_in_run": {
                "facilities": created_facilities,
                "employees": created_employees,
                "vehicles": created_vehicles,
                "parcels": parcels_created,
            },
            "totals": {
                "companies": db.query(Organization).filter(Organization.source_type == "PROTOTYPE_DEMO_COMPANY").count(),
                "facilities": db.query(Branch).filter(Branch.source_type == "PROTOTYPE_DEMO_FACILITY").count(),
                "employees": db.query(User).filter(User.source_type == "PROTOTYPE_DEMO_EMPLOYEE").count(),
                "vehicles": db.query(Vehicle).filter(Vehicle.source_type == "PROTOTYPE_DEMO_VEHICLE").count(),
                "customers": db.query(User).filter(User.source_type == "PROTOTYPE_DEMO_CUSTOMER").count(),
                "parcels": db.query(Parcel).filter(Parcel.tracking_number.like("LF-VNR-%")).count(),
                "localities": db.query(GeoLocality).filter(GeoLocality.district_id == vnr_district.id).count(),
                "service_zones": len(zone_by_code),
                "hub_connections": db.query(HubConnection).count(),
            },
            "ml_prototype": ml_summary,
        }


VIRUDHUNAGAR_8_HUB_NODES: Tuple[Dict[str, Any], ...] = (
    {"code": "VNR-HUB", "city": "Virudhunagar", "pincode": "626001", "lat": 9.5851, "lng": 77.9553, "hub_type": "REGIONAL_HUB"},
    {"code": "SVK-HUB", "city": "Sivakasi", "pincode": "626123", "lat": 9.4500, "lng": 77.8000, "hub_type": "DISTRICT_HUB"},
    {"code": "RJP-HUB", "city": "Rajapalayam", "pincode": "626117", "lat": 9.4519, "lng": 77.5535, "hub_type": "DISTRICT_HUB"},
    {"code": "STR-HUB", "city": "Sattur", "pincode": "626203", "lat": 9.3547, "lng": 77.9167, "hub_type": "LOCAL_HUB"},
    {"code": "APK-HUB", "city": "Aruppukkottai", "pincode": "626101", "lat": 9.5096, "lng": 78.0980, "hub_type": "DISTRICT_HUB"},
    {"code": "SRP-HUB", "city": "Srivilliputhur", "pincode": "626125", "lat": 9.5121, "lng": 77.6335, "hub_type": "LOCAL_HUB"},
    {"code": "WTP-HUB", "city": "Watrap", "pincode": "626132", "lat": 9.6344, "lng": 77.6383, "hub_type": "SPOKE_HUB"},
    {"code": "TCL-HUB", "city": "Tiruchuli", "pincode": "626129", "lat": 9.5280, "lng": 78.1940, "hub_type": "SPOKE_HUB"},
)

# Sparse realistic Tamil Nadu Virudhunagar highway/corridor edges ensuring BOTH direct hops & multi-hop paths
VIRUDHUNAGAR_8_HUB_EDGES: Tuple[Tuple[str, str, float, float, float], ...] = (
    ("VNR-HUB", "SVK-HUB", 23.0, 34.0, 290.0),
    ("SVK-HUB", "RJP-HUB", 29.0, 42.0, 340.0),
    ("SVK-HUB", "SRP-HUB", 21.0, 31.0, 260.0),
    ("SRP-HUB", "RJP-HUB", 12.0, 18.0, 180.0),
    ("SRP-HUB", "WTP-HUB", 18.0, 26.0, 230.0),
    ("VNR-HUB", "STR-HUB", 28.0, 38.0, 320.0),
    ("STR-HUB", "SVK-HUB", 20.0, 30.0, 250.0),
    ("VNR-HUB", "APK-HUB", 22.0, 32.0, 275.0),
    ("APK-HUB", "TCL-HUB", 16.0, 24.0, 210.0),
    ("APK-HUB", "STR-HUB", 31.0, 44.0, 360.0),
)


def seed_virudhunagar_8hub_topology(db: Session, organization_id: int) -> Dict[str, Branch]:
    """
    Create or reuse an isolated 8-hub Virudhunagar logistics corridor graph (bidirectional HubConnection edges)
    supporting same-hub, direct hub-to-hub, and multi-hop shortest earliest-arrival routing.
    """
    org = db.query(Organization).filter(Organization.id == organization_id).first()
    if not org:
        raise ValueError(f"Organization #{organization_id} not found")

    hubs_by_code: Dict[str, Branch] = {}
    for node in VIRUDHUNAGAR_8_HUB_NODES:
        bcode = f"O{organization_id}-{node['code']}"
        branch = db.query(Branch).filter(Branch.branch_code == bcode).first()
        if not branch:
            branch = Branch(
                organization_id=organization_id,
                branch_code=bcode,
                branch_name=f"{org.code} {node['city']} Hub",
                is_hub=True,
                hub_type=node["hub_type"],
                facility_type="HUB",
                serviceable_pincodes=node["pincode"],
                address=f"{node['city']} Logistics Park, Virudhunagar District, TN {node['pincode']}",
                pincode=node["pincode"],
                city=node["city"],
                district="Virudhunagar",
                state="Tamil Nadu",
                country="India",
                contact_email=f"{node['code'].lower()}@vnr.logiflows.example",
                contact_phone="+91-4562-210000",
                latitude=node["lat"],
                longitude=node["lng"],
                operating_status=OperatingStatus.ACTIVE,
                is_active=True,
                handling_capacity_kg=3000.0,
                sorting_capacity_per_hr=250.0,
                storage_capacity_kg=6000.0,
                is_demo=True,
            )
            db.add(branch)
            db.flush()
        hubs_by_code[node["code"]] = branch

    for u_code, v_code, dist_km, dur_min, cost_inr in VIRUDHUNAGAR_8_HUB_EDGES:
        u_b = hubs_by_code[u_code]
        v_b = hubs_by_code[v_code]
        for src, dst in ((u_b, v_b), (v_b, u_b)):
            existing = (
                db.query(HubConnection.id)
                .filter(
                    HubConnection.organization_id == organization_id,
                    HubConnection.origin_hub_id == src.id,
                    HubConnection.dest_hub_id == dst.id,
                )
                .first()
            )
            if not existing:
                db.add(
                    HubConnection(
                        organization_id=organization_id,
                        origin_hub_id=src.id,
                        dest_hub_id=dst.id,
                        road_distance_km=dist_km,
                        estimated_duration_min=dur_min,
                        transportation_cost_inr=Decimal(str(cost_inr)),
                        handling_delay_min=15.0,
                        departure_times_json=json.dumps(["07:30", "11:30", "15:30", "19:30"]),
                        max_weight_kg=2000.0,
                        max_volume_cbm=15.0,
                        allowed_vehicle_types_json=json.dumps(["VAN", "MINI_TRUCK", "TRUCK"]),
                        reliability_score=0.97,
                        is_active=True,
                    )
                )
    db.flush()
    return hubs_by_code
