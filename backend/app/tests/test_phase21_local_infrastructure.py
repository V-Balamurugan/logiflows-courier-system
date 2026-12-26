"""Phase 21: Complete Local Infrastructure, Adapters, Dev OTP Inbox, Routing & Payment Simulator Tests."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import hmac
import json
import logging

from fastapi import HTTPException
import httpx
import pytest

from app.core.config import settings
from app.core.security import create_access_token
from app.models.branch import Branch
from app.models.enums import ParcelStatus, PaymentStatus, UserRole, VehicleType
from app.models.notification import NotificationRecord
from app.models.organization import Organization
from app.models.parcel import Parcel
from app.models.user import User
from app.schemas.finance import (
    CashCollectionRequest,
    PaymentCreateOrderRequest,
    PaymentResponse,
    PaymentVerifyRequest,
)
from app.services.finance.cash_cod_service import CashAndCODService
from app.services.finance.payment_adapters import DemoPaymentProvider
from app.services.finance.payment_gateway_service import PaymentGatewayService
from app.services.notification_service import NotificationService
from app.services.pickup_otp_service import PickupOtpService
from app.services.routing.alternatives import compute_alternative_road_routes
from app.services.routing.osrm import OSRMAdapter
from app.services.storage_service import LocalStorageAdapter, get_storage_adapter


def test_local_storage_adapter_roundtrip_and_traversal_guard(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_PROVIDER", "local")
    monkeypatch.setattr(settings, "LOCAL_STORAGE_DIR", str(tmp_path))

    adapter = get_storage_adapter()
    assert isinstance(adapter, LocalStorageAdapter)

    stored = adapter.save_bytes("pod/2026/sig_01.png", b"png-bytes-payload", content_type="image/png")
    assert stored.provider == "local"
    assert stored.size_bytes == len(b"png-bytes-payload")
    assert stored.url == "/local-storage/pod/2026/sig_01.png"
    assert adapter.exists("pod/2026/sig_01.png") is True
    assert adapter.read_bytes("pod/2026/sig_01.png") == b"png-bytes-payload"

    with pytest.raises(HTTPException) as exc:
        adapter.save_bytes("../../outside.txt", b"bad")
    assert exc.value.status_code == 400

    assert adapter.delete("pod/2026/sig_01.png") is True
    assert adapter.exists("pod/2026/sig_01.png") is False

    monkeypatch.setattr(settings, "STORAGE_PROVIDER", "firebase")
    cloud_adapter = get_storage_adapter()
    with pytest.raises(HTTPException) as cloud_exc:
        cloud_adapter.save_bytes("pod/test.png", b"data")
    assert cloud_exc.value.status_code == 503


def _make_test_parcel(
    *,
    tracking_number: str,
    org_id: int,
    branch_id: int,
    customer_id: int,
    total_charge: float = 120.0,
) -> Parcel:
    return Parcel(
        tracking_number=tracking_number,
        booking_organization_id=org_id,
        current_owner_organization_id=org_id,
        origin_branch_id=branch_id,
        dest_branch_id=branch_id,
        customer_id=customer_id,
        sender_name="Anitha",
        sender_phone="9876543210",
        sender_address="Virudhunagar HO",
        sender_city="Virudhunagar",
        sender_state="Tamil Nadu",
        sender_district="Virudhunagar",
        sender_pincode="626001",
        receiver_name="Karthik",
        receiver_phone="9123456780",
        receiver_address="Sivakasi Town",
        receiver_city="Sivakasi",
        receiver_state="Tamil Nadu",
        receiver_district="Virudhunagar",
        receiver_pincode="626123",
        weight_kg=1.5,
        length_cm=20.0,
        width_cm=15.0,
        height_cm=10.0,
        volumetric_weight_kg=0.6,
        total_charge=total_charge,
        payment_status=PaymentStatus.PENDING,
        delivery_status=ParcelStatus.BOOKED,
    )


def test_pickup_otp_configurable_expiry_attempts_and_log_redaction(db_session, caplog, monkeypatch):
    monkeypatch.setattr(settings, "PICKUP_OTP_EXPIRY_SECONDS", 120)
    monkeypatch.setattr(settings, "OTP_MAX_ATTEMPTS", 2)

    customer = db_session.query(User).filter(User.role == UserRole.CUSTOMER).first()
    agent = db_session.query(User).filter(User.role == UserRole.DELIVERY_AGENT).first()
    branch = db_session.query(Branch).first()
    org = db_session.query(Organization).first()
    assert customer and agent and branch and org

    parcel = _make_test_parcel(
        tracking_number="LF-P21-OTP-001",
        org_id=org.id,
        branch_id=branch.id,
        customer_id=customer.id,
        total_charge=120.0,
    )
    db_session.add(parcel)
    db_session.commit()
    db_session.refresh(parcel)

    caplog.clear()
    with caplog.at_level(logging.INFO):
        code = PickupOtpService.issue_pickup_otp(
            db_session,
            parcel,
            recipient_user=customer,
            force_refresh=True,
            commit=True,
        )

    assert code is not None and len(code) == 6
    assert code not in caplog.text
    assert "[REDACTED_OTP_NOTIFICATION]" in caplog.text

    ttl_remaining = (parcel.pickup_otp_expires_at.replace(tzinfo=timezone.utc) - datetime.now(timezone.utc)).total_seconds()
    assert 60 <= ttl_remaining <= 130

    # Agent regular notification feed must never leak PICKUP_OTP or DELIVERY_OTP
    agent_feed = NotificationService.list_for_user(db_session, agent, limit=50)
    assert all(
        item["category"] not in {"PICKUP_OTP", "DELIVERY_OTP"}
        for item in agent_feed["notifications"]
    )

    # Configured OTP_MAX_ATTEMPTS=2 locks on 2nd invalid attempt
    wrong = "000000" if code != "000000" else "999999"
    with pytest.raises(HTTPException) as first_err:
        PickupOtpService.verify_pickup_otp(db_session, parcel, agent, wrong)
    assert first_err.value.status_code == 400
    assert "(1/2 attempts used)" in first_err.value.detail

    with pytest.raises(HTTPException) as second_err:
        PickupOtpService.verify_pickup_otp(db_session, parcel, agent, wrong)
    assert second_err.value.status_code == 400
    assert "(2/2 attempts used)" in second_err.value.detail

    with pytest.raises(HTTPException) as locked_err:
        PickupOtpService.verify_pickup_otp(db_session, parcel, agent, code)
    assert locked_err.value.status_code == 429


def test_dev_otp_inbox_access_controls_and_prod_block(
    client,
    db_session,
    customer_headers,
    agent_headers,
    superadmin_headers,
    monkeypatch,
):
    customer = db_session.query(User).filter(User.role == UserRole.CUSTOMER).first()
    parcel = db_session.query(Parcel).filter(Parcel.tracking_number == "LF-P21-OTP-001").first()
    if parcel is None:
        branch = db_session.query(Branch).first()
        org = db_session.query(Organization).first()
        parcel = _make_test_parcel(
            tracking_number="LF-P21-OTP-001",
            org_id=org.id,
            branch_id=branch.id,
            customer_id=customer.id,
            total_charge=90.0,
        )
        db_session.add(parcel)
        db_session.commit()
        PickupOtpService.issue_pickup_otp(db_session, parcel, recipient_user=customer, force_refresh=True, commit=True)

    # Delivery agents must NEVER read OTP inbox
    agent_resp = client.get("/api/v1/notifications/dev-otp-inbox", headers=agent_headers)
    assert agent_resp.status_code == 403

    # Matching customer & superadmin can inspect in non-prod
    cust_resp = client.get(
        "/api/v1/notifications/dev-otp-inbox",
        params={"tracking_number": "LF-P21-OTP-001"},
        headers=customer_headers,
    )
    assert cust_resp.status_code == 200
    body = cust_resp.json()
    assert body["local_otp_emulator"] is True
    assert body["is_simulated"] is True
    assert len(body["items"]) >= 1
    assert len(body["items"][0]["otp_code"]) == 6

    admin_resp = client.get(
        "/api/v1/notifications/dev-otp-inbox",
        params={"tracking_number": "LF-P21-OTP-001"},
        headers=superadmin_headers,
    )
    assert admin_resp.status_code == 200
    assert len(admin_resp.json()["items"]) >= 1

    # Production environment strictly blocks dev OTP inbox for every role
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    prod_resp = client.get("/api/v1/notifications/dev-otp-inbox", headers=superadmin_headers)
    assert prod_resp.status_code == 403


def test_osrm_table_route_and_explicit_no_live_traffic_flag():
    def _mock_osrm(request: httpx.Request) -> httpx.Response:
        if "/table/v1/driving/" in str(request.url):
            return httpx.Response(
                200,
                json={
                    "code": "Ok",
                    "distances": [[0.0, 4200.0], [4200.0, 0.0]],
                    "durations": [[0.0, 390.0], [390.0, 0.0]],
                },
            )
        if "/route/v1/driving/" in str(request.url):
            return httpx.Response(
                200,
                json={
                    "code": "Ok",
                    "routes": [
                        {
                            "distance": 4200.0,
                            "duration": 390.0,
                            "geometry": {
                                "coordinates": [
                                    [77.9624, 9.5680],
                                    [77.9100, 9.5200],
                                    [77.7980, 9.4533],
                                ]
                            },
                            "legs": [
                                {
                                    "distance": 4200.0,
                                    "duration": 390.0,
                                    "steps": [
                                        {
                                            "name": "NH 44 Bypass",
                                            "distance": 4200.0,
                                            "duration": 390.0,
                                            "maneuver": {"type": "depart", "location": [77.9624, 9.5680]},
                                        }
                                    ],
                                }
                            ],
                        }
                    ],
                },
            )
        return httpx.Response(404)

    adapter = OSRMAdapter(
        base_url="http://localhost:5000",
        transport=httpx.MockTransport(_mock_osrm),
    )
    matrix = adapter.compute_distance_duration_matrix([(9.5680, 77.9624), (9.4533, 77.7980)])
    assert matrix is not None
    distances, durations = matrix
    assert distances[0][1] == 4200.0
    assert durations[0][1] == 390.0

    alts = compute_alternative_road_routes(
        source_lat=9.5680,
        source_lng=77.9624,
        dest_lat=9.4533,
        dest_lng=77.7980,
        vehicle_type=VehicleType.VAN,
        provider="osrm",
        osrm_adapter=adapter,
    )
    assert alts["traffic_available"] is False
    assert alts["traffic_mode"] == "STATIC_POSTED_SPEEDS"
    assert alts["provider_used"] == "OSRM_ROAD_NETWORK"
    assert alts["alternatives"][0]["live_traffic_aware"] is False


def test_payment_simulator_test_label_webhook_replay_and_cash_on_pickup(db_session):
    customer = db_session.query(User).filter(User.role == UserRole.CUSTOMER).first()
    staff = db_session.query(User).filter(User.role == UserRole.BRANCH_MANAGER).first()
    branch = db_session.query(Branch).first()
    org = db_session.query(Organization).first()
    assert customer and staff and branch and org

    parcel = _make_test_parcel(
        tracking_number="LF-P21-PAY-001",
        org_id=org.id,
        branch_id=branch.id,
        customer_id=customer.id,
        total_charge=180.0,
    )
    db_session.add(parcel)
    db_session.commit()
    db_session.refresh(parcel)

    order = PaymentGatewayService.create_payment_order(
        db_session,
        customer,
        PaymentCreateOrderRequest(
            parcel_id=parcel.id,
            provider="DEMO",
            payment_method="UPI",
            idempotency_key="p21-demo-upi-001",
        ),
    )
    serialized = PaymentResponse.model_validate(order).model_dump()
    assert serialized["is_simulated"] is True
    assert serialized["simulation_label"] == "TEST_TRANSACTION"

    payload_bytes = json.dumps(
        {
            "event_id": "evt_p21_dup_001",
            "event": "payment.captured",
            "provider_order_id": order.provider_order_id,
            "provider_payment_id": "demo_pay_wh_001",
        }
    ).encode("utf-8")
    sig = DemoPaymentProvider.sign_sandbox_payload(payload_bytes)
    evt1, pay1 = PaymentGatewayService.process_webhook(db_session, "DEMO", payload_bytes, sig)
    assert evt1.processing_status == "PROCESSED"
    assert pay1 is not None and pay1.status == "CAPTURED"

    # Duplicate webhook event must not re-process or corrupt state
    evt2, _ = PaymentGatewayService.process_webhook(db_session, "DEMO", payload_bytes, sig)
    assert evt2.id == evt1.id

    # Cash-at-pickup simulation works independently
    cash_parcel = _make_test_parcel(
        tracking_number="LF-P21-CASH-001",
        org_id=org.id,
        branch_id=branch.id,
        customer_id=customer.id,
        total_charge=95.0,
    )
    db_session.add(cash_parcel)
    db_session.commit()
    db_session.refresh(cash_parcel)

    cash_rec = CashAndCODService.record_cash_collection(
        db_session,
        staff,
        CashCollectionRequest(
            parcel_id=cash_parcel.id,
            collected_shipping_amount=Decimal("95.00"),
            collection_stage="PICKUP",
            notes="Phase 21 simulated cash pickup collection",
        ),
    )
    assert cash_rec.status == "COLLECTED"
    db_session.refresh(cash_parcel)
    assert cash_parcel.payment_status == PaymentStatus.PAID
    assert cash_parcel.payment_method == "CASH_ON_PICKUP"


def test_phase21_env_templates_compose_and_scripts_exist():
    from pathlib import Path

    repo_root = Path(__file__).resolve().parents[3]
    backend_local_env = (repo_root / "backend" / ".env.local.example").read_text(encoding="utf-8")
    backend_prod_env = (repo_root / "backend" / ".env.production.example").read_text(encoding="utf-8")
    frontend_local_env = (repo_root / "frontend" / ".env.local.example").read_text(encoding="utf-8")
    frontend_prod_env = (repo_root / "frontend" / ".env.production.example").read_text(encoding="utf-8")
    compose_vnr = (repo_root / "docker-compose.virudhunagar.yml").read_text(encoding="utf-8")

    assert "logiflows_local" in backend_local_env
    assert "STORAGE_PROVIDER=local" in backend_local_env
    assert "http://localhost:5000" in backend_local_env
    assert "ENABLE_DOCS=false" in backend_prod_env
    assert "PAYMENT_SANDBOX_ENABLED=false" in backend_prod_env

    assert "VITE_MAP_TILE_URL=" in frontend_local_env
    assert "VITE_MAP_TILE_URL=" in frontend_prod_env
    assert "logiflows-osrm" in compose_vnr
    assert "logiflows_local" in compose_vnr
    assert "logiflows-postgres" in compose_vnr
    assert (repo_root / "deploy" / "osrm" / "prepare_virudhunagar_osrm.ps1").is_file()
    assert (repo_root / "deploy" / "osrm" / "prepare_virudhunagar_osrm.sh").is_file()
