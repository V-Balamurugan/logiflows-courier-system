"""Deterministic, Decimal-backed Phase 18 pricing engine integrated with OSRM road distance & persistent quotations."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
import json
import secrets
from typing import List, Optional, Tuple
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.branch import Branch
from app.models.enums import VehicleType
from app.models.finance import Quotation, QuotationLineItem, TariffVersion, TaxConfiguration
from app.models.organization import Organization
from app.models.user import User
from app.schemas.finance import QuotationRequest
from app.schemas.route_plan import DistanceBasis
from app.services.finance.tariff_service import TariffService
from app.services.geography_service import haversine_km
from app.services.routing.base import Waypoint
from app.services.routing.engine import RoutingEngine

D_ZERO = Decimal("0.00")
D_HUNDRED = Decimal("100.00")


def _q2(val: Decimal) -> Decimal:
    return val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _q3(val: Decimal) -> Decimal:
    return val.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)


def _d(val: object, default: str = "0.00") -> Decimal:
    if val is None:
        return Decimal(default)
    return Decimal(str(val))


class IntelligentPricingEngine:
    """Server-authoritative Decimal pricing calculator with OSRM road distance and persistent expiring quotations."""

    @staticmethod
    def _resolve_distance(
        db: Session,
        data: QuotationRequest,
    ) -> Tuple[Decimal, int, str, bool]:
        """Resolve road distance via OSRM when configured, cleanly falling back with explicit estimated flags."""
        o_lat = data.origin_latitude
        o_lon = data.origin_longitude
        d_lat = data.dest_latitude
        d_lon = data.dest_longitude

        if (o_lat is None or o_lon is None) and data.origin_branch_id:
            ob = db.query(Branch).filter(Branch.id == data.origin_branch_id).first()
            if ob and ob.latitude is not None and ob.longitude is not None:
                o_lat, o_lon = float(ob.latitude), float(ob.longitude)

        if (d_lat is None or d_lon is None) and data.dest_branch_id:
            db_branch = db.query(Branch).filter(Branch.id == data.dest_branch_id).first()
            if db_branch and db_branch.latitude is not None and db_branch.longitude is not None:
                d_lat, d_lon = float(db_branch.latitude), float(db_branch.longitude)

        if o_lat is None or o_lon is None or d_lat is None or d_lon is None:
            return Decimal("25.00"), 60, "FALLBACK_NO_COORDS", True

        if abs(o_lat - d_lat) < 0.0001 and abs(o_lon - d_lon) < 0.0001:
            return Decimal("2.50"), 15, "LOCAL_SAME_ZONE", True

        provider_pref = (settings.ROUTING_PROVIDER or "local").strip().lower()
        if provider_pref in {"osrm", "openrouteservice"}:
            try:
                plan = RoutingEngine.compute_route(
                    start=(float(o_lat), float(o_lon)),
                    waypoints=[Waypoint(index=0, latitude=float(d_lat), longitude=float(d_lon), label="Destination")],
                    vehicle_type=VehicleType.VAN,
                    provider=provider_pref,
                    return_to_hub=False,
                )
                is_road_verified = (
                    not plan.fallback_used
                    and plan.provenance is not None
                    and any(leg.distance_basis == DistanceBasis.PROVIDER_ROAD for leg in plan.legs)
                )
                km = _q2(Decimal(str(max(0.5, plan.total_distance_km))))
                mins = max(10, int(round(plan.total_duration_min)))
                prov_name = (plan.provenance.provider_used if plan.provenance else provider_pref).upper()
                return km, mins, prov_name, not is_road_verified
            except Exception:
                pass

        # Honest fallback road estimate (tortuosity 1.30x straight-line, never labeled as verified road geometry)
        straight = haversine_km(float(o_lat), float(o_lon), float(d_lat), float(d_lon))
        est_road = max(1.0, straight * 1.30)
        est_min = max(15, int(round((est_road / 40.0) * 60.0)))
        return _q2(Decimal(str(est_road))), est_min, "ESTIMATED_LOCAL_FALLBACK", True

    @staticmethod
    def _next_quotation_number(db: Session) -> str:
        prefix = datetime.now(timezone.utc).strftime("QT-%Y%m")
        for _ in range(5):
            candidate = f"{prefix}-{secrets.randbelow(900000) + 100000}"
            if not db.query(Quotation.id).filter(Quotation.quotation_number == candidate).first():
                return candidate
        raise HTTPException(status_code=500, detail="Unable to allocate unique quotation reference.")

    @staticmethod
    def calculate_and_persist_quotation(
        db: Session,
        actor: Optional[User],
        data: QuotationRequest,
        org_id: int,
    ) -> Quotation:
        org = db.query(Organization).filter(Organization.id == org_id).first()
        if not org:
            raise HTTPException(status_code=404, detail="Courier organization not found.")

        tariff_ver, legacy_rule = TariffService.resolve_active_tariff(db, org_id, data.service_type)
        tax_cfg: Optional[TaxConfiguration] = None
        if tariff_ver and tariff_ver.tax_configuration_id:
            tax_cfg = db.query(TaxConfiguration).filter(TaxConfiguration.id == tariff_ver.tax_configuration_id).first()
        if tax_cfg is None:
            tax_cfg = TariffService.get_active_tax_config(db, org_id)

        # Resolve parameters with Decimal precision
        divisor = Decimal(str(tariff_ver.volumetric_divisor if tariff_ver else settings.VOLUMETRIC_DIVISOR))
        volumetric_weight = _q3((data.length_cm * data.width_cm * data.height_cm) / divisor)
        chargeable_weight = _q3(max(data.weight_kg, volumetric_weight))

        distance_km, transit_min, distance_provider, is_estimated = IntelligentPricingEngine._resolve_distance(db, data)

        s_dist = (data.sender_district or data.sender_city or "").strip().lower()
        r_dist = (data.receiver_district or data.receiver_city or "").strip().lower()
        is_local = (bool(s_dist and r_dist and s_dist == r_dist)) or distance_km <= Decimal("35.00")

        if tariff_ver is not None:
            base_charge = _q2(_d(tariff_ver.base_charge))
            min_charge = _q2(_d(tariff_ver.minimum_charge))
            per_km_rate = _q2(_d(tariff_ver.per_km_rate))
            per_kg_rate = _q2(_d(tariff_ver.per_kg_rate))
            zone_mult = _d(tariff_ver.local_multiplier if is_local else tariff_ver.interdistrict_multiplier, "1.000")
            express_fee = (
                _q2(_d(tariff_ver.express_surcharge))
                if data.service_type in {"EXPRESS", "SAME_DAY", "OVERNIGHT"}
                else D_ZERO
            )
            handling_base = _q2(_d(tariff_ver.handling_fee))
            pickup_fee = _q2(_d(tariff_ver.pickup_fee))
            fragile_fee = _q2(_d(tariff_ver.fragile_surcharge)) if data.is_fragile else D_ZERO
            remote_fee = _q2(_d(tariff_ver.remote_area_surcharge)) if data.is_remote_area else D_ZERO
            cod_flat = _q2(_d(tariff_ver.cod_fee_flat))
            cod_pct = _d(tariff_ver.cod_fee_pct)
            disc_pct = _d(tariff_ver.discount_pct)
            max_disc = _q2(_d(tariff_ver.max_discount_inr))
            sla_days = int(tariff_ver.estimated_sla_days)
        elif legacy_rule is not None:
            base_charge = _q2(_d(legacy_rule.base_charge_inr))
            min_charge = base_charge
            per_km_rate = _q2(_d(legacy_rule.per_km_rate_inr))
            per_kg_rate = _q2(_d(legacy_rule.per_kg_rate_inr))
            zone_mult = Decimal("1.000") if is_local else Decimal("1.150")
            express_fee = Decimal("40.00") if data.service_type in {"EXPRESS", "SAME_DAY", "OVERNIGHT"} else D_ZERO
            handling_base = _q2(_d(legacy_rule.handling_fee_inr))
            pickup_fee = _q2(_d(legacy_rule.pickup_fee_inr))
            fragile_fee = Decimal("25.00") if data.is_fragile else D_ZERO
            remote_fee = Decimal("30.00") if data.is_remote_area else D_ZERO
            cod_flat = Decimal("25.00")
            cod_pct = Decimal("1.500")
            disc_pct = D_ZERO
            max_disc = D_ZERO
            sla_days = int(legacy_rule.estimated_sla_days)
        else:
            # Conservative fallback tariff synced with legacy PricingEngine rates
            service_mult_map = {
                "STANDARD": Decimal("1.00"),
                "EXPRESS": Decimal("1.60"),
                "SAME_DAY": Decimal("2.20"),
                "OVERNIGHT": Decimal("2.00"),
            }
            base_charge = Decimal("50.00")
            min_charge = Decimal("50.00")
            per_km_rate = Decimal("1.25")
            per_kg_rate = Decimal("25.00")
            zone_mult = Decimal("1.000") if is_local else Decimal("1.100")
            raw_mult = service_mult_map.get(data.service_type, Decimal("1.00"))
            express_fee = _q2((raw_mult - Decimal("1.00")) * (base_charge + _q2(chargeable_weight * per_kg_rate)))
            handling_base = Decimal("10.00")
            pickup_fee = Decimal("15.00")
            fragile_fee = Decimal("25.00") if data.is_fragile else D_ZERO
            remote_fee = Decimal("30.00") if data.is_remote_area else D_ZERO
            cod_flat = Decimal("25.00")
            cod_pct = Decimal("1.500")
            disc_pct = D_ZERO
            max_disc = D_ZERO
            sla_days = 1 if data.service_type in {"SAME_DAY", "OVERNIGHT"} else (2 if data.service_type == "EXPRESS" else 3)

        distance_charge = _q2(distance_km * per_km_rate * zone_mult)
        weight_charge = _q2(chargeable_weight * per_kg_rate)
        handling_surcharge = _q2(handling_base + pickup_fee + fragile_fee + remote_fee)

        cod_enabled = bool(data.is_cod or data.payment_method_preference in {"COD", "CASH_ON_DELIVERY"}) and data.cod_amount > D_ZERO
        cod_fee = _q2(cod_flat + (data.cod_amount * cod_pct / D_HUNDRED)) if cod_enabled else D_ZERO
        additional_charges = _q2(fragile_fee + remote_fee + cod_fee)

        shipping_subtotal = _q2(base_charge + distance_charge + weight_charge + express_fee + handling_surcharge + cod_fee)
        if shipping_subtotal < min_charge:
            shipping_subtotal = min_charge

        effective_disc_pct = disc_pct + (data.promo_discount_pct or D_ZERO)
        discount_amount = _q2(shipping_subtotal * effective_disc_pct / D_HUNDRED) if effective_disc_pct > D_ZERO else D_ZERO
        if max_disc > D_ZERO and discount_amount > max_disc:
            discount_amount = max_disc
        if discount_amount > shipping_subtotal:
            discount_amount = shipping_subtotal

        taxable_amount = _q2(shipping_subtotal - discount_amount)

        # GST rules
        exempt_cats: List[str] = []
        if tax_cfg and tax_cfg.exempt_categories_json:
            try:
                exempt_cats = json.loads(tax_cfg.exempt_categories_json)
            except Exception:
                exempt_cats = []

        tax_exempt = bool(
            (tax_cfg and (tax_cfg.is_tax_exempt or not tax_cfg.gst_registered))
            or (data.parcel_category or "").upper() in exempt_cats
        )
        same_state = (data.sender_state or "").strip().lower() == (data.receiver_state or "").strip().lower()

        if tax_exempt:
            cgst_amount = D_ZERO
            sgst_amount = D_ZERO
            igst_amount = D_ZERO
        elif same_state:
            cgst_pct = _d(tax_cfg.cgst_rate_pct, "9.00") if tax_cfg else Decimal("9.00")
            sgst_pct = _d(tax_cfg.sgst_rate_pct, "9.00") if tax_cfg else Decimal("9.00")
            cgst_amount = _q2(taxable_amount * cgst_pct / D_HUNDRED)
            sgst_amount = _q2(taxable_amount * sgst_pct / D_HUNDRED)
            igst_amount = D_ZERO
        else:
            igst_pct = _d(tax_cfg.igst_rate_pct, "18.00") if tax_cfg else Decimal("18.00")
            cgst_amount = D_ZERO
            sgst_amount = D_ZERO
            igst_amount = _q2(taxable_amount * igst_pct / D_HUNDRED)

        tax_amount = _q2(cgst_amount + sgst_amount + igst_amount)
        total_amount = _q2(taxable_amount + tax_amount)

        now = datetime.now(timezone.utc)
        expires_at = now + timedelta(minutes=int(settings.QUOTATION_VALIDITY_MINUTES))
        is_demo = bool(org.is_demo or (tariff_ver and tariff_ver.is_demo))

        breakdown = {
            "zone_classification": "LOCAL" if is_local else "INTERDISTRICT",
            "distance_provider": distance_provider,
            "distance_is_estimated": is_estimated,
            "tax_exempt": tax_exempt,
            "same_state_gst": same_state,
            "shipping_subtotal": str(shipping_subtotal),
            "cod_merchant_collection_amount": str(_q2(data.cod_amount)) if cod_enabled else "0.00",
        }

        quotation = Quotation(
            quotation_number=IntelligentPricingEngine._next_quotation_number(db),
            customer_id=actor.id if actor else None,
            organization_id=org_id,
            origin_branch_id=data.origin_branch_id,
            dest_branch_id=data.dest_branch_id,
            tariff_version_id=tariff_ver.id if tariff_ver else None,
            service_type=data.service_type,
            parcel_category=(data.parcel_category or "GENERAL").upper(),
            sender_city=data.sender_city,
            sender_district=data.sender_district,
            receiver_city=data.receiver_city,
            receiver_district=data.receiver_district,
            origin_latitude=Decimal(str(round(data.origin_latitude, 6))) if data.origin_latitude is not None else None,
            origin_longitude=Decimal(str(round(data.origin_longitude, 6))) if data.origin_longitude is not None else None,
            dest_latitude=Decimal(str(round(data.dest_latitude, 6))) if data.dest_latitude is not None else None,
            dest_longitude=Decimal(str(round(data.dest_longitude, 6))) if data.dest_longitude is not None else None,
            actual_weight_kg=_q3(data.weight_kg),
            length_cm=_q2(data.length_cm),
            width_cm=_q2(data.width_cm),
            height_cm=_q2(data.height_cm),
            volumetric_weight_kg=volumetric_weight,
            chargeable_weight_kg=chargeable_weight,
            distance_km=distance_km,
            distance_provider=distance_provider,
            distance_is_estimated=is_estimated,
            estimated_transit_minutes=transit_min,
            estimated_delivery_days=sla_days,
            currency=settings.DEFAULT_CURRENCY,
            base_charge=base_charge,
            distance_charge=distance_charge,
            weight_charge=weight_charge,
            service_surcharge=express_fee,
            handling_surcharge=handling_surcharge,
            cod_fee=cod_fee,
            additional_charges=additional_charges,
            discount_amount=discount_amount,
            taxable_amount=taxable_amount,
            cgst_amount=cgst_amount,
            sgst_amount=sgst_amount,
            igst_amount=igst_amount,
            tax_amount=tax_amount,
            total_amount=total_amount,
            is_cod=cod_enabled,
            cod_amount=_q2(data.cod_amount) if cod_enabled else D_ZERO,
            payment_method_preference=data.payment_method_preference,
            status="ACTIVE",
            pricing_breakdown_json=json.dumps(breakdown),
            expires_at=expires_at,
            is_demo=is_demo,
        )
        db.add(quotation)
        db.flush()

        line_items = [
            ("BASE", f"Base Courier Charge ({data.service_type})", base_charge, 1),
            ("DISTANCE", f"Road Distance Charge ({distance_km} km @ {per_km_rate}/km)", distance_charge, 2),
            ("WEIGHT", f"Chargeable Weight ({chargeable_weight} kg @ {per_kg_rate}/kg)", weight_charge, 3),
        ]
        if express_fee > D_ZERO:
            line_items.append(("EXPRESS", f"{data.service_type} Priority Service Charge", express_fee, 4))
        if handling_surcharge > D_ZERO:
            line_items.append(("HANDLING", "Pickup, Handling & Special Care Surcharges", handling_surcharge, 5))
        if cod_fee > D_ZERO:
            line_items.append(("COD_FEE", "Cash-on-Delivery Service Fee", cod_fee, 6))
        if discount_amount > D_ZERO:
            line_items.append(("DISCOUNT", "Tariff / Promotional Discount", -discount_amount, 7))

        for code, desc, amt, order in line_items:
            db.add(
                QuotationLineItem(
                    quotation_id=quotation.id,
                    item_code=code,
                    description=desc,
                    quantity=Decimal("1.000"),
                    unit_price=amt,
                    amount=amt,
                    is_taxable=True,
                    sort_order=order,
                )
            )

        db.commit()
        db.refresh(quotation)
        return quotation

    @staticmethod
    def lock_quotation_for_booking(
        db: Session,
        quotation_id: int,
        organization_id: int,
    ) -> Quotation:
        quotation = db.query(Quotation).filter(Quotation.id == quotation_id).first()
        if not quotation:
            raise HTTPException(status_code=404, detail="Quotation not found.")
        if quotation.organization_id != organization_id:
            raise HTTPException(status_code=400, detail="Quotation does not match the selected courier organization.")
        if quotation.status == "ACCEPTED" or quotation.parcel_id is not None:
            raise HTTPException(status_code=409, detail="Quotation has already been accepted for another parcel.")
        if quotation.status != "ACTIVE":
            raise HTTPException(status_code=409, detail=f"Quotation cannot be used in state '{quotation.status}'.")

        now = datetime.now(timezone.utc)
        exp = quotation.expires_at.replace(tzinfo=timezone.utc) if quotation.expires_at.tzinfo is None else quotation.expires_at
        if exp < now:
            quotation.status = "EXPIRED"
            db.commit()
            raise HTTPException(status_code=409, detail="Quotation has expired. Please request a fresh quotation.")
        return quotation
