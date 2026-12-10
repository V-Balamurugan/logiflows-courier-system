"""Versioned tariff policy and GST tax configuration management service."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import json
from typing import List, Optional, Tuple
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.ecosystem import CompanyPricingRule
from app.models.enums import ServiceType
from app.models.finance import TariffPolicy, TariffVersion, TaxConfiguration
from app.models.organization import Organization
from app.models.user import User
from app.schemas.finance import TariffCreateRequest, TaxConfigurationCreate
from app.services.audit_service import record_audit_log


def _q2(val: Decimal) -> Decimal:
    return Decimal(val).quantize(Decimal("0.01"))


class TariffService:
    """Manages versioned company tariffs and organization tax rules without mutating historic bookings."""

    @staticmethod
    def ensure_not_demo_in_prod(is_demo: bool) -> None:
        if is_demo and (settings.ENVIRONMENT or "").strip().lower() == "production":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Demonstration tariffs and tax profiles cannot be created in production.",
            )

    @staticmethod
    def upsert_tax_configuration(
        db: Session,
        actor: Optional[User],
        data: TaxConfigurationCreate,
        org_id: int,
        is_demo: bool = False,
    ) -> TaxConfiguration:
        TariffService.ensure_not_demo_in_prod(is_demo)
        now = datetime.now(timezone.utc)
        existing_active = (
            db.query(TaxConfiguration)
            .filter(TaxConfiguration.organization_id == org_id, TaxConfiguration.is_active == True)
            .all()
        )
        for item in existing_active:
            item.is_active = False
            if item.effective_to is None:
                item.effective_to = now

        cfg = TaxConfiguration(
            organization_id=org_id,
            gst_registered=data.gst_registered,
            legal_entity_name=data.legal_entity_name,
            legal_entity_address=data.legal_entity_address,
            seller_gstin=data.seller_gstin,
            place_of_supply_state=data.place_of_supply_state,
            hsn_sac_code=data.hsn_sac_code,
            cgst_rate_pct=_q2(data.cgst_rate_pct),
            sgst_rate_pct=_q2(data.sgst_rate_pct),
            igst_rate_pct=_q2(data.igst_rate_pct),
            default_tax_rate_pct=_q2(data.default_tax_rate_pct),
            is_tax_exempt=data.is_tax_exempt,
            exempt_categories_json=json.dumps([c.upper() for c in data.exempt_categories]),
            effective_from=data.effective_from or now,
            effective_to=data.effective_to,
            is_active=True,
            is_demo=is_demo,
            created_by_id=actor.id if actor else None,
        )
        db.add(cfg)
        db.flush()
        record_audit_log(
            db,
            action="FINANCE_TAX_CONFIG_UPDATED",
            resource_type="TAX_CONFIGURATION",
            resource_id=cfg.id,
            actor=actor,
            organization_id=org_id,
            details={"gst_registered": cfg.gst_registered, "hsn_sac_code": cfg.hsn_sac_code},
        )
        db.commit()
        db.refresh(cfg)
        return cfg

    @staticmethod
    def get_active_tax_config(db: Session, org_id: int) -> Optional[TaxConfiguration]:
        now = datetime.now(timezone.utc)
        rows = (
            db.query(TaxConfiguration)
            .filter(TaxConfiguration.organization_id == org_id, TaxConfiguration.is_active == True)
            .order_by(TaxConfiguration.effective_from.desc(), TaxConfiguration.id.desc())
            .all()
        )
        for cfg in rows:
            eff_from = cfg.effective_from.replace(tzinfo=timezone.utc) if cfg.effective_from.tzinfo is None else cfg.effective_from
            eff_to = (
                cfg.effective_to.replace(tzinfo=timezone.utc)
                if cfg.effective_to and cfg.effective_to.tzinfo is None
                else cfg.effective_to
            )
            if eff_from <= now and (eff_to is None or eff_to >= now):
                return cfg
        return None

    @staticmethod
    def create_or_version_tariff(
        db: Session,
        actor: Optional[User],
        data: TariffCreateRequest,
        org_id: int,
        is_demo: bool = False,
    ) -> Tuple[TariffPolicy, TariffVersion]:
        TariffService.ensure_not_demo_in_prod(is_demo)
        now = datetime.now(timezone.utc)
        policy = (
            db.query(TariffPolicy)
            .filter(TariffPolicy.organization_id == org_id, TariffPolicy.code == data.code)
            .first()
        )
        if not policy:
            policy = TariffPolicy(
                organization_id=org_id,
                code=data.code,
                name=data.name,
                service_type=data.service_type,
                currency=settings.DEFAULT_CURRENCY,
                is_active=True,
                is_demo=is_demo,
                created_by_id=actor.id if actor else None,
            )
            db.add(policy)
            db.flush()
            next_version_no = 1
        else:
            policy.name = data.name
            policy.service_type = data.service_type
            policy.is_active = True
            active_versions = (
                db.query(TariffVersion)
                .filter(TariffVersion.tariff_policy_id == policy.id)
                .order_by(TariffVersion.version_number.desc())
                .all()
            )
            next_version_no = (active_versions[0].version_number + 1) if active_versions else 1
            for ver in active_versions:
                if ver.is_active:
                    ver.is_active = False
                    if ver.effective_to is None:
                        ver.effective_to = now

        version = TariffVersion(
            tariff_policy_id=policy.id,
            version_number=next_version_no,
            base_charge=_q2(data.base_charge),
            minimum_charge=_q2(data.minimum_charge),
            per_km_rate=_q2(data.per_km_rate),
            per_kg_rate=_q2(data.per_kg_rate),
            volumetric_divisor=data.volumetric_divisor,
            local_multiplier=data.local_multiplier,
            interdistrict_multiplier=data.interdistrict_multiplier,
            express_surcharge=_q2(data.express_surcharge),
            fragile_surcharge=_q2(data.fragile_surcharge),
            remote_area_surcharge=_q2(data.remote_area_surcharge),
            handling_fee=_q2(data.handling_fee),
            pickup_fee=_q2(data.pickup_fee),
            cod_fee_flat=_q2(data.cod_fee_flat),
            cod_fee_pct=data.cod_fee_pct,
            discount_pct=data.discount_pct,
            max_discount_inr=_q2(data.max_discount_inr),
            estimated_sla_days=data.estimated_sla_days,
            tax_configuration_id=data.tax_configuration_id,
            effective_from=data.effective_from or now,
            effective_to=data.effective_to,
            is_active=True,
            is_demo=is_demo,
            notes=data.notes,
            created_by_id=actor.id if actor else None,
        )
        db.add(version)
        db.flush()

        # Sync legacy CompanyPricingRule for backward-compatible endpoints
        rule = (
            db.query(CompanyPricingRule)
            .filter(CompanyPricingRule.organization_id == org_id, CompanyPricingRule.service_type == data.service_type)
            .first()
        )
        if not rule:
            rule = CompanyPricingRule(
                organization_id=org_id,
                service_type=data.service_type,
                is_demo=is_demo,
            )
            db.add(rule)
        rule.base_charge_inr = float(version.base_charge)
        rule.per_kg_rate_inr = float(version.per_kg_rate)
        rule.per_km_rate_inr = float(version.per_km_rate)
        rule.pickup_fee_inr = float(version.pickup_fee)
        rule.handling_fee_inr = float(version.handling_fee)
        rule.estimated_sla_days = version.estimated_sla_days
        rule.is_active = True

        record_audit_log(
            db,
            action="FINANCE_TARIFF_VERSION_CREATED",
            resource_type="TARIFF_VERSION",
            resource_id=version.id,
            actor=actor,
            organization_id=org_id,
            details={"policy_code": policy.code, "version": next_version_no, "service_type": policy.service_type},
        )
        db.commit()
        db.refresh(policy)
        db.refresh(version)
        return policy, version

    @staticmethod
    def resolve_active_tariff(
        db: Session,
        org_id: int,
        service_type: str,
    ) -> Tuple[Optional[TariffVersion], Optional[CompanyPricingRule]]:
        now = datetime.now(timezone.utc)
        policies = (
            db.query(TariffPolicy)
            .filter(
                TariffPolicy.organization_id == org_id,
                TariffPolicy.service_type == service_type,
                TariffPolicy.is_active == True,
            )
            .order_by(TariffPolicy.id.asc())
            .all()
        )
        for policy in policies:
            versions = (
                db.query(TariffVersion)
                .filter(TariffVersion.tariff_policy_id == policy.id, TariffVersion.is_active == True)
                .order_by(TariffVersion.version_number.desc())
                .all()
            )
            for ver in versions:
                eff_from = ver.effective_from.replace(tzinfo=timezone.utc) if ver.effective_from.tzinfo is None else ver.effective_from
                eff_to = (
                    ver.effective_to.replace(tzinfo=timezone.utc)
                    if ver.effective_to and ver.effective_to.tzinfo is None
                    else ver.effective_to
                )
                if eff_from <= now and (eff_to is None or eff_to >= now):
                    return ver, None

        legacy_rule = (
            db.query(CompanyPricingRule)
            .filter(
                CompanyPricingRule.organization_id == org_id,
                CompanyPricingRule.service_type == service_type,
                CompanyPricingRule.is_active == True,
            )
            .first()
        )
        return None, legacy_rule

    @staticmethod
    def list_tariffs(db: Session, org_id: Optional[int] = None) -> List[dict]:
        q = db.query(TariffPolicy)
        if org_id is not None:
            q = q.filter(TariffPolicy.organization_id == org_id)
        policies = q.order_by(TariffPolicy.organization_id.asc(), TariffPolicy.id.desc()).all()
        results: List[dict] = []
        for p in policies:
            active_ver = (
                db.query(TariffVersion)
                .filter(TariffVersion.tariff_policy_id == p.id, TariffVersion.is_active == True)
                .order_by(TariffVersion.version_number.desc())
                .first()
            )
            results.append(
                {
                    "id": p.id,
                    "organization_id": p.organization_id,
                    "code": p.code,
                    "name": p.name,
                    "service_type": p.service_type,
                    "currency": p.currency,
                    "is_active": p.is_active,
                    "is_demo": p.is_demo,
                    "created_at": p.created_at,
                    "active_version": active_ver,
                }
            )
        return results

    @staticmethod
    def ensure_demo_tariffs_if_dev(db: Session, org: Organization) -> None:
        """Seed labelled demonstration tariffs strictly in non-production when DEMO_FEATURES_ENABLED=True."""
        if (settings.ENVIRONMENT or "").strip().lower() == "production" or not settings.DEMO_FEATURES_ENABLED:
            return
        if not org.is_demo:
            return
        existing = db.query(TariffPolicy.id).filter(TariffPolicy.organization_id == org.id).first()
        if existing:
            return
        for svc, base, per_km, per_kg, sla, exp_surcharge in (
            (ServiceType.STANDARD.value, "50.00", "1.40", "25.00", 3, "0.00"),
            (ServiceType.EXPRESS.value, "85.00", "2.10", "38.00", 2, "45.00"),
            (ServiceType.SAME_DAY.value, "130.00", "2.80", "52.00", 1, "90.00"),
        ):
            TariffService.create_or_version_tariff(
                db,
                actor=None,
                org_id=org.id,
                is_demo=True,
                data=TariffCreateRequest(
                    organization_id=org.id,
                    code=f"DEMO-{svc}",
                    name=f"{org.name} Demo {svc.title()} Tariff",
                    service_type=svc,
                    base_charge=Decimal(base),
                    minimum_charge=Decimal(base),
                    per_km_rate=Decimal(per_km),
                    per_kg_rate=Decimal(per_kg),
                    express_surcharge=Decimal(exp_surcharge),
                    estimated_sla_days=sla,
                    notes="Labelled demonstration tariff seeded for local development",
                ),
            )
