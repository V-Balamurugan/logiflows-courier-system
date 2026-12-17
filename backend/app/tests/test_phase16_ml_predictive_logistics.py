"""Phase 16 ML automated test suite: leakage prevention, split integrity, training, registry tampering, fallback & §41 Madurai-Coimbatore E2E."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import time

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, settings
from app.core.security import get_password_hash
from app.ml.data_extraction import generate_synthetic_tamil_nadu_dataset, get_dataset_inventory
from app.ml.data_validation import assert_no_leakage_or_pii_columns, validate_dataset
from app.ml.evaluation import chronological_shipment_split
from app.ml.inference import predict_for_parcel, record_actual_outcome_for_parcel
from app.ml.preprocessing import prepare_feature_frame
from app.ml.registry import clear_model_cache, load_verified_artifact
from app.models import Branch, Organization, Parcel, User, Vehicle
from app.models.enums import OperatingStatus, ParcelStatus, ServiceType, UserRole, VehicleStatus, VehicleType
from app.models.ml import MLDelayRiskAlert, MLModelRegistry, MLShipmentPrediction


def test_leakage_and_pii_validation_blocks_violations():
    with pytest.raises(ValueError, match="PII/secret"):
        assert_no_leakage_or_pii_columns(["weight_kg", "sender_phone"])

    with pytest.raises(ValueError, match="leakage"):
        assert_no_leakage_or_pii_columns(["weight_kg", "actual_delivery_date"])

    df = generate_synthetic_tamil_nadu_dataset(shipment_count=20, random_seed=7)
    bad = df.copy()
    bad.loc[0, "prediction_timestamp"] = (datetime(2027, 1, 1, tzinfo=timezone.utc)).isoformat()
    with pytest.raises(ValueError, match="leakage"):
        validate_dataset(bad)


def test_chronological_split_and_reproducibility():
    df1 = generate_synthetic_tamil_nadu_dataset(shipment_count=60, random_seed=123)
    df2 = generate_synthetic_tamil_nadu_dataset(shipment_count=60, random_seed=123)
    pd.testing.assert_frame_equal(df1, df2)

    assert (df1["data_source"] == "SYNTHETIC").all()
    tr, va, te = chronological_shipment_split(df1)
    tr_ids = set(tr["shipment_id"])
    va_ids = set(va["shipment_id"])
    te_ids = set(te["shipment_id"])
    assert len(tr_ids & va_ids) == 0
    assert len(tr_ids & te_ids) == 0
    assert len(va_ids & te_ids) == 0
    assert len(tr_ids) + len(va_ids) + len(te_ids) == 60


def test_preprocessing_handles_missing_and_unseen_categories():
    df = pd.DataFrame(
        [
            {
                "weight_kg": None,
                "service_type": "CUSTOM_UNKNOWN_TIER",
                "origin_city": None,
                "vehicle_category": "DRONE_UNKNOWN",
            }
        ]
    )
    cleaned = prepare_feature_frame(df)
    assert cleaned.shape[0] == 1
    assert cleaned["service_type"].iloc[0] == "CUSTOM_UNKNOWN_TIER"
    assert cleaned["origin_city"].iloc[0] == "UNKNOWN"


def test_production_config_blocks_synthetic_training():
    with pytest.raises(ValueError, match="ML_SYNTHETIC_TRAINING_ALLOWED"):
        Settings(
            ENVIRONMENT="production",
            SECRET_KEY="a-very-strong-production-secret-key-32-chars-min",
            DATABASE_URL="postgresql://user:pass@localhost:5432/db",
            CORS_ORIGINS=["https://logiflows.example"],
            ML_SYNTHETIC_TRAINING_ALLOWED=True,
        )


def test_ml_training_registry_tamper_fallback_and_madurai_coimbatore_lifecycle(
    client: TestClient, db_session, tmp_path, monkeypatch
):
    db = db_session
    monkeypatch.setattr(settings, "ML_ARTIFACT_DIR", str(tmp_path / "ml_artifacts"))
    clear_model_cache()

    super_admin = User(
        email="ml.super@logiflows.com",
        hashed_password=get_password_hash("SuperStrong!123"),
        full_name="ML Super Admin",
        role=UserRole.SUPER_ADMIN,
        is_active=True,
    )
    org_a = Organization(name="Madurai Metro Courier", code="MMC-ML", contact_email="ops@mmc.com", is_active=True, is_demo=False)
    org_b = Organization(name="Other Tenant Carrier", code="OTC-ML", contact_email="ops@otc.com", is_active=True, is_demo=False)
    db.add_all([super_admin, org_a, org_b])
    db.flush()

    br_mdu = Branch(
        organization_id=org_a.id,
        branch_code="MDU-01",
        branch_name="Madurai Central",
        address="Anna Nagar, Madurai",
        city="Madurai",
        district="Madurai",
        state="Tamil Nadu",
        pincode="625020",
        contact_email="mdu@mmc.com",
        contact_phone="9840000101",
        latitude=9.9252,
        longitude=78.1198,
        is_hub=True,
        is_active=True,
        operating_status=OperatingStatus.ACTIVE,
        is_demo=False,
    )
    br_cbe = Branch(
        organization_id=org_a.id,
        branch_code="CBE-01",
        branch_name="Coimbatore Hub",
        address="RS Puram, Coimbatore",
        city="Coimbatore",
        district="Coimbatore",
        state="Tamil Nadu",
        pincode="641002",
        contact_email="cbe@mmc.com",
        contact_phone="9840000102",
        latitude=11.0168,
        longitude=76.9558,
        is_hub=True,
        is_active=True,
        operating_status=OperatingStatus.ACTIVE,
        is_demo=False,
    )
    br_b = Branch(
        organization_id=org_b.id,
        branch_code="OTH-01",
        branch_name="Tenant B Branch",
        address="Salem",
        city="Salem",
        district="Salem",
        state="Tamil Nadu",
        pincode="636001",
        contact_email="slm@otc.com",
        contact_phone="9840000103",
        latitude=11.6643,
        longitude=78.1460,
        is_active=True,
        operating_status=OperatingStatus.ACTIVE,
        is_demo=False,
    )
    db.add_all([br_mdu, br_cbe, br_b])
    db.flush()

    mgr_a = User(
        email="mgr.mdu@mmc.com",
        hashed_password=get_password_hash("StrongMgr!123"),
        full_name="Madurai Manager",
        role=UserRole.BRANCH_MANAGER,
        organization_id=org_a.id,
        branch_id=br_mdu.id,
        is_active=True,
        employee_code="EMP-MDU-01",
    )
    mgr_b = User(
        email="mgr.otc@otc.com",
        hashed_password=get_password_hash("StrongMgr!123"),
        full_name="Other Tenant Manager",
        role=UserRole.BRANCH_MANAGER,
        organization_id=org_b.id,
        branch_id=br_b.id,
        is_active=True,
        employee_code="EMP-OTC-01",
    )
    agent_a = User(
        email="agent.mdu@mmc.com",
        hashed_password=get_password_hash("StrongAgt!123"),
        full_name="Arjun Pickup Agent",
        role=UserRole.DELIVERY_AGENT,
        organization_id=org_a.id,
        branch_id=br_mdu.id,
        is_active=True,
        availability_status="AVAILABLE",
        employee_code="EMP-MDU-02",
    )
    cust_a = User(
        email="cust.mdu@mmc.com",
        hashed_password=get_password_hash("StrongCust!123"),
        full_name="Meenakshi Sender",
        role=UserRole.CUSTOMER,
        is_active=True,
    )
    db.add_all([mgr_a, mgr_b, agent_a, cust_a])
    db.flush()

    veh_a = Vehicle(
        organization_id=org_a.id,
        branch_id=br_mdu.id,
        vehicle_number="TN-58-ML-1001",
        vehicle_type=VehicleType.BIKE,
        model="EV Courier",
        max_weight_kg=35.0,
        max_volume_cbm=0.5,
        status=VehicleStatus.AVAILABLE,
        assigned_employee_id=agent_a.id,
        is_active=True,
        is_demo=False,
    )
    db.add(veh_a)
    db.commit()

    # 1. Authenticate roles
    def _login(email: str, password: str) -> dict:
        r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
        assert r.status_code == 200, r.text
        return {"Authorization": f"Bearer {r.json()['access_token']}"}

    h_super = _login("ml.super@logiflows.com", "SuperStrong!123")
    h_mgr_a = _login("mgr.mdu@mmc.com", "StrongMgr!123")
    h_mgr_b = _login("mgr.otc@otc.com", "StrongMgr!123")
    h_cust = _login("cust.mdu@mmc.com", "StrongCust!123")

    # Customer cannot view internal ML status
    assert client.get("/api/v1/ml/status", headers=h_cust).status_code == 403

    # Verify inventory distinguishes real deliveries cleanly
    inv = get_dataset_inventory(db, organization_id=org_a.id)
    assert inv["real_delivered_shipments"] == 0
    assert inv["sufficient_real_history_for_ml"] is False

    # 2. Trigger synchronous training run on 600 synthetic TN shipments & verify evaluation metrics
    t_res = client.post(
        "/api/v1/ml/training-runs",
        headers=h_super,
        json={
            "task_type": "FULL_SUITE",
            "allow_synthetic_fallback": True,
            "synthetic_shipment_count": 600,
            "allow_cross_company": True,
            "random_seed": 42,
            "run_async": False,
        },
    )
    assert t_res.status_code == 202, t_res.text
    run_data = t_res.json()["training_run"]
    assert run_data["status"] == "COMPLETED"
    assert run_data["data_source"] == "SYNTHETIC"
    assert run_data["is_synthetic"] is True
    assert len(run_data["algorithms_compared"]["eta"]) == 5
    assert len(run_data["algorithms_compared"]["delay"]) == 4

    # List models & verify Branch Manager cannot activate global models (403), Super Admin can
    m_res = client.get("/api/v1/ml/models", headers=h_super).json()
    eta_models = [m for m in m_res["models"] if m["task_type"] == "END_TO_END_ETA" and m["status"] == "CANDIDATE"]
    delay_models = [m for m in m_res["models"] if m["task_type"] == "DELAY_CLASSIFICATION" and m["status"] == "CANDIDATE"]
    assert len(eta_models) >= 1
    assert client.post(f"/api/v1/ml/models/{eta_models[0]['id']}/activate", headers=h_mgr_a).status_code == 403

    act_eta = client.post(f"/api/v1/ml/models/{eta_models[0]['id']}/activate", headers=h_super)
    assert act_eta.status_code == 200 and act_eta.json()["is_active"] is True
    if delay_models:
        act_delay = client.post(f"/api/v1/ml/models/{delay_models[0]['id']}/activate", headers=h_super)
        assert act_delay.status_code == 200 and act_delay.json()["is_active"] is True

    # 3. Create §41 Madurai -> Coimbatore parcel under tight deadline to observe prediction + recommendations + delay alert
    now = datetime.now(timezone.utc)
    parcel = Parcel(
        tracking_number="LF-2026-MDUCBE01",
        customer_id=cust_a.id,
        origin_branch_id=br_mdu.id,
        dest_branch_id=br_cbe.id,
        booking_organization_id=org_a.id,
        current_owner_organization_id=org_a.id,
        sender_name="Meenakshi",
        sender_phone="9876500001",
        sender_address="Anna Nagar",
        sender_city="Madurai",
        sender_district="Madurai",
        sender_state="Tamil Nadu",
        sender_pincode="625020",
        origin_latitude=9.9252,
        origin_longitude=78.1198,
        receiver_name="Kovai Receiver",
        receiver_phone="9876500002",
        receiver_address="RS Puram",
        receiver_city="Coimbatore",
        receiver_district="Coimbatore",
        receiver_state="Tamil Nadu",
        receiver_pincode="641002",
        dest_latitude=11.0168,
        dest_longitude=76.9558,
        weight_kg=6.5,
        length_cm=30,
        width_cm=25,
        height_cm=20,
        volumetric_weight_kg=3.0,
        service_type=ServiceType.EXPRESS,
        total_charge=340.0,
        delivery_status=ParcelStatus.BOOKED,
        booking_date=now - timedelta(hours=30),
        expected_delivery_date=now + timedelta(minutes=30),  # Tight remaining budget triggers high/critical risk!
        is_demo=False,
    )
    db.add(parcel)
    db.commit()
    db.refresh(parcel)

    pred_res = client.get("/api/v1/ml/shipments/LF-2026-MDUCBE01/prediction", headers=h_mgr_a)
    assert pred_res.status_code == 200, pred_res.text
    p_json = pred_res.json()
    assert p_json["prediction_source"] == "ML_MODEL"
    assert p_json["predicted_duration_seconds"] >= 60.0
    assert p_json["uncertainty_low_at"] is not None
    assert p_json["uncertainty_high_at"] is not None
    assert len(p_json["stages"]) == 5

    # Check tenant isolation: Org B manager gets 404 on Org A prediction
    assert client.get("/api/v1/ml/shipments/LF-2026-MDUCBE01/prediction", headers=h_mgr_b).status_code == 404

    # Check recommendations preserve manual mode & eligibility
    rec_res = client.get("/api/v1/ml/shipments/LF-2026-MDUCBE01/recommendations", headers=h_mgr_a)
    assert rec_res.status_code == 200
    assert rec_res.json()["manual_approval_required"] is True
    assert len(rec_res.json()["recommended_agents"]) >= 1
    assert "ml_recommendation_score" in rec_res.json()["recommended_agents"][0]

    # Check customer public tracking exposes window safely without internal queue numbers
    pub_res = client.get("/api/v1/tracking/public/LF-2026-MDUCBE01")
    assert pub_res.status_code == 200
    pub_json = pub_res.json()
    assert pub_json["predicted_delivery_window_start"] is not None
    assert "eta_disclaimer" in pub_json
    assert "branch_sorting_backlog" not in pub_json

    # 4. Simulate artifact tampering -> deterministic baseline fallback activates safely!
    reg_row = db.query(MLModelRegistry).filter(MLModelRegistry.id == eta_models[0]["id"]).first()
    artifact_file = Path(reg_row.artifact_path)
    original_bytes = artifact_file.read_bytes()
    artifact_file.write_bytes(original_bytes[:-4] + b"TAMP")
    clear_model_cache()
    with pytest.raises(PermissionError, match="integrity"):
        load_verified_artifact(reg_row)

    fallback_res = client.post("/api/v1/ml/shipments/LF-2026-MDUCBE01/recalculate", headers=h_mgr_a)
    assert fallback_res.status_code == 200
    assert fallback_res.json()["prediction_source"] == "DETERMINISTIC_BASELINE"
    assert fallback_res.json()["is_fallback"] is True

    # Restore valid artifact & test rollback flow (train a second model & roll back)
    artifact_file.write_bytes(original_bytes)
    t_res2 = client.post(
        "/api/v1/ml/training-runs",
        headers=h_super,
        json={
            "task_type": "END_TO_END_ETA",
            "allow_synthetic_fallback": True,
            "synthetic_shipment_count": 550,
            "allow_cross_company": True,
            "random_seed": 99,
            "run_async": False,
        },
    )
    assert t_res2.status_code == 202
    second_id = t_res2.json()["training_run"]["selected_model_id"]
    if second_id:
        r_act2 = client.post(f"/api/v1/ml/models/{second_id}/activate", headers=h_super)
        if r_act2.status_code == 200:
            rb_res = client.post(f"/api/v1/ml/models/{eta_models[0]['id']}/rollback", headers=h_super)
            assert rb_res.status_code == 200 and rb_res.json()["is_active"] is True

    # 5. Complete delivery outcome & verify MLOps outcome error + monitoring sweep
    parcel.delivery_status = ParcelStatus.DELIVERED
    parcel.actual_delivery_date = now + timedelta(minutes=45)
    db.commit()
    updated_outcomes = record_actual_outcome_for_parcel(db, parcel)
    assert updated_outcomes >= 1

    mon_res = client.post("/api/v1/ml/monitoring/sweep", headers=h_super)
    assert mon_res.status_code == 200
    assert mon_res.json()["completed_outcomes_count"] >= 1
    assert mon_res.json()["mae_seconds"] is not None
