"""Comprehensive, idempotent Virudhunagar feature-complete sample seeder (dev/demo only).

Guarantees at least ``minimum_per_feature`` (default 10) realistic Virudhunagar records across
every platform module without modifying production data or duplicating existing rows.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json
import secrets
from typing import Any, Dict, List

from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.integrations.firebase_realtime import _write_rtdb
from app.models.assignment import DeliveryAssignment
from app.models.audit_log import AuditLog
from app.models.auto_dispatch import (
    AgentDispatchStatistics,
    DispatchJob,
    DispatchOffer,
    DispatchOutboxEvent,
    DispatchPolicy,
    DispatchRequest,
)
from app.models.branch import Branch
from app.models.custody import CustodyScan
from app.models.dispatch_network import (
    AgentPresence,
    AssignmentOffer,
    DeliveryAttempt,
    GeofenceEvent,
    PickupRequest,
    ServiceArea,
    ShipmentJourney,
    ShipmentLeg,
)
from app.models.ecosystem import (
    AIModelRegistry,
    CompanyPricingRule,
    ExternalIntegration,
    IntegrationSyncLog,
    InterCompanyTransfer,
    Invoice,
    PartnerAgreement,
    PartnerSettlement,
)
from app.models.enums import (
    AlertSeverity,
    BagStatus,
    CoordinateSource,
    CoordinateVerificationStatus,
    DiscrepancySeverity,
    DiscrepancyStatus,
    DiscrepancyType,
    ManifestStatus,
    NotificationChannel,
    NotificationProvider,
    NotificationStatus,
    ParcelStatus,
    PaymentStatus,
    RouteAlertType,
    RouteObjective,
    RouteStatus,
    RouteStopStatus,
    RouteStopType,
    ScanType,
    StopPriority,
    UserRole,
)
from app.models.finance import (
    CODCollection,
    CashCollection,
    CashRemittance,
    CompanySettlement,
    CompanySettlementLine,
    CreditNote,
    Expense,
    Payment,
    PaymentAttempt,
    PaymentProviderEvent,
    Quotation,
    QuotationLineItem,
    ReconciliationRecord,
    Refund,
    TariffPolicy,
    TariffVersion,
    TaxConfiguration,
)
from app.models.firebase import FCMDeviceToken, FirebaseTrackingSession
from app.models.lifecycle import CustodyHandover, DeliveryConfirmationSession, OperationalException
from app.models.linehaul import (
    BagItem,
    ConsolidationBag,
    LinehaulManifest,
    LinehaulManifestItem,
    TransferDiscrepancy,
)
from app.models.ml import (
    MLBackgroundJob,
    MLDatasetVersion,
    MLDelayRiskAlert,
    MLModelRegistry,
    MLMonitoringSnapshot,
    MLShipmentPrediction,
    MLStagePrediction,
    MLTrainingRun,
)
from app.models.notification import NotificationRecord
from app.models.organization import Organization
from app.models.parcel import Parcel
from app.models.proof_of_delivery import ProofOfDelivery
from app.models.region import BranchServiceArea, GeoDistrict, ServiceZone
from app.models.reliability import (
    DomainOutboxEvent,
    IdempotencyRecord,
    NotificationDeliveryAttempt,
    NotificationPreference,
    NotificationTemplate,
    PlatformBackgroundJob,
    WebhookReplayNonce,
)
from app.models.revoked_token import RevokedToken
from app.models.route import DeliveryRoute, RouteRevision, RouteStop
from app.models.telemetry import DriverLocation, RouteAlert
from app.models.user import AccountInvitation, User
from app.models.vehicle import Vehicle
from app.models.webhook import ApiKey, WebhookDelivery, WebhookEndpoint
from app.services.finance.ledger_service import LedgerService
from app.services.virudhunagar_seed import VirudhunagarPrototypeSeeder


VNR_COORDS = [
    ("Virudhunagar", 9.5872, 77.9514, "626001"),
    ("Sivakasi", 9.4533, 77.7980, "626123"),
    ("Rajapalayam", 9.4515, 77.5535, "626117"),
    ("Sattur", 9.3547, 77.9163, "626203"),
    ("Aruppukkottai", 9.5083, 78.0961, "626101"),
    ("Srivilliputhur", 9.5120, 77.6334, "626125"),
    ("Watrap", 9.6345, 77.6380, "626132"),
    ("Kariapatti", 9.6712, 78.0942, "626106"),
    ("Tiruchuli", 9.5276, 78.1982, "626129"),
    ("Vembakottai", 9.3389, 77.7755, "626128"),
    ("Narikudi", 9.6050, 78.3080, "626607"),
]


class FeatureSampleSeeder:
    """Seeds at least N sample records across every platform feature cleanly and idempotently."""

    @staticmethod
    def ensure_environment_safe() -> None:
        if (settings.ENVIRONMENT or "").strip().lower() == "production":
            raise RuntimeError("REFUSED: feature sample seeder is strictly prohibited in ENVIRONMENT=production.")

    @staticmethod
    def seed_all_features(
        db: Session,
        *,
        minimum_per_feature: int = 10,
        train_ml: bool = True,
        sync_firebase_rtdb: bool = True,
    ) -> Dict[str, Any]:
        FeatureSampleSeeder.ensure_environment_safe()
        target = max(10, int(minimum_per_feature))
        now = datetime.now(timezone.utc)

        # Ensure baseline Virudhunagar prototype entities exist
        if db.query(Parcel).count() < 30 or db.query(Branch).count() < 12:
            VirudhunagarPrototypeSeeder.seed(
                db,
                profile="virudhunagar_prototype",
                parcel_count=30,
                customer_count=10,
                train_ml=False,
            )

        orgs = db.query(Organization).filter(Organization.source_type == "PROTOTYPE_DEMO_COMPANY").order_by(Organization.id).all()
        if not orgs:
            orgs = db.query(Organization).order_by(Organization.id).all()
        branches = db.query(Branch).filter(Branch.organization_id.in_([o.id for o in orgs])).order_by(Branch.id).all()
        agents = (
            db.query(User)
            .filter(User.role == UserRole.DELIVERY_AGENT, User.is_active == True)  # noqa: E712
            .order_by(User.id)
            .all()
        )
        managers = (
            db.query(User)
            .filter(User.role.in_([UserRole.BRANCH_MANAGER, UserRole.ORG_ADMIN, UserRole.SUPER_ADMIN]))
            .order_by(User.id)
            .all()
        )
        customers = db.query(User).filter(User.role == UserRole.CUSTOMER).order_by(User.id).all()
        superadmin = db.query(User).filter(User.role == UserRole.SUPER_ADMIN).first() or managers[0]
        vehicles = db.query(Vehicle).filter(Vehicle.is_active == True).order_by(Vehicle.id).all()  # noqa: E712
        parcels = db.query(Parcel).filter(Parcel.tracking_number.like("LF-VNR-%")).order_by(Parcel.id).all()
        if not parcels:
            parcels = db.query(Parcel).order_by(Parcel.id).all()
        org_id_of = lambda p: p.current_owner_organization_id or p.booking_organization_id or orgs[0].id
        vnr_district = db.query(GeoDistrict).filter(GeoDistrict.code == "VIRUDHUNAGAR").first()
        zones = db.query(ServiceZone).order_by(ServiceZone.id).all()

        # 1. Service areas & regional coverage
        sa_cnt = db.query(ServiceArea).count()
        for i in range(sa_cnt, target):
            city, _, _, pin = VNR_COORDS[i % len(VNR_COORDS)]
            b = branches[i % len(branches)]
            org_id = b.organization_id
            db.add(
                ServiceArea(
                    organization_id=org_id,
                    district="Virudhunagar",
                    city=city,
                    pincode=pin,
                    primary_hub_id=b.id,
                    fallback_hub_id=branches[(i + 1) % len(branches)].id,
                    is_serviceable=True,
                    service_radius_km=25.0,
                )
            )
        if vnr_district:
            bsa_cnt = db.query(BranchServiceArea).count()
            for i in range(bsa_cnt, max(target, 12)):
                city, _, _, pin = VNR_COORDS[i % len(VNR_COORDS)]
                b = branches[i % len(branches)]
                db.add(
                    BranchServiceArea(
                        branch_id=b.id,
                        district_id=vnr_district.id,
                        service_zone_id=zones[i % len(zones)].id if zones else None,
                        locality_name=city,
                        postal_code=pin,
                        coverage_radius_km=20.0,
                        is_primary_for_locality=False,
                        is_active=True,
                    )
                )
        db.flush()

        # 2. Tax configs, pricing rules, tariffs, quotations
        tax_cnt = db.query(TaxConfiguration).count()
        for i in range(tax_cnt, target):
            org = orgs[i % len(orgs)]
            db.add(
                TaxConfiguration(
                    organization_id=org.id,
                    gst_registered=True,
                    legal_entity_name=f"{org.name} Logistics Division {i + 1}",
                    legal_entity_address=org.address or "Virudhunagar, Tamil Nadu",
                    seller_gstin=f"33LFVNR{org.id:04d}A1Z5",
                    place_of_supply_state="Tamil Nadu",
                    hsn_sac_code="996812",
                    cgst_rate_pct=Decimal("9.00"),
                    sgst_rate_pct=Decimal("9.00"),
                    igst_rate_pct=Decimal("18.00"),
                    default_tax_rate_pct=Decimal("18.00"),
                    is_tax_exempt=False,
                    effective_from=now - timedelta(days=30),
                    is_active=(i < len(orgs)),
                    is_demo=True,
                    created_by_id=superadmin.id,
                )
            )
        db.flush()
        tax_list = db.query(TaxConfiguration).order_by(TaxConfiguration.id).all()

        cpr_cnt = db.query(CompanyPricingRule).count()
        svc_types = ["STANDARD", "EXPRESS", "SAME_DAY", "FRAGILE"]
        for i in range(cpr_cnt, target):
            org = orgs[i % len(orgs)]
            db.add(
                CompanyPricingRule(
                    organization_id=org.id,
                    service_type=svc_types[i % len(svc_types)],
                    base_charge_inr=45.0 + (i * 5.0),
                    per_kg_rate_inr=18.0,
                    per_km_rate_inr=2.25,
                    pickup_fee_inr=15.0,
                    handling_fee_inr=10.0,
                    return_fee_inr=25.0,
                    tax_rate_pct=18.0,
                    estimated_sla_days=1 if i % 2 == 0 else 2,
                    is_active=True,
                    is_demo=True,
                )
            )

        tp_cnt = db.query(TariffPolicy).count()
        for i in range(tp_cnt, max(target, 12)):
            org = orgs[i % len(orgs)]
            code = f"VNR-SAMPLE-TRF-{i + 1:02d}"
            if not db.query(TariffPolicy).filter(TariffPolicy.organization_id == org.id, TariffPolicy.code == code).first():
                tp = TariffPolicy(
                    organization_id=org.id,
                    code=code,
                    name=f"{org.name} Virudhunagar Tier {i + 1}",
                    service_type=svc_types[i % len(svc_types)],
                    currency="INR",
                    is_active=True,
                    is_demo=True,
                    created_by_id=superadmin.id,
                )
                db.add(tp)
                db.flush()
                db.add(
                    TariffVersion(
                        tariff_policy_id=tp.id,
                        version_number=1,
                        base_charge=Decimal("50.00") + Decimal(i * 3),
                        minimum_charge=Decimal("60.00"),
                        per_km_rate=Decimal("2.50"),
                        per_kg_rate=Decimal("18.00"),
                        volumetric_divisor=5000,
                        local_multiplier=Decimal("1.000"),
                        interdistrict_multiplier=Decimal("1.250"),
                        express_surcharge=Decimal("35.00"),
                        fragile_surcharge=Decimal("25.00"),
                        remote_area_surcharge=Decimal("15.00"),
                        handling_fee=Decimal("10.00"),
                        pickup_fee=Decimal("15.00"),
                        cod_fee_flat=Decimal("20.00"),
                        cod_fee_pct=Decimal("1.500"),
                        discount_pct=Decimal("0.00"),
                        max_discount_inr=Decimal("100.00"),
                        estimated_sla_days=1,
                        tax_configuration_id=tax_list[i % len(tax_list)].id if tax_list else None,
                        effective_from=now - timedelta(days=15),
                        is_active=True,
                        is_demo=True,
                        created_by_id=superadmin.id,
                    )
                )
        db.flush()
        tariff_versions = db.query(TariffVersion).order_by(TariffVersion.id).all()

        # Quotations & QuotationLineItems
        q_cnt = db.query(Quotation).count()
        for i in range(q_cnt, target):
            qnum = f"QT-VNR-{i + 1:04d}"
            if db.query(Quotation).filter(Quotation.quotation_number == qnum).first():
                continue
            p = parcels[i % len(parcels)]
            src = VNR_COORDS[i % len(VNR_COORDS)]
            dst = VNR_COORDS[(i + 3) % len(VNR_COORDS)]
            org_branches = [b for b in branches if b.organization_id == org_id_of(p)] or branches
            qt = Quotation(
                quotation_number=qnum,
                customer_id=p.customer_id or (customers[0].id if customers else superadmin.id),
                organization_id=org_id_of(p),
                origin_branch_id=p.origin_branch_id or org_branches[0].id,
                dest_branch_id=p.dest_branch_id or org_branches[-1].id,
                tariff_version_id=tariff_versions[i % len(tariff_versions)].id if tariff_versions else None,
                service_type=p.service_type.value if hasattr(p.service_type, "value") else "STANDARD",
                parcel_category=p.parcel_category or "GENERAL",
                sender_city=src[0],
                sender_district="Virudhunagar",
                receiver_city=dst[0],
                receiver_district="Virudhunagar",
                origin_latitude=Decimal(str(src[1])),
                origin_longitude=Decimal(str(src[2])),
                dest_latitude=Decimal(str(dst[1])),
                dest_longitude=Decimal(str(dst[2])),
                actual_weight_kg=Decimal("2.500"),
                length_cm=Decimal("25.00"),
                width_cm=Decimal("18.00"),
                height_cm=Decimal("12.00"),
                volumetric_weight_kg=Decimal("1.080"),
                chargeable_weight_kg=Decimal("2.500"),
                distance_km=Decimal("24.50"),
                distance_provider="OSRM_VNR",
                distance_is_estimated=False,
                estimated_transit_minutes=45,
                estimated_delivery_days=1,
                currency="INR",
                base_charge=Decimal("50.00"),
                distance_charge=Decimal("55.00"),
                weight_charge=Decimal("45.00"),
                service_surcharge=Decimal("0.00"),
                handling_surcharge=Decimal("10.00"),
                cod_fee=Decimal("0.00"),
                additional_charges=Decimal("0.00"),
                discount_amount=Decimal("0.00"),
                taxable_amount=Decimal("160.00"),
                cgst_amount=Decimal("14.40"),
                sgst_amount=Decimal("14.40"),
                igst_amount=Decimal("0.00"),
                tax_amount=Decimal("28.80"),
                total_amount=Decimal("188.80"),
                is_cod=(i % 3 == 0),
                cod_amount=Decimal("450.00") if i % 3 == 0 else Decimal("0.00"),
                payment_method_preference="UPI" if i % 3 != 0 else "COD",
                status="ACCEPTED",
                expires_at=now + timedelta(days=7),
                accepted_at=now - timedelta(hours=4),
                parcel_id=p.id,
                is_demo=True,
            )
            db.add(qt)
            db.flush()
            db.add(
                QuotationLineItem(
                    quotation_id=qt.id,
                    item_code="BASE_SHIPPING",
                    description=f"Virudhunagar intra-district shipping {src[0]} -> {dst[0]}",
                    quantity=Decimal("1.000"),
                    unit_price=Decimal("160.00"),
                    amount=Decimal("160.00"),
                    is_taxable=True,
                    sort_order=1,
                )
            )
            db.add(
                QuotationLineItem(
                    quotation_id=qt.id,
                    item_code="GST_18",
                    description="CGST 9% + SGST 9% (HSN 996812)",
                    quantity=Decimal("1.000"),
                    unit_price=Decimal("28.80"),
                    amount=Decimal("28.80"),
                    is_taxable=False,
                    sort_order=2,
                )
            )
        db.commit()

        # 3. Routes, Stops, Revisions, Alerts, GPS, Geofence & Firebase Tracking Sessions
        route_cnt = db.query(DeliveryRoute).count()
        used_active_veh = {
            r[0]
            for r in db.query(DeliveryRoute.vehicle_id)
            .filter(DeliveryRoute.status.in_([RouteStatus.DISPATCHED, RouteStatus.IN_PROGRESS]), DeliveryRoute.vehicle_id.isnot(None))
            .all()
        }
        for i in range(route_cnt, max(target, 10)):
            rcode = f"RT-VNR-SAMPLE-{i + 1:03d}"
            if db.query(DeliveryRoute).filter(DeliveryRoute.route_code == rcode).first():
                continue
            b = branches[i % len(branches)]
            org_agents = [a for a in agents if a.organization_id == b.organization_id] or agents
            ag = org_agents[i % len(org_agents)]
            veh = next((v for v in vehicles if v.organization_id == b.organization_id and v.id not in used_active_veh), None)
            if veh is None:
                veh = vehicles[i % len(vehicles)]
            # Keep <=4 active vehicle routes on unique vehicles so uq_active_vehicle_route holds cleanly
            if i < 4 and veh.id not in used_active_veh:
                rstatus = RouteStatus.IN_PROGRESS if i % 2 == 0 else RouteStatus.DISPATCHED
                is_act = True
                used_active_veh.add(veh.id)
            else:
                rstatus = RouteStatus.COMPLETED if i % 2 == 0 else RouteStatus.PLANNED
                is_act = False

            lat1, lng1 = b.latitude or 9.5872, b.longitude or 77.9514
            dst_city, lat2, lng2, _ = VNR_COORDS[(i + 2) % len(VNR_COORDS)]
            geom = json.dumps([[lat1, lng1], [round((lat1 + lat2) / 2, 6), round((lng1 + lng2) / 2, 6)], [lat2, lng2]])
            rt = DeliveryRoute(
                route_code=rcode,
                organization_id=b.organization_id,
                branch_id=b.id,
                vehicle_id=veh.id,
                driver_id=ag.id,
                status=rstatus,
                is_active_dispatch=is_act,
                optimization_objective=RouteObjective.FASTEST,
                provider_used="osrm",
                is_fallback=False,
                start_latitude=lat1,
                start_longitude=lng1,
                total_distance_km=round(14.5 + i * 2.1, 2),
                baseline_distance_km=round(18.0 + i * 2.5, 2),
                distance_saved_km=round(3.5 + i * 0.4, 2),
                estimated_duration_min=32.0 + i * 3.0,
                total_weight_kg=12.5,
                total_stops=2,
                completed_stops=2 if rstatus == RouteStatus.COMPLETED else (1 if rstatus == RouteStatus.IN_PROGRESS else 0),
                route_geometry=geom,
                planned_polyline=geom,
                optimization_summary=f"Virudhunagar optimized corridor {b.city} -> {dst_city}",
                current_latitude=round((lat1 + lat2) / 2, 6),
                current_longitude=round((lng1 + lng2) / 2, 6),
                last_telemetry_at=now - timedelta(minutes=2),
                eta_source="osrm",
                eta_calculated_at=now - timedelta(minutes=5),
                original_eta_at=now + timedelta(minutes=30),
                current_eta_at=now + timedelta(minutes=34),
                remaining_distance_km=7.2 if is_act else 0.0,
                remaining_duration_min=14.0 if is_act else 0.0,
                created_by_id=superadmin.id,
                dispatched_at=now - timedelta(hours=1),
                started_at=now - timedelta(minutes=30) if rstatus in (RouteStatus.IN_PROGRESS, RouteStatus.COMPLETED) else None,
                completed_at=now - timedelta(minutes=5) if rstatus == RouteStatus.COMPLETED else None,
            )
            db.add(rt)
            db.flush()

            p = parcels[i % len(parcels)]
            # Keep stop is_active=False if parcel already has an active stop to satisfy uq_active_parcel_on_route
            has_active_stop = (
                db.query(RouteStop.id)
                .filter(RouteStop.parcel_id == p.id, RouteStop.is_active == True)  # noqa: E712
                .first()
                is not None
            )
            stop_active = is_act and not has_active_stop
            db.add(
                RouteStop(
                    route_id=rt.id,
                    parcel_id=p.id,
                    sequence_order=1,
                    stop_type=RouteStopType.PICKUP,
                    priority=StopPriority.NORMAL,
                    status=RouteStopStatus.COMPLETED if rstatus != RouteStatus.PLANNED else RouteStopStatus.PENDING,
                    is_active=False,
                    location_name=f"{b.city} Sender Point",
                    address=p.sender_address,
                    latitude=lat1,
                    longitude=lng1,
                    coordinate_source=CoordinateSource.VERIFIED_GPS,
                    confidence=0.95,
                    verification_status=CoordinateVerificationStatus.VERIFIED,
                    distance_from_prev_km=0.0,
                    eta_minutes_from_start=8.0,
                )
            )
            db.add(
                RouteStop(
                    route_id=rt.id,
                    parcel_id=p.id,
                    sequence_order=2,
                    stop_type=RouteStopType.DELIVERY,
                    priority=StopPriority.HIGH,
                    status=RouteStopStatus.EN_ROUTE if stop_active else RouteStopStatus.COMPLETED,
                    is_active=stop_active,
                    location_name=f"{dst_city} Delivery Point",
                    address=p.receiver_address,
                    latitude=lat2,
                    longitude=lng2,
                    coordinate_source=CoordinateSource.VERIFIED_GEOCODING,
                    confidence=0.92,
                    verification_status=CoordinateVerificationStatus.VERIFIED,
                    distance_from_prev_km=14.5,
                    eta_minutes_from_start=32.0,
                )
            )
            db.add(
                RouteRevision(
                    route_id=rt.id,
                    revision_number=1,
                    previous_geometry=geom,
                    updated_geometry=geom,
                    recalculation_reason="Dynamic traffic bypass near NH-44 Virudhunagar junction",
                    trigger_source="OSRM_REROUTE",
                    previous_distance_km=16.8,
                    updated_distance_km=14.5,
                    previous_eta_min=38.0,
                    updated_eta_min=32.0,
                    created_by_id=ag.id,
                )
            )
            db.add(
                RouteAlert(
                    organization_id=rt.organization_id,
                    route_id=rt.id,
                    driver_id=ag.id,
                    alert_type=RouteAlertType.LATE if i % 3 == 0 else RouteAlertType.OFF_ROUTE,
                    severity=AlertSeverity.WARNING if i % 2 == 0 else AlertSeverity.INFO,
                    message=f"Advisory checkpoint alert on {rt.route_code} near {dst_city}",
                    is_resolved=(i % 2 == 1),
                    resolved_at=now if i % 2 == 1 else None,
                )
            )
            for hop in range(2):
                db.add(
                    DriverLocation(
                        organization_id=rt.organization_id,
                        driver_id=ag.id,
                        route_id=rt.id,
                        latitude=round(lat1 + (lat2 - lat1) * (0.3 * (hop + 1)), 6),
                        longitude=round(lng1 + (lng2 - lng1) * (0.3 * (hop + 1)), 6),
                        matched_latitude=round(lat1 + (lat2 - lat1) * (0.3 * (hop + 1)), 6),
                        matched_longitude=round(lng1 + (lng2 - lng1) * (0.3 * (hop + 1)), 6),
                        speed_kmh=38.0 + hop * 4.0,
                        heading=115.0,
                        accuracy_m=6.5,
                        battery_pct=84.0,
                        is_charging=False,
                        telemetry_source="GPS_HARDWARE",
                        is_simulated=False,
                        recorded_at=now - timedelta(minutes=15 - hop * 5),
                    )
                )
            db.add(
                GeofenceEvent(
                    organization_id=rt.organization_id,
                    parcel_id=p.id,
                    route_id=rt.id,
                    agent_id=ag.id,
                    event_type="ARRIVED_ORIGIN_GEOFENCE",
                    latitude=lat1,
                    longitude=lng1,
                    distance_to_target_m=42.0,
                    geofence_radius_m=150.0,
                )
            )
        db.commit()

        routes = db.query(DeliveryRoute).order_by(DeliveryRoute.id).all()

        # Firebase Tracking Sessions & FCM Device Tokens
        fts_cnt = db.query(FirebaseTrackingSession).count()
        for i in range(fts_cnt, target):
            rt = routes[i % len(routes)]
            p = parcels[i % len(parcels)]
            skey = f"vnr-sess-{rt.id}-{i + 1:02d}"
            if db.query(FirebaseTrackingSession).filter(FirebaseTrackingSession.session_key == skey).first():
                continue
            status_val = "ACTIVE" if rt.status in (RouteStatus.DISPATCHED, RouteStatus.IN_PROGRESS) else "ENDED"
            rtdb_path = f"/active_tracking/{rt.organization_id}/{skey}"
            sess = FirebaseTrackingSession(
                session_key=skey,
                organization_id=rt.organization_id,
                route_id=rt.id,
                parcel_id=p.id,
                tracking_number=p.tracking_number,
                agent_user_id=rt.driver_id or agents[0].id,
                customer_user_id=p.customer_id or (customers[0].id if customers else None),
                status=status_val,
                rtdb_path=rtdb_path,
                update_interval_seconds=30,
                is_simulated=False,
                expires_at=now + timedelta(hours=10),
                ended_at=None if status_val == "ACTIVE" else now - timedelta(minutes=10),
                last_ping_at=now - timedelta(minutes=2),
                last_latitude=rt.current_latitude or 9.5872,
                last_longitude=rt.current_longitude or 77.9514,
                last_accuracy_m=7.5,
            )
            db.add(sess)
            if sync_firebase_rtdb and status_val == "ACTIVE":
                _write_rtdb(
                    "set",
                    rtdb_path,
                    {
                        "session_key": skey,
                        "route_code": rt.route_code,
                        "tracking_number": p.tracking_number,
                        "latitude": float(rt.current_latitude or 9.5872),
                        "longitude": float(rt.current_longitude or 77.9514),
                        "speed_kmh": 38.5,
                        "timestamp_ms": int(now.timestamp() * 1000),
                        "status": "ACTIVE",
                        "is_simulated": False,
                    },
                )

        fcm_cnt = db.query(FCMDeviceToken).count()
        token_users = (agents[:5] + customers[:5] + [superadmin])[:target]
        for i in range(fcm_cnt, target):
            tok = f"vnr-demo-fcm-device-token-{i + 1:03d}"
            if db.query(FCMDeviceToken).filter(FCMDeviceToken.token == tok).first():
                continue
            u = token_users[i % len(token_users)]
            db.add(
                FCMDeviceToken(
                    user_id=u.id,
                    organization_id=u.organization_id,
                    token=tok,
                    device_platform="WEB" if i % 2 == 0 else "ANDROID",
                    device_label=f"Virudhunagar Ops Device #{i + 1}",
                    is_active=True,
                    last_seen_at=now - timedelta(minutes=i * 5),
                )
            )
        db.commit()

        # 4. Pickup Requests, GPFD Dispatch & Shipment Journeys
        pr_cnt = db.query(PickupRequest).count()
        used_pr_parcels = {r[0] for r in db.query(PickupRequest.parcel_id).all()}
        cand_pr_parcels = [p for p in parcels if p.id not in used_pr_parcels]
        for i in range(max(0, target - pr_cnt)):
            if i >= len(cand_pr_parcels):
                break
            p = cand_pr_parcels[i]
            ag = agents[i % len(agents)]
            veh = vehicles[i % len(vehicles)]
            lat, lng = VNR_COORDS[i % len(VNR_COORDS)][1], VNR_COORDS[i % len(VNR_COORDS)][2]
            pr = PickupRequest(
                organization_id=org_id_of(p),
                parcel_id=p.id,
                selected_branch_id=p.origin_branch_id or branches[0].id,
                branch_selection_reason="Nearest verified Virudhunagar hub within service area",
                sender_latitude=p.origin_latitude or lat,
                sender_longitude=p.origin_longitude or lng,
                pickup_window_start=now - timedelta(hours=2),
                pickup_window_end=now + timedelta(hours=2),
                status="ASSIGNED" if i % 2 == 0 else "COMPLETED",
                assigned_agent_id=ag.id,
                assigned_vehicle_id=veh.id,
                current_search_radius_km=2.0,
                attempt_count=1,
                idempotency_key=f"vnr-pr-{p.id}",
            )
            db.add(pr)
            db.flush()
            db.add(
                AssignmentOffer(
                    organization_id=org_id_of(p),
                    pickup_request_id=pr.id,
                    parcel_id=p.id,
                    agent_id=ag.id,
                    vehicle_id=veh.id,
                    offer_type="PICKUP_HIST",
                    score=91.5 - i,
                    pickup_eta_min=11.0,
                    sender_to_branch_min=16.0,
                    workload_score=85.0,
                    capacity_score=95.0,
                    reliability_score=98.0,
                    distance_km=2.1,
                    status="ACCEPTED",
                    responded_at=now - timedelta(minutes=25),
                )
            )
        db.commit()

        dr_cnt = db.query(DispatchRequest).count()
        for i in range(dr_cnt, target):
            p = parcels[(i + 5) % len(parcels)]
            ag = agents[i % len(agents)]
            veh = vehicles[i % len(vehicles)]
            req_key = f"vnr-dr-{i + 1:03d}"
            if db.query(DispatchRequest).filter(DispatchRequest.idempotency_key == req_key).first():
                continue
            dr = DispatchRequest(
                parcel_id=p.id,
                organization_id=org_id_of(p),
                origin_branch_id=p.origin_branch_id or branches[0].id,
                assignment_type="PICKUP_ARCHIVE",
                pickup_latitude=p.origin_latitude or 9.5872,
                pickup_longitude=p.origin_longitude or 77.9514,
                dispatch_status="COMPLETED" if i < 7 else "ESCALATED_MANUAL",
                current_search_radius_m=3000,
                current_wave_number=1,
                attempt_count=1,
                winning_agent_id=ag.id if i < 7 else None,
                decision_summary="GPFD weighted scoring selected lowest-workload Virudhunagar agent",
                idempotency_key=req_key,
                finalized_at=now - timedelta(minutes=20),
            )
            db.add(dr)
            db.flush()
            db.add(
                DispatchOffer(
                    dispatch_request_id=dr.id,
                    parcel_id=p.id,
                    agent_user_id=ag.id,
                    organization_id=org_id_of(p),
                    branch_id=p.origin_branch_id,
                    eligible_vehicle_id=veh.id,
                    wave_number=1,
                    straight_line_distance_m=1450.0,
                    road_distance_m=1890.0,
                    pickup_eta_seconds=420.0,
                    eta_source="OSRM",
                    is_degraded_estimate=False,
                    workload_snapshot=1,
                    idle_time_snapshot_seconds=1800.0,
                    fairness_snapshot_rate=0.92,
                    eta_score=0.88,
                    workload_score=0.90,
                    idle_score=0.85,
                    fairness_score=0.92,
                    decision_score=0.89,
                    offer_status="CONFIRMED" if i < 7 else "EXPIRED",
                    expires_at=now + timedelta(minutes=10),
                    responded_at=now - timedelta(minutes=18),
                )
            )
            db.add(
                DispatchJob(
                    dispatch_request_id=dr.id,
                    job_type="EVALUATE_OFFER_WAVE",
                    status="COMPLETED",
                    scheduled_at=now - timedelta(minutes=25),
                    attempt_count=1,
                    idempotency_key=f"vnr-dj-{i + 1:03d}",
                )
            )
            db.add(
                DispatchOutboxEvent(
                    organization_id=org_id_of(p),
                    target_user_id=ag.id,
                    dispatch_request_id=dr.id,
                    event_type="DISPATCH_EVALUATION_RECORDED",
                    payload_json=json.dumps({"parcel_id": p.id, "tracking_number": p.tracking_number}),
                    status="PUBLISHED",
                    published_at=now - timedelta(minutes=19),
                )
            )
        db.commit()

        ads_cnt = db.query(AgentDispatchStatistics).count()
        used_ads_agents = {r[0] for r in db.query(AgentDispatchStatistics.agent_user_id).all()}
        cand_ads = [a for a in agents if a.id not in used_ads_agents]
        for i in range(max(0, target - ads_cnt)):
            if i >= len(cand_ads):
                break
            ag = cand_ads[i]
            db.add(
                AgentDispatchStatistics(
                    agent_user_id=ag.id,
                    organization_id=ag.organization_id or orgs[0].id,
                    recent_available_working_seconds=14400.0,
                    recent_confirmed_assignments=3 + (i % 4),
                    recent_completed_assignments=2 + (i % 4),
                    last_confirmed_assignment_at=now - timedelta(hours=i + 1),
                    available_waiting_seconds=1200.0,
                    current_workload=i % 3,
                )
            )

        sj_cnt = db.query(ShipmentJourney).count()
        used_sj_parcels = {r[0] for r in db.query(ShipmentJourney.parcel_id).all()}
        cand_sj = [p for p in parcels if p.id not in used_sj_parcels]
        for i in range(max(0, target - sj_cnt)):
            if i >= len(cand_sj):
                break
            p = cand_sj[i]
            sj = ShipmentJourney(
                organization_id=org_id_of(p),
                parcel_id=p.id,
                origin_branch_id=p.origin_branch_id,
                dest_branch_id=p.dest_branch_id,
                bypass_hub=False,
                current_leg_sequence=1,
                journey_status="ACTIVE",
            )
            db.add(sj)
            db.flush()
            db.add(
                ShipmentLeg(
                    journey_id=sj.id,
                    organization_id=org_id_of(p),
                    sequence_order=1,
                    leg_type="PICKUP_TO_ORIGIN_BRANCH",
                    source_label=p.sender_city or "Sivakasi",
                    source_lat=p.origin_latitude or 9.4533,
                    source_lng=p.origin_longitude or 77.7980,
                    dest_label=p.receiver_city or "Virudhunagar",
                    dest_lat=p.dest_latitude or 9.5872,
                    dest_lng=p.dest_longitude or 77.9514,
                    assigned_agent_id=agents[i % len(agents)].id,
                    assigned_vehicle_id=vehicles[i % len(vehicles)].id,
                    estimated_distance_km=18.5,
                    estimated_duration_min=34.0,
                    status="COMPLETED" if i % 2 == 0 else "IN_PROGRESS",
                )
            )
        db.commit()

        # 5. Custody, Attempts, Confirmation Sessions, POD, Linehaul Bags & Discrepancies
        ch_cnt = db.query(CustodyHandover).count()
        for i in range(ch_cnt, target):
            p = parcels[i % len(parcels)]
            code = f"HND-VNR-{i + 1:04d}"
            if db.query(CustodyHandover).filter(CustodyHandover.handover_code == code).first():
                continue
            ag = agents[i % len(agents)]
            mgr = managers[i % len(managers)]
            db.add(
                CustodyHandover(
                    organization_id=org_id_of(p),
                    parcel_id=p.id,
                    branch_id=p.origin_branch_id or branches[0].id,
                    vehicle_id=vehicles[i % len(vehicles)].id,
                    handover_type=f"SENDER_TO_AGENT_{i + 1:02d}",
                    status="CONFIRMED",
                    handover_code=code,
                    initiated_by_id=ag.id,
                    received_by_id=mgr.id,
                    qr_verified=True,
                    latitude=p.origin_latitude or 9.5872,
                    longitude=p.origin_longitude or 77.9514,
                    confirmed_at=now - timedelta(hours=1),
                )
            )

        da_cnt = db.query(DeliveryAttempt).count()
        for i in range(da_cnt, target):
            p = parcels[i % len(parcels)]
            ag = agents[i % len(agents)]
            db.add(
                DeliveryAttempt(
                    organization_id=org_id_of(p),
                    parcel_id=p.id,
                    agent_id=ag.id,
                    vehicle_id=vehicles[i % len(vehicles)].id,
                    attempt_number=1,
                    status="DELIVERED" if i % 3 != 0 else "CUSTOMER_UNAVAILABLE",
                    failure_reason=None if i % 3 != 0 else "Recipient requested evening redelivery in Sivakasi",
                    latitude=p.dest_latitude or 9.4515,
                    longitude=p.dest_longitude or 77.5535,
                    attempted_at=now - timedelta(hours=i + 1),
                )
            )

        dcs_cnt = db.query(DeliveryConfirmationSession).count()
        for i in range(dcs_cnt, target):
            tok = f"vnr-pod-session-{i + 1:04d}"
            if db.query(DeliveryConfirmationSession).filter(DeliveryConfirmationSession.session_token == tok).first():
                continue
            p = parcels[i % len(parcels)]
            db.add(
                DeliveryConfirmationSession(
                    organization_id=org_id_of(p),
                    parcel_id=p.id,
                    agent_id=agents[i % len(agents)].id,
                    session_token=tok,
                    otp_hash=hashlib.sha256(f"salt-{i}:123456".encode()).hexdigest(),
                    otp_salt=f"salt-{i}",
                    otp_sent_at=now - timedelta(minutes=30),
                    otp_expires_at=now + timedelta(minutes=30),
                    recipient_name=p.receiver_name,
                    signature_hash=hashlib.sha256(f"sig-{p.id}".encode()).hexdigest(),
                    verified_at=now - timedelta(minutes=10),
                    completed_at=now - timedelta(minutes=9),
                    status="COMPLETED",
                )
            )

        pod_cnt = db.query(ProofOfDelivery).count()
        for i in range(pod_cnt, target):
            p = parcels[(i + 6) % len(parcels)]
            db.add(
                ProofOfDelivery(
                    organization_id=org_id_of(p),
                    parcel_id=p.id,
                    driver_id=agents[i % len(agents)].id,
                    recipient_name=p.receiver_name,
                    signature_hash=hashlib.sha256(f"pod-{p.id}-{i}".encode()).hexdigest(),
                    latitude=p.dest_latitude or 9.4515,
                    longitude=p.dest_longitude or 77.5535,
                    otp_verified=True,
                    otp_verified_at=now - timedelta(minutes=20),
                    confirmation_method="QR_OTP_SIGNATURE",
                    delivered_at=now - timedelta(minutes=15),
                )
            )

        manifests = db.query(LinehaulManifest).order_by(LinehaulManifest.id).all()
        if len(manifests) < target:
            for i in range(len(manifests), target):
                mnum = f"MAN-VNR-EXTRA-{i + 1:03d}"
                if db.query(LinehaulManifest).filter(LinehaulManifest.manifest_number == mnum).first():
                    continue
                org = orgs[i % len(orgs)]
                obs = [b for b in branches if b.organization_id == org.id] or branches
                m = LinehaulManifest(
                    organization_id=org.id,
                    manifest_number=mnum,
                    origin_branch_id=obs[0].id,
                    dest_branch_id=obs[-1].id,
                    vehicle_id=vehicles[i % len(vehicles)].id,
                    driver_id=agents[i % len(agents)].id,
                    seal_number=f"SEAL-VNR-{i + 1:03d}",
                    status=ManifestStatus.RECONCILED,
                    expected_parcel_count=1,
                    received_parcel_count=1,
                    total_weight_kg=3.0,
                    created_by_id=superadmin.id,
                )
                db.add(m)
            db.flush()
            manifests = db.query(LinehaulManifest).order_by(LinehaulManifest.id).all()

        bag_cnt = db.query(ConsolidationBag).count()
        used_bag_parcels = {r[0] for r in db.query(BagItem.parcel_id).all()}
        cand_bag_p = [p for p in parcels if p.id not in used_bag_parcels]
        for i in range(bag_cnt, target):
            bcode = f"BAG-VNR-{i + 1:04d}"
            if db.query(ConsolidationBag).filter(ConsolidationBag.bag_code == bcode).first():
                continue
            m = manifests[i % len(manifests)]
            bag = ConsolidationBag(
                organization_id=m.organization_id,
                bag_code=bcode,
                origin_branch_id=m.origin_branch_id,
                dest_branch_id=m.dest_branch_id,
                manifest_id=m.id,
                seal_number=f"BGSEAL-{i + 1:04d}",
                status=BagStatus.IN_TRANSIT if i < 5 else BagStatus.RECEIVED,
                total_weight_kg=4.2,
                parcel_count=1 if i < len(cand_bag_p) else 0,
                created_by_id=superadmin.id,
            )
            db.add(bag)
            db.flush()
            if i < len(cand_bag_p):
                db.add(
                    BagItem(
                        bag_id=bag.id,
                        parcel_id=cand_bag_p[i].id,
                        is_active=(i < 5),
                    )
                )

        disc_cnt = db.query(TransferDiscrepancy).count()
        for i in range(disc_cnt, target):
            m = manifests[i % len(manifests)]
            db.add(
                TransferDiscrepancy(
                    organization_id=m.organization_id,
                    manifest_id=m.id,
                    parcel_id=parcels[i % len(parcels)].id,
                    discrepancy_type=DiscrepancyType.DAMAGED if i % 2 == 0 else DiscrepancyType.MISSING,
                    severity=DiscrepancySeverity.LOW if i % 2 == 0 else DiscrepancySeverity.MEDIUM,
                    status=DiscrepancyStatus.RESOLVED if i < 7 else DiscrepancyStatus.OPEN,
                    description=f"Sample Virudhunagar hub reconciliation note #{i + 1}",
                    reported_by_id=superadmin.id,
                    resolved_by_id=superadmin.id if i < 7 else None,
                    resolved_at=now if i < 7 else None,
                )
            )
        db.commit()

        # 6. Partner Ecosystem, Integrations, API Keys & Audit Logs
        pa_cnt = db.query(PartnerAgreement).count()
        for i in range(pa_cnt, target):
            s_org = orgs[i % len(orgs)]
            p_org = orgs[(i + 1) % len(orgs)]
            pa = PartnerAgreement(
                source_org_id=s_org.id,
                partner_org_id=p_org.id,
                status="ACTIVE" if i < 8 else "PENDING",
                permitted_services="STANDARD,EXPRESS",
                permitted_districts="VIRUDHUNAGAR",
                allow_hub_sharing=True,
                allow_vehicle_sharing=(i % 2 == 0),
                allow_last_mile_transfer=True,
                commission_pct=12.5,
                settlement_terms="NET_15_DAYS",
                requested_by_id=superadmin.id,
                approved_by_id=superadmin.id,
                is_demo=True,
            )
            db.add(pa)
        db.flush()
        agreements = db.query(PartnerAgreement).order_by(PartnerAgreement.id).all()

        ict_cnt = db.query(InterCompanyTransfer).count()
        for i in range(ict_cnt, target):
            tcode = f"ICT-VNR-{i + 1:04d}"
            if db.query(InterCompanyTransfer).filter(InterCompanyTransfer.transfer_code == tcode).first():
                continue
            pa = agreements[i % len(agreements)]
            p = parcels[i % len(parcels)]
            ict = InterCompanyTransfer(
                transfer_code=tcode,
                parcel_id=p.id,
                agreement_id=pa.id,
                source_org_id=pa.source_org_id,
                partner_org_id=pa.partner_org_id,
                from_branch_id=branches[i % len(branches)].id,
                to_branch_id=branches[(i + 1) % len(branches)].id,
                status="SETTLED" if i < 7 else "IN_TRANSIT",
                transfer_fee_inr=45.0,
                handover_qr_verified=True,
                is_demo=True,
            )
            db.add(ict)
            db.flush()
            db.add(
                PartnerSettlement(
                    settlement_ref=f"PSET-VNR-{i + 1:04d}",
                    transfer_id=ict.id,
                    agreement_id=pa.id,
                    source_org_id=pa.source_org_id,
                    partner_org_id=pa.partner_org_id,
                    gross_amount_inr=45.0,
                    commission_inr=5.63,
                    net_payable_inr=39.37,
                    status="SETTLED" if i < 7 else "PENDING",
                    approved_by_id=superadmin.id,
                    approved_at=now,
                    is_demo=True,
                )
            )

        ext_cnt = db.query(ExternalIntegration).count()
        for i in range(ext_cnt, target):
            ei = ExternalIntegration(
                organization_id=orgs[i % len(orgs)].id,
                provider_name=f"VNR-Carrier-Webhook-{i + 1:02d}",
                base_url=f"https://sandbox-carrier-{i + 1}.example.invalid/webhook",
                auth_scheme="HMAC_SHA256",
                is_active=True,
                sync_direction="BIDIRECTIONAL",
                last_synced_at=now - timedelta(minutes=i * 10),
            )
            db.add(ei)
            db.flush()
            db.add(
                IntegrationSyncLog(
                    integration_id=ei.id,
                    organization_id=ei.organization_id,
                    idempotency_key=f"vnr-sync-{i + 1:04d}",
                    entity_type="PARCEL_STATUS",
                    external_reference=f"EXT-{i + 1:04d}",
                    internal_reference=parcels[i % len(parcels)].tracking_number,
                    status="SUCCESS",
                )
            )

        key_cnt = db.query(ApiKey).count()
        for i in range(key_cnt, target):
            db.add(
                ApiKey(
                    organization_id=orgs[i % len(orgs)].id,
                    key_prefix=f"lf_vnr_{i + 1:02d}",
                    hashed_key=hashlib.sha256(f"demo-key-{i}".encode()).hexdigest(),
                    name=f"Virudhunagar Partner Key #{i + 1}",
                    is_active=True,
                    expires_at=now + timedelta(days=90),
                )
            )

        al_cnt = db.query(AuditLog).count()
        for i in range(al_cnt, target):
            db.add(
                AuditLog(
                    organization_id=orgs[i % len(orgs)].id,
                    actor_id=superadmin.id,
                    actor_role=superadmin.role.value,
                    action="PROTOTYPE_VERIFICATION_EVENT",
                    resource_type="PARCEL",
                    resource_id=str(parcels[i % len(parcels)].id),
                    details=json.dumps({"district": "VIRUDHUNAGAR", "sample_seq": i + 1}),
                    ip_address="127.0.0.1",
                )
            )
        db.commit()

        # 7. Invoices, Payments, Attempts, COD, Cash, Remittances, Refunds, Credit Notes, Expenses, Settlements, Reconciliation
        inv_parcels = {r[0] for r in db.query(Invoice.parcel_id).all()}
        cand_inv_p = [p for p in parcels if p.id not in inv_parcels]
        inv_cnt = db.query(Invoice).count()
        for i in range(max(0, target - inv_cnt)):
            if i >= len(cand_inv_p):
                break
            p = cand_inv_p[i]
            inum = f"INV-VNR-SAMP-{p.id:04d}"
            if db.query(Invoice).filter(Invoice.invoice_number == inum).first():
                continue
            inv = Invoice(
                invoice_number=inum,
                organization_id=org_id_of(p),
                parcel_id=p.id,
                customer_id=p.customer_id,
                subtotal_inr=160.0,
                tax_inr=28.80,
                total_inr=188.80,
                payment_method="UPI" if i % 2 == 0 else "CASH",
                status="PAID",
                issued_at=now - timedelta(days=1),
                paid_at=now - timedelta(hours=12),
                is_demo=True,
                currency="INR",
                invoice_type="TAX_INVOICE",
                accounting_period=now.strftime("%Y-%m"),
                cgst_amount=Decimal("14.40"),
                sgst_amount=Decimal("14.40"),
                igst_amount=Decimal("0.00"),
                discount_amount=Decimal("0.00"),
                additional_charges=Decimal("0.00"),
                cod_amount=Decimal("0.00"),
            )
            db.add(inv)
        db.commit()

        pay_cnt = db.query(Payment).count()
        for i in range(pay_cnt, target):
            p = parcels[(i + 6) % len(parcels)]
            pref = f"PAY-VNR-SAMP-{i + 1:04d}"
            if db.query(Payment).filter(Payment.payment_ref == pref).first():
                continue
            pay = Payment(
                payment_ref=pref,
                parcel_id=p.id,
                organization_id=org_id_of(p),
                customer_id=p.customer_id,
                provider="SANDBOX",
                payment_method="UPI",
                currency="INR",
                expected_amount=Decimal("188.80"),
                authorized_amount=Decimal("188.80"),
                captured_amount=Decimal("188.80"),
                refunded_amount=Decimal("0.00"),
                status="CAPTURED",
                idempotency_key=f"vnr-pay-{i + 1:04d}",
                is_demo=True,
                authorized_at=now - timedelta(hours=6),
                captured_at=now - timedelta(hours=6),
            )
            db.add(pay)
        db.commit()

        payments = db.query(Payment).order_by(Payment.id).all()
        invoices = db.query(Invoice).order_by(Invoice.id).all()

        pa_att_cnt = db.query(PaymentAttempt).count()
        for i in range(pa_att_cnt, target):
            pay = payments[i % len(payments)]
            db.add(
                PaymentAttempt(
                    payment_id=pay.id,
                    attempt_number=1,
                    provider=pay.provider,
                    payment_method=pay.payment_method,
                    amount=pay.expected_amount,
                    currency="INR",
                    status="CAPTURED",
                    provider_reference=f"SBX-TXN-{pay.id}-{i + 1}",
                )
            )
            ev_id = f"sbx-evt-{pay.id}-{i + 1}"
            db.add(
                PaymentProviderEvent(
                    provider=pay.provider,
                    external_event_id=ev_id,
                    event_type="payment.captured",
                    payment_id=pay.id,
                    signature_valid=True,
                    payload_sha256=hashlib.sha256(ev_id.encode()).hexdigest(),
                    payload_json=json.dumps({"payment_id": pay.id, "status": "CAPTURED"}),
                    processing_status="PROCESSED",
                    processed_at=now,
                )
            )

        rem_cnt = db.query(CashRemittance).count()
        for i in range(rem_cnt, target):
            rref = f"REM-VNR-{i + 1:04d}"
            if db.query(CashRemittance).filter(CashRemittance.remittance_ref == rref).first():
                continue
            b = branches[i % len(branches)]
            ag = agents[i % len(agents)]
            db.add(
                CashRemittance(
                    remittance_ref=rref,
                    organization_id=b.organization_id,
                    branch_id=b.id,
                    agent_id=ag.id,
                    received_by_id=superadmin.id,
                    currency="INR",
                    declared_shipping_cash=Decimal("188.80"),
                    declared_cod_cash=Decimal("450.00"),
                    declared_total=Decimal("638.80"),
                    verified_total=Decimal("638.80"),
                    variance_amount=Decimal("0.00"),
                    status="VERIFIED",
                    is_demo=True,
                    submitted_at=now - timedelta(hours=3),
                    acknowledged_at=now - timedelta(hours=2),
                )
            )
        db.flush()
        remittances = db.query(CashRemittance).order_by(CashRemittance.id).all()

        cod_parcels = {r[0] for r in db.query(CODCollection.parcel_id).all()}
        cand_cod = [p for p in parcels if p.id not in cod_parcels]
        cod_cnt = db.query(CODCollection).count()
        for i in range(max(0, target - cod_cnt)):
            if i >= len(cand_cod):
                break
            p = cand_cod[i]
            db.add(
                CODCollection(
                    cod_ref=f"COD-VNR-{p.id:04d}",
                    parcel_id=p.id,
                    organization_id=org_id_of(p),
                    branch_id=p.dest_branch_id or branches[0].id,
                    collected_by_id=agents[i % len(agents)].id,
                    currency="INR",
                    expected_merchant_cod_amount=Decimal("450.00"),
                    collected_merchant_cod_amount=Decimal("450.00"),
                    expected_shipping_amount=Decimal("65.00"),
                    collected_shipping_amount=Decimal("65.00"),
                    payment_mode="CASH",
                    receipt_number=f"COD-RCPT-{p.id:04d}",
                    status="COLLECTED",
                    remittance_id=remittances[i % len(remittances)].id,
                    is_demo=True,
                    collected_at=now - timedelta(hours=4),
                )
            )

        cc_cnt = db.query(CashCollection).count()
        for i in range(cc_cnt, target):
            p = parcels[i % len(parcels)]
            db.add(
                CashCollection(
                    collection_ref=f"CASH-VNR-{i + 1:04d}",
                    parcel_id=p.id,
                    organization_id=org_id_of(p),
                    branch_id=p.origin_branch_id or branches[0].id,
                    collected_by_id=agents[i % len(agents)].id,
                    collection_stage="PICKUP",
                    currency="INR",
                    expected_shipping_amount=Decimal("188.80"),
                    collected_shipping_amount=Decimal("188.80"),
                    receipt_number=f"CASH-RCPT-{i + 1:04d}",
                    status="COLLECTED",
                    remittance_id=remittances[i % len(remittances)].id,
                    is_demo=True,
                    collected_at=now - timedelta(hours=5),
                )
            )

        ref_cnt = db.query(Refund).count()
        for i in range(ref_cnt, target):
            pay = payments[i % len(payments)]
            inv = invoices[i % len(invoices)]
            rref = f"REF-VNR-{i + 1:04d}"
            if db.query(Refund).filter(Refund.refund_ref == rref).first():
                continue
            cn = CreditNote(
                credit_note_number=f"CN-VNR-{i + 1:04d}",
                invoice_id=inv.id,
                organization_id=inv.organization_id,
                parcel_id=inv.parcel_id,
                reason="Sample overcharge / return credit note in Virudhunagar prototype",
                currency="INR",
                subtotal_amount=Decimal("25.00"),
                tax_amount=Decimal("4.50"),
                total_amount=Decimal("29.50"),
                status="ISSUED",
                issued_by_id=superadmin.id,
                is_demo=True,
                issued_at=now - timedelta(hours=2),
            )
            db.add(cn)
            db.flush()
            db.add(
                Refund(
                    refund_ref=rref,
                    payment_id=pay.id,
                    parcel_id=pay.parcel_id,
                    organization_id=pay.organization_id,
                    requested_by_id=superadmin.id,
                    approved_by_id=superadmin.id,
                    currency="INR",
                    requested_amount=Decimal("29.50"),
                    approved_amount=Decimal("29.50"),
                    reason="Sample partial shipping fee adjustment",
                    trigger_type="CUSTOMER_REQUEST",
                    status="COMPLETED",
                    requires_maker_checker=True,
                    credit_note_id=cn.id,
                    idempotency_key=f"vnr-ref-{i + 1:04d}",
                    is_demo=True,
                    requested_at=now - timedelta(hours=2),
                    approved_at=now - timedelta(hours=1),
                    completed_at=now - timedelta(minutes=30),
                )
            )

        exp_cnt = db.query(Expense).count()
        for i in range(exp_cnt, target):
            eref = f"EXP-VNR-{i + 1:04d}"
            if db.query(Expense).filter(Expense.expense_ref == eref).first():
                continue
            b = branches[i % len(branches)]
            db.add(
                Expense(
                    expense_ref=eref,
                    organization_id=b.organization_id,
                    branch_id=b.id,
                    vehicle_id=vehicles[i % len(vehicles)].id,
                    driver_id=agents[i % len(agents)].id,
                    category="FUEL" if i % 2 == 0 else "HUB_HANDLING",
                    currency="INR",
                    amount=Decimal("450.00"),
                    tax_amount=Decimal("0.00"),
                    total_amount=Decimal("450.00"),
                    description=f"Virudhunagar corridor diesel & dispatch expense #{i + 1}",
                    status="APPROVED",
                    recorded_by_id=superadmin.id,
                    approved_by_id=superadmin.id,
                    is_demo=True,
                    incurred_at=now - timedelta(days=i % 5 + 1),
                )
            )

        cs_cnt = db.query(CompanySettlement).count()
        cod_list = db.query(CODCollection).order_by(CODCollection.id).all()
        for i in range(cs_cnt, target):
            snum = f"CSET-VNR-{i + 1:04d}"
            if db.query(CompanySettlement).filter(CompanySettlement.settlement_number == snum).first():
                continue
            org = orgs[i % len(orgs)]
            cs = CompanySettlement(
                settlement_number=snum,
                organization_id=org.id,
                period_start=now - timedelta(days=14),
                period_end=now,
                currency="INR",
                gross_shipping_revenue=Decimal("3200.00"),
                platform_commission=Decimal("320.00"),
                payment_gateway_fees=Decimal("45.00"),
                tax_withheld=Decimal("32.00"),
                refunds_deducted=Decimal("29.50"),
                cod_collected_amount=Decimal("450.00"),
                cod_payable_to_merchants=Decimal("450.00"),
                net_payout_amount=Decimal("2773.50"),
                status="SETTLED" if i < 7 else "APPROVED",
                prepared_by_id=superadmin.id,
                approved_by_id=superadmin.id,
                is_demo=True,
                approved_at=now - timedelta(days=1),
                settled_at=now if i < 7 else None,
            )
            db.add(cs)
            db.flush()
            db.add(
                CompanySettlementLine(
                    settlement_id=cs.id,
                    parcel_id=parcels[i % len(parcels)].id,
                    payment_id=payments[i % len(payments)].id,
                    cod_collection_id=cod_list[i % len(cod_list)].id if cod_list else None,
                    line_type="SHIPPING_REVENUE",
                    gross_amount=Decimal("188.80"),
                    commission_amount=Decimal("18.88"),
                    tax_amount=Decimal("28.80"),
                    net_amount=Decimal("141.12"),
                    description=f"Settlement line for {org.name} Virudhunagar batch #{i + 1}",
                )
            )

        rec_cnt = db.query(ReconciliationRecord).count()
        for i in range(rec_cnt, target):
            rref = f"RECON-VNR-{i + 1:04d}"
            if db.query(ReconciliationRecord).filter(ReconciliationRecord.reconciliation_ref == rref).first():
                continue
            b = branches[i % len(branches)]
            db.add(
                ReconciliationRecord(
                    reconciliation_ref=rref,
                    organization_id=b.organization_id,
                    branch_id=b.id,
                    reconciliation_type="DAILY_CASH_COD",
                    period_start=now - timedelta(days=1),
                    period_end=now,
                    currency="INR",
                    expected_amount=Decimal("1250.00"),
                    actual_amount=Decimal("1250.00"),
                    variance_amount=Decimal("0.00"),
                    status="MATCHED",
                    performed_by_id=superadmin.id,
                    resolved_by_id=superadmin.id,
                    is_demo=True,
                    resolved_at=now,
                )
            )
        db.commit()

        # 8. Notifications, Preferences, Templates, Delivery Attempts, Outbox, Jobs, Exceptions, Webhooks
        notif_cnt = db.query(NotificationRecord).count()
        for i in range(notif_cnt, max(target, 12)):
            p = parcels[i % len(parcels)]
            u = customers[i % len(customers)] if customers else superadmin
            n = NotificationRecord(
                organization_id=org_id_of(p),
                target_user_id=u.id,
                branch_id=p.origin_branch_id,
                parcel_id=p.id,
                recipient_phone=u.phone,
                recipient_email=u.email,
                channel=NotificationChannel.IN_APP if i % 2 == 0 else NotificationChannel.WEB_PUSH,
                category="PARCEL_LIFECYCLE",
                severity="INFO",
                language="ta" if i % 3 == 0 else "en",
                title=f"Parcel {p.tracking_number} Update",
                message_body=f"Your Virudhunagar shipment {p.tracking_number} is progressing cleanly.",
                dedup_key=f"vnr-notif-samp-{i + 1:04d}",
                is_read=(i < 4),
                status=NotificationStatus.DELIVERED if i % 2 == 0 else NotificationStatus.SENT,
                provider=NotificationProvider.CONSOLE if i % 2 == 0 else NotificationProvider.FCM,
                attempt_count=1,
                sent_at=now - timedelta(minutes=i * 5),
                delivered_at=now - timedelta(minutes=i * 5) if i % 2 == 0 else None,
            )
            db.add(n)
            db.flush()
            db.add(
                NotificationDeliveryAttempt(
                    notification_id=n.id,
                    attempt_number=1,
                    channel=n.channel.value,
                    provider=n.provider.value,
                    status=n.status.value,
                    latency_ms=42.5,
                    http_status_code=200,
                )
            )

        np_cnt = db.query(NotificationPreference).count()
        pref_users = customers + agents
        used_pref_u = {r[0] for r in db.query(NotificationPreference.user_id).all()}
        cand_pref_u = [u for u in pref_users if u.id not in used_pref_u]
        for i in range(max(0, target - np_cnt)):
            if i >= len(cand_pref_u):
                break
            db.add(
                NotificationPreference(
                    user_id=cand_pref_u[i].id,
                    preferred_language="ta" if i % 3 == 0 else "en",
                    in_app_enabled=True,
                    email_enabled=True,
                    sms_enabled=True,
                    web_push_enabled=True,
                    n8n_enabled=False,
                )
            )

        tpl_cnt = db.query(NotificationTemplate).count()
        for i in range(tpl_cnt, target):
            db.add(
                NotificationTemplate(
                    template_code=f"VNR_TPL_{i + 1:02d}",
                    language="ta" if i % 2 == 0 else "en",
                    version=1,
                    channel="IN_APP",
                    title_template="Shipment {tracking_number} Update",
                    body_template="Virudhunagar courier shipment {tracking_number} status updated to {status}.",
                    is_active=True,
                )
            )

        dob_cnt = db.query(DomainOutboxEvent).count()
        for i in range(dob_cnt, target):
            p = parcels[i % len(parcels)]
            db.add(
                DomainOutboxEvent(
                    event_id=f"evt-vnr-{i + 1:04d}",
                    event_type="PARCEL_STATUS_CHANGED",
                    schema_version="1.0",
                    aggregate_type="PARCEL",
                    aggregate_id=str(p.id),
                    organization_id=org_id_of(p),
                    branch_id=p.origin_branch_id,
                    target_user_id=p.customer_id,
                    tracking_number=p.tracking_number,
                    idempotency_key=f"vnr-ob-{i + 1:04d}",
                    payload_json=json.dumps({"tracking_number": p.tracking_number, "district": "VIRUDHUNAGAR"}),
                    status="PUBLISHED",
                    attempt_count=1,
                    next_attempt_at=now,
                    published_at=now - timedelta(minutes=10),
                )
            )

        pbj_cnt = db.query(PlatformBackgroundJob).count()
        for i in range(pbj_cnt, target):
            p = parcels[i % len(parcels)]
            db.add(
                PlatformBackgroundJob(
                    job_type="OUTBOX_DISPATCH",
                    priority=5,
                    organization_id=org_id_of(p),
                    branch_id=p.origin_branch_id,
                    parcel_id=p.id,
                    payload_json=json.dumps({"sample": i + 1}),
                    status="COMPLETED",
                    scheduled_at=now - timedelta(minutes=20),
                    attempt_count=1,
                    idempotency_key=f"vnr-pbj-{i + 1:04d}",
                    completed_at=now - timedelta(minutes=19),
                )
            )

        exc_cnt = db.query(OperationalException).count()
        for i in range(exc_cnt, target):
            p = parcels[i % len(parcels)]
            db.add(
                OperationalException(
                    organization_id=org_id_of(p),
                    branch_id=p.origin_branch_id,
                    parcel_id=p.id,
                    exception_type="WEATHER_OR_TRAFFIC_DELAY",
                    severity="MEDIUM" if i % 2 == 0 else "LOW",
                    status="RESOLVED" if i < 6 else "OPEN",
                    dedup_key=f"vnr-exc-{i + 1:04d}",
                    title=f"Sivakasi-Sattur Highway Checkpoint Delay #{i + 1}",
                    description="Sample exception tracking corridor congestion in Virudhunagar prototype.",
                    assigned_to_id=managers[i % len(managers)].id,
                    resolved_by_id=superadmin.id if i < 6 else None,
                    resolved_at=now if i < 6 else None,
                )
            )

        we_cnt = db.query(WebhookEndpoint).count()
        for i in range(we_cnt, target):
            we = WebhookEndpoint(
                organization_id=orgs[i % len(orgs)].id,
                url=f"https://hooks-sandbox-{i + 1}.example.invalid/logiflows",
                secret=secrets.token_hex(16),
                event_types="PARCEL_BOOKED,PARCEL_PICKED_UP,PARCEL_DELIVERED",
                is_active=True,
            )
            db.add(we)
            db.flush()
            db.add(
                WebhookDelivery(
                    webhook_endpoint_id=we.id,
                    event_type="PARCEL_DELIVERED",
                    payload=json.dumps({"tracking_number": parcels[i % len(parcels)].tracking_number}),
                    response_status_code=200,
                    response_body='{"ok":true}',
                    attempt_count=1,
                    success=True,
                )
            )

        inv_u_cnt = db.query(AccountInvitation).count()
        for i in range(inv_u_cnt, target):
            emp = agents[i % len(agents)]
            db.add(
                AccountInvitation(
                    user_id=emp.id,
                    email=emp.email,
                    token_jti=f"vnr-invite-{i + 1:04d}-{secrets.token_hex(4)}",
                    purpose="ONBOARDING",
                    invited_by_id=superadmin.id,
                    expires_at=now + timedelta(days=7),
                    accepted_at=now - timedelta(days=1),
                )
            )
        db.commit()

        # 9. Phase 16 Machine Learning Models, Training Runs, Predictions, Alerts & Monitoring
        if train_ml and settings.ml_synthetic_permitted and db.query(MLModelRegistry).count() == 0:
            try:
                from app.ml.training import execute_training_run

                run = MLTrainingRun(
                    run_code=f"MLVNR-SAMP-{now.strftime('%Y%m%d%H%M%S')}",
                    organization_id=orgs[0].id,
                    task_type="FULL_SUITE",
                    status="QUEUED",
                    data_source="VIRUDHUNAGAR_SYNTHETIC_PROTOTYPE",
                    is_synthetic=True,
                    random_seed=1812026,
                    triggered_by_id=superadmin.id,
                )
                db.add(run)
                db.commit()
                db.refresh(run)
                execute_training_run(
                    db,
                    training_run_id=run.id,
                    actor=superadmin,
                    allow_synthetic_fallback=True,
                    synthetic_shipment_count=600,
                    allow_cross_company=False,
                    auto_activate_if_better=True,
                )
            except Exception:
                db.rollback()

        ds_cnt = db.query(MLDatasetVersion).count()
        for i in range(ds_cnt, target):
            dv = f"vnr-ds-v{i + 1}"
            if not db.query(MLDatasetVersion).filter(MLDatasetVersion.dataset_version == dv).first():
                db.add(
                    MLDatasetVersion(
                        dataset_version=dv,
                        organization_id=orgs[i % len(orgs)].id,
                        data_source="VIRUDHUNAGAR_SYNTHETIC_PROTOTYPE",
                        is_synthetic=True,
                        record_count=600,
                        shipment_count=600,
                        feature_count=14,
                        feature_schema_version="v1",
                        checksum_sha256=hashlib.sha256(dv.encode()).hexdigest(),
                        validation_status="VALID",
                        created_by_id=superadmin.id,
                    )
                )
        db.flush()
        ds_list = db.query(MLDatasetVersion).order_by(MLDatasetVersion.id).all()

        run_cnt = db.query(MLTrainingRun).count()
        for i in range(run_cnt, target):
            rc = f"MLRUN-VNR-{i + 1:03d}"
            if not db.query(MLTrainingRun).filter(MLTrainingRun.run_code == rc).first():
                db.add(
                    MLTrainingRun(
                        run_code=rc,
                        organization_id=orgs[i % len(orgs)].id,
                        dataset_version_id=ds_list[i % len(ds_list)].id,
                        task_type="ETA_REGRESSION" if i % 2 == 0 else "DELAY_RISK_CLASSIFICATION",
                        status="COMPLETED",
                        data_source="VIRUDHUNAGAR_SYNTHETIC_PROTOTYPE",
                        is_synthetic=True,
                        train_count=420,
                        val_count=90,
                        test_count=90,
                        duration_seconds=2.4,
                        triggered_by_id=superadmin.id,
                        started_at=now - timedelta(minutes=10),
                        completed_at=now - timedelta(minutes=9),
                    )
                )
        db.flush()
        runs = db.query(MLTrainingRun).order_by(MLTrainingRun.id).all()

        # Maintain unique partial index on is_active=True by seeding historical candidate versions (is_active=False)
        mod_cnt = db.query(MLModelRegistry).count()
        for i in range(mod_cnt, target):
            db.add(
                MLModelRegistry(
                    model_name=f"vnr_candidate_eta_{i + 1}",
                    model_version=f"v1.{i + 1}.0",
                    task_type="ETA_REGRESSION" if i % 2 == 0 else "DELAY_RISK",
                    scope_organization_id=orgs[i % len(orgs)].id,
                    algorithm="HistGradientBoosting",
                    training_run_id=runs[i % len(runs)].id,
                    dataset_version_id=ds_list[i % len(ds_list)].id,
                    data_source="VIRUDHUNAGAR_SYNTHETIC_PROTOTYPE",
                    is_synthetic=True,
                    training_record_count=600,
                    feature_schema_version="v1",
                    status="ARCHIVED",
                    is_active=False,
                    beats_baseline=True,
                )
            )
        ai_cnt = db.query(AIModelRegistry).count()
        for i in range(ai_cnt, target):
            db.add(
                AIModelRegistry(
                    model_key=f"vnr-eta-model-{i + 1:02d}",
                    version=f"1.{i + 1}.0",
                    algorithm_name="GradientBoostingRegressor",
                    training_records_count=600,
                    mae_metric=8.4,
                    is_synthetic_data=True,
                    is_active=(i == 0),
                    created_by_id=superadmin.id,
                )
            )
        db.flush()
        ml_mods = db.query(MLModelRegistry).order_by(MLModelRegistry.id).all()

        pred_cnt = db.query(MLShipmentPrediction).count()
        for i in range(pred_cnt, target):
            p = parcels[i % len(parcels)]
            sp = MLShipmentPrediction(
                parcel_id=p.id,
                organization_id=org_id_of(p),
                branch_id=p.origin_branch_id,
                prediction_type="COMBINED_ETA_AND_DELAY",
                shipment_stage="IN_TRANSIT",
                predicted_duration_seconds=3600.0 + i * 300.0,
                predicted_delivery_at=now + timedelta(hours=3 + (i % 4)),
                uncertainty_low_at=now + timedelta(hours=2),
                uncertainty_high_at=now + timedelta(hours=5),
                confidence_level=0.90,
                delay_probability=round(0.18 + (i % 5) * 0.14, 2),
                risk_level="HIGH" if i % 4 == 0 else ("MEDIUM" if i % 2 == 0 else "LOW"),
                has_promised_deadline=True,
                eta_model_id=ml_mods[0].id if ml_mods else None,
                delay_model_id=ml_mods[0].id if ml_mods else None,
                model_version="v1.0.0",
                prediction_source="ML_MODEL" if ml_mods else "DETERMINISTIC_FALLBACK",
                is_fallback=(not bool(ml_mods)),
                trigger_event="PROTOTYPE_SAMPLE",
                feature_snapshot_hash=hashlib.sha256(f"f-{p.id}-{i}".encode()).hexdigest(),
                feature_missing_rate=0.0,
                customer_message="Estimated arrival today in Virudhunagar district.",
                inference_latency_ms=4.2,
                predicted_at=now - timedelta(minutes=15),
            )
            db.add(sp)
            db.flush()
            db.add(
                MLStagePrediction(
                    shipment_prediction_id=sp.id,
                    parcel_id=p.id,
                    stage_name="PICKUP_TO_ORIGIN",
                    stage_order=1,
                    is_completed=True,
                    is_skipped=False,
                    predicted_duration_seconds=1200.0,
                    model_version="v1.0.0",
                    prediction_source="ML_MODEL",
                )
            )
            dkey = f"vnr-dlr-{i + 1:04d}"
            if not db.query(MLDelayRiskAlert).filter(MLDelayRiskAlert.dedup_key == dkey).first():
                db.add(
                    MLDelayRiskAlert(
                        parcel_id=p.id,
                        organization_id=org_id_of(p),
                        branch_id=p.origin_branch_id,
                        shipment_prediction_id=sp.id,
                        risk_level=sp.risk_level,
                        delay_probability=float(sp.delay_probability or 0.45),
                        predicted_delay_minutes=22.0,
                        dedup_key=dkey,
                        status="OPEN" if i % 2 == 0 else "ACKNOWLEDGED",
                        recommended_action="Prioritize linehaul dispatch from Virudhunagar hub",
                    )
                )

        snap_cnt = db.query(MLMonitoringSnapshot).count()
        for i in range(snap_cnt, target):
            db.add(
                MLMonitoringSnapshot(
                    organization_id=orgs[i % len(orgs)].id,
                    model_id=ml_mods[0].id if ml_mods else None,
                    window_start=now - timedelta(hours=24),
                    window_end=now,
                    prediction_count=45 + i,
                    failure_count=0,
                    fallback_count=1,
                    avg_latency_ms=4.8,
                    p95_latency_ms=11.2,
                    feature_missing_rate=0.01,
                    mae_seconds=420.0,
                    interval_coverage_pct=91.5,
                    drift_detected=False,
                    degradation_detected=False,
                )
            )

        mlj_cnt = db.query(MLBackgroundJob).count()
        for i in range(mlj_cnt, target):
            db.add(
                MLBackgroundJob(
                    training_run_id=runs[i % len(runs)].id if runs else None,
                    organization_id=orgs[i % len(orgs)].id,
                    job_type="SCHEDULED_MONITORING",
                    status="COMPLETED",
                    scheduled_at=now - timedelta(hours=i + 1),
                    attempt_count=1,
                )
            )

        # 10. Operational replay/idempotency/revocation/provider-health observability samples
        idem_cnt = db.query(IdempotencyRecord).count()
        for i in range(idem_cnt, target):
            lkey = f"vnr-idem-key-{i + 1:04d}"
            if not db.query(IdempotencyRecord).filter(IdempotencyRecord.lookup_key == lkey).first():
                db.add(
                    IdempotencyRecord(
                        lookup_key=lkey,
                        actor_user_id=superadmin.id,
                        scope="PARCEL_BOOKING",
                        idempotency_key=lkey,
                        request_hash=hashlib.sha256(lkey.encode()).hexdigest(),
                        response_status=201,
                        response_body_json=json.dumps({"ok": True, "sample": i + 1}),
                        expires_at=now + timedelta(days=2),
                    )
                )

        rev_cnt = db.query(RevokedToken).count()
        for i in range(rev_cnt, target):
            jti = f"vnr-revoked-jti-{i + 1:04d}"
            if not db.query(RevokedToken).filter(RevokedToken.jti == jti).first():
                db.add(
                    RevokedToken(
                        jti=jti,
                        token_type="refresh",
                        user_id=agents[i % len(agents)].id,
                        expires_at=now + timedelta(days=1),
                        revocation_reason="PROTOTYPE_SAMPLE_ROTATION",
                    )
                )

        nonce_cnt = db.query(WebhookReplayNonce).count()
        for i in range(nonce_cnt, target):
            nonce = f"vnr-nonce-{i + 1:04d}-{secrets.token_hex(3)}"
            db.add(
                WebhookReplayNonce(
                    nonce=nonce,
                    source="N8N_OR_PAYMENT_SANDBOX",
                    expires_at=now + timedelta(hours=6),
                )
            )
        db.commit()

        # Verify minimum counts summary cleanly across populated feature tables
        inspector = inspect(db.bind)
        summary: Dict[str, int] = {}
        for tname in sorted(inspector.get_table_names()):
            if tname == "alembic_version":
                continue
            summary[tname] = int(db.execute(text(f'SELECT count(*) FROM "{tname}"')).scalar() or 0)

        return {
            "status": "COMPLETED",
            "minimum_target_per_feature": target,
            "tables_with_at_least_10_rows": sum(1 for v in summary.values() if v >= target),
            "total_tables": len(summary),
            "table_counts": summary,
        }
