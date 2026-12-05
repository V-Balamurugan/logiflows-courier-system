from typing import List, Union
from pydantic import AnyHttpUrl, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
import json


class Settings(BaseSettings):
    PROJECT_NAME: str = "LogiFlows Courier Management System"
    API_V1_STR: str = "/api/v1"
    ENVIRONMENT: str = "development"
    
    SECRET_KEY: str = "logiflows-production-super-secret-key-32-chars-minimum-needed-for-jwt-signing"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440  # 24 hours
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    
    DATABASE_URL: str = "sqlite:///./logiflows.db"
    
    CORS_ORIGINS: List[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:8000",
    ]
    
    FIRST_SUPERADMIN_EMAIL: str = "superadmin@logiflows.com"
    FIRST_SUPERADMIN_PASSWORD: str = "Logi@123"
    
    RATE_LIMIT_MAX_REQUESTS: int = 100
    RATE_LIMIT_WINDOW_SECONDS: int = 60

    # Routing & Map Integration (Phase 15)
    ROUTING_PROVIDER: str = "local"  # "local" | "openrouteservice" | "osrm"
    ORS_API_KEY: str = ""
    ORS_BASE_URL: str = "https://api.openrouteservice.org"
    OSRM_BASE_URL: str = "https://router.project-osrm.org"
    ROUTING_TIMEOUT_SECONDS: float = 8.0
    ROUTING_MAX_RETRIES: int = 2

    # Redis Pub/Sub & Real-Time Telemetry
    REDIS_URL: str = ""
    OFF_ROUTE_THRESHOLD_METERS: float = 300.0
    ROUTE_DELAY_THRESHOLD_MINUTES: float = 15.0
    STALE_GPS_THRESHOLD_SECONDS: float = 120.0
    TELEMETRY_RATE_LIMIT_SECONDS: float = 3.0

    # Notification & Delivery Settings
    NOTIFICATION_PROVIDER_DEFAULT: str = "CONSOLE"
    MSG91_AUTH_KEY: str = ""
    GUPSHUP_API_KEY: str = ""
    TWILIO_ACCOUNT_SID: str = ""
    TWILIO_AUTH_TOKEN: str = ""
    REQUIRE_POD_FOR_DELIVERY: bool = False
    DELIVERY_OTP_EXPIRY_SECONDS: int = 300
    DELIVERY_OTP_MAX_ATTEMPTS: int = 5
    DELIVERY_OTP_RESEND_COOLDOWN_SECONDS: int = 30

    # Manual-First Operational Mode & Feature Gates (§3)
    LOGISTICS_WORKFLOW_MODE: str = "manual"  # "manual" | "auto"
    AUTO_PICKUP_ASSIGNMENT_ENABLED: bool = False
    AUTO_LAST_MILE_ASSIGNMENT_ENABLED: bool = False
    AUTO_VEHICLE_ALLOCATION_ENABLED: bool = False
    AUTO_BRANCH_SELECTION_ENABLED: bool = False
    ROUTE_OPTIMIZATION_ENABLED: bool = True
    LIVE_TRACKING_ENABLED: bool = True
    QR_VERIFICATION_ENABLED: bool = True
    NOTIFICATIONS_ENABLED: bool = True

    @property
    def is_manual_mode(self) -> bool:
        return (self.LOGISTICS_WORKFLOW_MODE or "manual").strip().lower() != "auto"

    # GPFD Intelligent Auto-Dispatch Configuration (§52)
    AUTO_DISPATCH_ENABLED: bool = False
    DISPATCH_INITIAL_RADIUS_METERS: int = 1000
    DISPATCH_RADIUS_STEPS_METERS: str = "1000,2000,3000,5000"
    DISPATCH_MAX_RADIUS_METERS: int = 5000
    DISPATCH_OFFER_BATCH_SIZE: int = 5
    DISPATCH_OFFER_TIMEOUT_SECONDS: int = 15
    DISPATCH_MAX_DURATION_SECONDS: int = 900
    DISPATCH_LOCATION_MAX_AGE_SECONDS: int = 60
    DISPATCH_LOCATION_MAX_ACCURACY_METERS: float = 50.0
    DISPATCH_HEARTBEAT_TIMEOUT_SECONDS: int = 180
    DISPATCH_RETRY_COOLDOWN_SECONDS: int = 15
    DISPATCH_MAX_OFFERS_PER_AGENT: int = 3
    DISPATCH_MAX_AGENT_WORKLOAD: int = 3
    DISPATCH_ETA_CAP_SECONDS: int = 1800
    DISPATCH_IDLE_CAP_SECONDS: int = 3600
    DISPATCH_SCHEDULED_PICKUP_LEAD_MINUTES: int = 45
    DISPATCH_ETA_WEIGHT: float = 0.40
    DISPATCH_WORKLOAD_WEIGHT: float = 0.30
    DISPATCH_IDLE_WEIGHT: float = 0.20
    DISPATCH_FAIRNESS_WEIGHT: float = 0.10
    DISPATCH_ALLOW_CROSS_COMPANY: bool = False
    DISPATCH_ALLOW_CROSS_BRANCH: bool = False
    DISPATCH_WORKER_POLL_SECONDS: float = 1.0
    DISPATCH_WORKER_LEASE_SECONDS: int = 30
    DISPATCH_ENABLE_BACKGROUND_WORKER: bool = True
    
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore"
    )

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def assemble_cors_origins(cls, v: Union[str, List[str]]) -> List[str]:
        if isinstance(v, str) and not v.startswith("["):
            return [i.strip() for i in v.split(",") if i.strip()]
        elif isinstance(v, str) and v.startswith("["):
            return json.loads(v)
        elif isinstance(v, list):
            return v
        return []

    @model_validator(mode="after")
    def validate_production_settings(self) -> "Settings":
        env = (self.ENVIRONMENT or "").strip().lower()
        if env == "production":
            insecure_defaults = [
                "logiflows-production-super-secret-key-32-chars-minimum-needed-for-jwt-signing",
                "secret",
                "changeme",
                "admin",
                "password",
                "12345678",
                "default",
                "<SET_ME>",
            ]
            if not self.SECRET_KEY or self.SECRET_KEY in insecure_defaults or len(self.SECRET_KEY) < 32:
                raise ValueError(
                    "Production environment requires an explicit, secure SECRET_KEY of at least 32 characters set via environment."
                )
            if "*" in self.CORS_ORIGINS:
                raise ValueError("Production environment does not allow wildcard '*' in CORS_ORIGINS.")
            if self.DATABASE_URL.startswith("sqlite"):
                raise ValueError("Production environment requires PostgreSQL; SQLite is not allowed.")
        return self


settings = Settings()

