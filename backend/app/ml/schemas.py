"""Pydantic schemas for Phase 16 ML training, model governance, predictions, alerts, and monitoring."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class TrainingRunCreateRequest(BaseModel):
    task_type: str = Field(default="FULL_SUITE", pattern="^(FULL_SUITE|END_TO_END_ETA|DELAY_CLASSIFICATION|STAGE_ETA)$")
    organization_id: Optional[int] = None
    allow_synthetic_fallback: bool = False
    synthetic_shipment_count: int = Field(default=5000, ge=500, le=25000)
    allow_cross_company: bool = False
    random_seed: int = Field(default=42, ge=1, le=999999)
    auto_activate_if_better: bool = False
    run_async: bool = True


class ModelActivationRequest(BaseModel):
    reason: Optional[str] = Field(default=None, max_length=255)


class BatchRecalculateRequest(BaseModel):
    organization_id: Optional[int] = None
    branch_id: Optional[int] = None
    limit: int = Field(default=100, ge=1, le=500)


class StageEstimateOut(BaseModel):
    stage_name: str
    stage_order: int
    is_completed: bool
    is_skipped: bool
    predicted_duration_seconds: float
    predicted_duration_minutes: float
    model_version: str
    prediction_source: str
    notes: Optional[str] = None


class ExplanationFactorOut(BaseModel):
    factor: str
    label: str
    impact_direction: str
    magnitude: float
    detail: str


class ShipmentPredictionOut(BaseModel):
    id: Optional[int] = None
    tracking_number: str
    parcel_id: int
    organization_id: int
    shipment_stage: str
    predicted_duration_seconds: float
    predicted_duration_minutes: float
    predicted_delivery_at: Optional[datetime] = None
    uncertainty_low_at: Optional[datetime] = None
    uncertainty_high_at: Optional[datetime] = None
    uncertainty_method: str
    confidence_level: float
    delay_probability: Optional[float] = None
    risk_level: str
    has_promised_deadline: bool
    model_version: str
    prediction_source: str
    is_fallback: bool
    fallback_reason: Optional[str] = None
    trigger_event: str
    customer_message: str
    explanation_factors: List[ExplanationFactorOut] = Field(default_factory=list)
    recommended_action: Optional[str] = None
    disclaimer: str
    inference_latency_ms: float
    predicted_at: datetime
    stages: List[StageEstimateOut] = Field(default_factory=list)


class MLStatusResponse(BaseModel):
    ml_enabled: bool
    training_enabled: bool
    synthetic_training_allowed: bool
    manual_workflow_mode: bool
    feature_schema_version: str
    active_models: Dict[str, Optional[Dict[str, Any]]]
    dataset_inventory: Dict[str, Any]
    recent_monitoring: Optional[Dict[str, Any]] = None
    risk_thresholds: Dict[str, float]
