from typing import List, Optional, Union
import json
import os
from pydantic import AnyHttpUrl, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    PROJECT_NAME: str = "LogiFlows Courier Management System"
    SERVICE_NAME: str = "logiflows-backend"
    LOG_LEVEL: str = "INFO"
    API_V1_STR: str = "/api/v1"
    ENVIRONMENT: str = "development"
    DEBUG: bool = False
    ALLOWED_HOSTS: str = "*"
    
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
    CORS_ORIGIN_REGEX: str = r"^https://[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)*\.vercel\.app$"
    
    FIRST_SUPERADMIN_EMAIL: str = "superadmin@logiflows.com"
    FIRST_SUPERADMIN_PASSWORD: str = "Logi@123"
    
    RATE_LIMIT_MAX_REQUESTS: int = 100
    RATE_LIMIT_WINDOW_SECONDS: int = 60
    RATE_LIMIT_REDIS_ENABLED: bool = True
    LOGIN_MAX_FAILED_ATTEMPTS: int = 10
    LOGIN_LOCKOUT_SECONDS: int = 300
    DB_POOL_SIZE: int = 10
    DB_MAX_OVERFLOW: int = 20
    DB_POOL_RECYCLE_SECONDS: int = 1800
    GPS_RETENTION_DAYS: int = 90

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
    PICKUP_OTP_EXPIRY_SECONDS: int = 172800  # 48 hours default; set e.g. 300 for fast local OTP tests
    OTP_MAX_ATTEMPTS: int = 5
    OTP_RESEND_COOLDOWN_SECONDS: int = 30
    STORAGE_PROVIDER: str = "local"  # "local" | "firebase" | "s3"
    LOCAL_STORAGE_DIR: str = "./local_storage"

    # Phase 18.1 — District-Level Regional Architecture & Prototype Configuration
    DEPLOYMENT_PROFILE: str = "virudhunagar_prototype"  # "virudhunagar_prototype" | "tamil_nadu_statewide"
    ACTIVE_STATE: str = "TN"
    ACTIVE_DISTRICTS: str = "VIRUDHUNAGAR"
    ALLOW_INTER_DISTRICT_SHIPMENTS: bool = False
    STRICT_DISTRICT_BOUNDARY_ENFORCEMENT: Optional[bool] = None
    DEMO_DATA_ENABLED: Optional[bool] = None
    PROTOTYPE_DB_NAME: str = "logiflows_virudhunagar"

    # Manual-First Operational Mode & Feature Gates (§3 / §32)
    LOGISTICS_WORKFLOW_MODE: str = "manual"  # "manual" | "auto"
    AUTO_PICKUP_ASSIGNMENT_ENABLED: bool = False
    AUTO_LAST_MILE_ASSIGNMENT_ENABLED: bool = False
    AUTO_VEHICLE_ALLOCATION_ENABLED: bool = False
    AUTO_BRANCH_SELECTION_ENABLED: bool = False
    DEMO_FEATURES_ENABLED: Optional[bool] = None
    EXPOSE_TEST_OTP: bool = False
    SIMULATED_GPS_ALLOWED: Optional[bool] = None
    ENABLE_DOCS: Optional[bool] = None
    EXPOSE_API_DOCS: Optional[bool] = None
    EXTERNAL_COURIER_INTEGRATIONS_ENABLED: bool = True
    EMAIL_NOTIFICATIONS_ENABLED: bool = False
    SMS_NOTIFICATIONS_ENABLED: bool = False
    N8N_ENABLED: bool = False
    INTELLIGENT_ETA_ENABLED: bool = True
    ROUTE_OPTIMIZATION_ENABLED: bool = True
    LIVE_TRACKING_ENABLED: bool = True
    QR_VERIFICATION_ENABLED: bool = True
    NOTIFICATIONS_ENABLED: bool = True

    # Phase 16 — AI Delay Prediction, Intelligent ETA & MLOps Configuration
    ML_ENABLED: bool = True
    ML_TRAINING_ENABLED: bool = True
    ML_SYNTHETIC_TRAINING_ALLOWED: Optional[bool] = None
    ML_ARTIFACT_DIR: str = "./ml_artifacts"
    ML_MODEL_SIGNATURE_SECRET: str = ""
    ML_PREDICTION_COOLDOWN_SECONDS: int = 300
    ML_PREDICTION_RETENTION_DAYS: int = 180
    ML_MIN_TRAINING_RECORDS: int = 50
    ML_FEATURE_SCHEMA_VERSION: str = "1.0.0"
    ML_CROSS_COMPANY_TRAINING_POLICY: str = "TENANT_ISOLATED"  # "TENANT_ISOLATED" | "AUTHORIZED_FEDERATED"
    ML_RISK_MEDIUM_THRESHOLD: float = 0.30
    ML_RISK_HIGH_THRESHOLD: float = 0.60
    ML_RISK_CRITICAL_THRESHOLD: float = 0.80
    ML_SIGNIFICANT_ETA_CHANGE_MINUTES: float = 20.0
    ML_DRIFT_PSI_THRESHOLD: float = 0.25
    ML_MAX_MAE_DEGRADATION_SECONDS: float = 7200.0
    ML_MONITORING_MIN_SAMPLES: int = 20
    ML_RETRAINING_CADENCE_DAYS: int = 30

    @property
    def is_production(self) -> bool:
        return (self.ENVIRONMENT or "").strip().lower() == "production"

    @property
    def is_staging(self) -> bool:
        return (self.ENVIRONMENT or "").strip().lower() == "staging"

    @property
    def demo_features_active(self) -> bool:
        if self.is_production:
            return False
        if self.DEMO_DATA_ENABLED is not None:
            return bool(self.DEMO_DATA_ENABLED)
        if self.DEMO_FEATURES_ENABLED is not None:
            return bool(self.DEMO_FEATURES_ENABLED)
        return (self.ENVIRONMENT or "").strip().lower() in {"development", "test"}

    @property
    def active_district_list(self) -> List[str]:
        return [d.strip().upper() for d in (self.ACTIVE_DISTRICTS or "").split(",") if d.strip()]

    @property
    def simulated_gps_permitted(self) -> bool:
        if self.is_production:
            return False
        if self.SIMULATED_GPS_ALLOWED is not None:
            return bool(self.SIMULATED_GPS_ALLOWED)
        return self.demo_features_active

    @property
    def api_docs_enabled(self) -> bool:
        """Control Swagger/OpenAPI/ReDoc independently of DEBUG and ENVIRONMENT when ENABLE_DOCS is set."""
        if self.ENABLE_DOCS is not None:
            return bool(self.ENABLE_DOCS)
        if self.EXPOSE_API_DOCS is not None:
            return bool(self.EXPOSE_API_DOCS)
        return not self.is_production

    @property
    def allowed_host_list(self) -> List[str]:
        raw = (self.ALLOWED_HOSTS or "*").strip()
        if not raw or raw == "*":
            return ["*"]
        if raw.startswith("["):
            parsed = json.loads(raw)
            items = [str(item).strip() for item in parsed if str(item).strip()]
        else:
            items = [part.strip() for part in raw.split(",") if part.strip()]
        cleaned: List[str] = []
        for host in items:
            if "<" in host or ">" in host:
                continue
            normalized = host.removeprefix("https://").removeprefix("http://").split("/", 1)[0].strip()
            if normalized and normalized not in cleaned:
                cleaned.append(normalized)
        render_host = (os.getenv("RENDER_EXTERNAL_HOSTNAME") or "").strip()
        if render_host:
            norm_render = render_host.removeprefix("https://").removeprefix("http://").split("/", 1)[0].strip()
            if norm_render and "*" not in cleaned and norm_render not in cleaned:
                cleaned.append(norm_render)
        return cleaned or ["*"]

    @property
    def effective_cors_origins(self) -> List[str]:
        origins = [o.strip().rstrip("/") for o in (self.CORS_ORIGINS or []) if isinstance(o, str) and o.strip()]
        render_url = (os.getenv("RENDER_EXTERNAL_URL") or "").strip().rstrip("/")
        if render_url and "*" not in origins and render_url not in origins:
            origins.append(render_url)
        return origins

    @property
    def effective_cors_origin_regex(self) -> Optional[str]:
        raw = (self.CORS_ORIGIN_REGEX or "").strip()
        return raw or None

    @property
    def is_manual_mode(self) -> bool:
        return (self.LOGISTICS_WORKFLOW_MODE or "manual").strip().lower() != "auto"

    @property
    def ml_synthetic_permitted(self) -> bool:
        if self.is_production:
            return False
        if self.ML_SYNTHETIC_TRAINING_ALLOWED is not None:
            return bool(self.ML_SYNTHETIC_TRAINING_ALLOWED)
        return True

    @property
    def payment_sandbox_active(self) -> bool:
        if self.is_production:
            return False
        if self.PAYMENT_SANDBOX_ENABLED is not None:
            return bool(self.PAYMENT_SANDBOX_ENABLED)
        return (self.ENVIRONMENT or "").strip().lower() in {"development", "test"}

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

    # Phase 17 — External Notification Providers, n8n, Caching, GPS Cooldowns & Retention Policies
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM_EMAIL: str = "noreply@logiflows.example"
    SMTP_USE_TLS: bool = True
    SMS_WEBHOOK_URL: str = ""
    WEB_PUSH_WEBHOOK_URL: str = ""
    N8N_WEBHOOK_URL: str = ""
    N8N_WEBHOOK_SECRET: str = ""
    NOTIFICATION_PROVIDER_TIMEOUT_SECONDS: float = 5.0
    NOTIFICATION_CIRCUIT_BREAKER_THRESHOLD: int = 3
    NOTIFICATION_CIRCUIT_COOLDOWN_SECONDS: int = 60
    NOTIFICATION_MOCK_IN_NONPROD: bool = True

    CACHE_DEFAULT_TTL_SECONDS: int = 60
    GPS_AVAILABLE_INTERVAL_SECONDS: int = 20
    GPS_ACTIVE_NAV_INTERVAL_SECONDS: int = 5
    GPS_STATIONARY_INTERVAL_SECONDS: int = 60
    GPS_RECALC_COOLDOWN_SECONDS: int = 45
    GPS_RECALC_MIN_DISTANCE_METERS: float = 150.0

    RETENTION_GPS_DAYS: int = 90
    RETENTION_OUTBOX_DAYS: int = 30
    RETENTION_JOBS_DAYS: int = 30
    RETENTION_NOTIF_ATTEMPTS_DAYS: int = 60
    RETENTION_WEBHOOK_DAYS: int = 60

    # Phase 18 — Intelligent Billing, Dynamic Pricing, Digital Payments & Financial Ledger
    DEFAULT_CURRENCY: str = "INR"
    QUOTATION_VALIDITY_MINUTES: int = 60
    VOLUMETRIC_DIVISOR: int = 5000
    PAYMENT_SANDBOX_ENABLED: Optional[bool] = None
    RAZORPAY_ENABLED: bool = False
    RAZORPAY_KEY_ID: str = ""
    RAZORPAY_KEY_SECRET: str = ""
    RAZORPAY_WEBHOOK_SECRET: str = ""
    PAYMENT_PROVIDER_TIMEOUT_SECONDS: float = 10.0
    PAYMENT_CIRCUIT_BREAKER_THRESHOLD: int = 3
    PAYMENT_CIRCUIT_COOLDOWN_SECONDS: int = 60
    REFUND_MAKER_CHECKER_THRESHOLD_INR: float = 1000.0
    SETTLEMENT_MAKER_CHECKER_REQUIRED: bool = True
    DEFAULT_FUEL_PRICE_INR: float = 102.0
    DEFAULT_EV_ENERGY_RATE_INR: float = 8.5

    # Phase 19 — Hybrid Cloud Migration (Neon PostgreSQL, Firebase Auth/RTDB/FCM, Cloud Run & Vercel)
    AUTH_PROVIDER: str = "jwt"  # "jwt" | "firebase" | "hybrid"
    FIREBASE_ENABLED: bool = False
    FIREBASE_PROJECT_ID: str = ""
    FIREBASE_DATABASE_URL: str = ""
    FIREBASE_STORAGE_BUCKET: str = ""
    FIREBASE_CREDENTIALS_JSON: str = ""
    FIREBASE_CREDENTIALS_PATH: str = ""
    FIREBASE_CREDENTIALS_FILE: str = ""
    FIREBASE_AUTH_EMULATOR_HOST: str = ""
    FIREBASE_DATABASE_EMULATOR_HOST: str = ""
    FIREBASE_REQUIRE_EMAIL_VERIFIED: bool = False
    FIREBASE_ALLOW_AUTO_LINK_ON_VERIFIED_EMAIL: bool = False
    FIREBASE_REALTIME_GPS_ENABLED: bool = False
    FIREBASE_PUSH_ENABLED: bool = False
    FIREBASE_STORAGE_ENABLED: bool = False
    GPS_UPDATE_INTERVAL_SECONDS: int = 30
    ROUTING_SOLVER_TIME_LIMIT_SECONDS: float = 3.0
    DATABASE_MIGRATION_URL: str = ""
    DB_CONNECT_TIMEOUT_SECONDS: int = 5
    DB_QUERY_TIMEOUT_MS: int = 0
    DB_POOL_MODE: str = "standard"  # "standard" | "render_small" | "cloud_run_small" | "serverless_nullpool"
    DB_SSL_MODE: str = ""
    BACKGROUND_WORKER_MODE: str = "in_process"  # "in_process" | "external" | "external_worker" | "external_ubuntu" | "request_bounded" | "cloud_scheduler" | "disabled"
    WORKER_HEARTBEAT_STALE_SECONDS: int = 90
    WORKER_TRIGGER_SECRET: str = ""
    CLOUD_SCHEDULER_ALLOW_OIDC: bool = False

    @property
    def worker_supports_continuous_dispatch(self) -> bool:
        mode = (self.BACKGROUND_WORKER_MODE or "in_process").strip().lower()
        return mode in {"in_process", "external", "external_worker", "external_ubuntu"}

    model_config = SettingsConfigDict(
        env_file=(
            None
            if os.getenv("ENVIRONMENT", "").strip().lower() == "test"
            else (
                os.getenv("LOGIFLOWS_ENV_FILE").strip()
                if os.getenv("LOGIFLOWS_ENV_FILE")
                else (".env", "backend/.env", "../.env")
            )
        ),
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
            if self.effective_cors_origin_regex in {".*", "^.*$", "*"}:
                raise ValueError("Production environment does not allow unrestricted wildcard in CORS_ORIGIN_REGEX.")
            if self.DATABASE_URL.startswith("sqlite"):
                raise ValueError("Production environment requires PostgreSQL; SQLite is not allowed.")
            if "logiflows_pass" in self.DATABASE_URL or "<" in self.DATABASE_URL:
                raise ValueError("Production DATABASE_URL cannot use default or placeholder credentials.")
            if self.DEBUG:
                raise ValueError("DEBUG must be disabled in production.")
            if self.EXPOSE_TEST_OTP:
                raise ValueError("EXPOSE_TEST_OTP must be disabled in production.")
            if self.DEMO_FEATURES_ENABLED is True or self.DEMO_DATA_ENABLED is True:
                raise ValueError("DEMO_FEATURES_ENABLED and DEMO_DATA_ENABLED must be disabled in production.")
            if self.SIMULATED_GPS_ALLOWED is True:
                raise ValueError("SIMULATED_GPS_ALLOWED must be disabled in production.")
            if self.ML_SYNTHETIC_TRAINING_ALLOWED is True:
                raise ValueError("ML_SYNTHETIC_TRAINING_ALLOWED must be disabled in production by default.")
            if self.PAYMENT_SANDBOX_ENABLED is True:
                raise ValueError("PAYMENT_SANDBOX_ENABLED must be disabled in production.")
            if self.RAZORPAY_ENABLED and (
                not self.RAZORPAY_KEY_ID
                or not self.RAZORPAY_KEY_SECRET
                or "<" in self.RAZORPAY_KEY_ID
                or "<" in self.RAZORPAY_KEY_SECRET
            ):
                raise ValueError("RAZORPAY_ENABLED requires valid RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET in production.")
            if "sslmode=disable" in self.DATABASE_URL.lower():
                raise ValueError("Production DATABASE_URL must not disable TLS/SSL.")
            auth_mode = (self.AUTH_PROVIDER or "jwt").strip().lower()
            if auth_mode not in {"jwt", "firebase", "hybrid"}:
                raise ValueError(f"Unsupported AUTH_PROVIDER '{self.AUTH_PROVIDER}'.")
            if auth_mode in {"firebase", "hybrid"} and not self.FIREBASE_ENABLED:
                raise ValueError("AUTH_PROVIDER='firebase'/'hybrid' requires FIREBASE_ENABLED=true in production.")
            if self.FIREBASE_ENABLED and not self.FIREBASE_PROJECT_ID:
                raise ValueError("FIREBASE_ENABLED=true requires FIREBASE_PROJECT_ID in production.")
            if self.FIREBASE_REALTIME_GPS_ENABLED and not self.FIREBASE_DATABASE_URL:
                raise ValueError("FIREBASE_REALTIME_GPS_ENABLED=true requires FIREBASE_DATABASE_URL in production.")
            valid_worker_modes = {
                "in_process",
                "external",
                "external_worker",
                "external_ubuntu",
                "request_bounded",
                "cloud_scheduler",
                "disabled",
            }
            if (self.BACKGROUND_WORKER_MODE or "in_process").strip().lower() not in valid_worker_modes:
                raise ValueError(f"Unsupported BACKGROUND_WORKER_MODE={self.BACKGROUND_WORKER_MODE!r}")
            if self.BACKGROUND_WORKER_MODE == "cloud_scheduler" and not (
                self.WORKER_TRIGGER_SECRET or self.CLOUD_SCHEDULER_ALLOW_OIDC
            ):
                raise ValueError(
                    "BACKGROUND_WORKER_MODE='cloud_scheduler' requires WORKER_TRIGGER_SECRET or CLOUD_SCHEDULER_ALLOW_OIDC."
                )
            if (self.ROUTING_PROVIDER or "local").strip().lower() not in {"local", "openrouteservice", "osrm"}:
                raise ValueError(f"Unsupported ROUTING_PROVIDER={self.ROUTING_PROVIDER!r}")
            if (self.DEPLOYMENT_PROFILE or "virudhunagar_prototype").strip().lower() not in {
                "virudhunagar_prototype",
                "tamil_nadu_statewide",
            }:
                raise ValueError(f"Unsupported DEPLOYMENT_PROFILE={self.DEPLOYMENT_PROFILE!r}")
        elif env == "staging":
            if self.DATABASE_URL.startswith("sqlite"):
                raise ValueError("Staging environment requires PostgreSQL; SQLite is not allowed.")
            if "sslmode=disable" in self.DATABASE_URL.lower():
                raise ValueError("Staging DATABASE_URL must not disable TLS/SSL.")
            if not self.SECRET_KEY or "<" in self.SECRET_KEY or len(self.SECRET_KEY) < 32:
                raise ValueError("Staging environment requires an explicit SECRET_KEY >= 32 characters.")
            if "*" in self.CORS_ORIGINS:
                raise ValueError("Staging environment does not allow wildcard '*' in CORS_ORIGINS.")
            auth_mode = (self.AUTH_PROVIDER or "jwt").strip().lower()
            if auth_mode not in {"jwt", "firebase", "hybrid"}:
                raise ValueError(f"Unsupported AUTH_PROVIDER '{self.AUTH_PROVIDER}'.")
            if auth_mode in {"firebase", "hybrid"} and not self.FIREBASE_ENABLED:
                raise ValueError("AUTH_PROVIDER='firebase'/'hybrid' requires FIREBASE_ENABLED=true in staging.")
            if self.FIREBASE_ENABLED and not self.FIREBASE_PROJECT_ID:
                raise ValueError("FIREBASE_ENABLED=true requires FIREBASE_PROJECT_ID in staging.")
            if self.FIREBASE_REALTIME_GPS_ENABLED and not self.FIREBASE_DATABASE_URL:
                raise ValueError("FIREBASE_REALTIME_GPS_ENABLED=true requires FIREBASE_DATABASE_URL in staging.")
            if (self.BACKGROUND_WORKER_MODE or "in_process").strip().lower() not in {
                "in_process",
                "external",
                "external_worker",
                "external_ubuntu",
                "request_bounded",
                "cloud_scheduler",
                "disabled",
            }:
                raise ValueError(f"Unsupported BACKGROUND_WORKER_MODE={self.BACKGROUND_WORKER_MODE!r}")
            if (self.ROUTING_PROVIDER or "local").strip().lower() not in {"local", "openrouteservice", "osrm"}:
                raise ValueError(f"Unsupported ROUTING_PROVIDER={self.ROUTING_PROVIDER!r}")
        return self


settings = Settings()

