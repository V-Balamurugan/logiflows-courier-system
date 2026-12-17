"""Structured JSON logging and sensitive secret/OTP/PII redaction utilities."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import logging
import re
from typing import Any, Dict

from app.core.config import settings

_SENSITIVE_PATTERNS = [
    (re.compile(r"(Bearer\s+)[A-Za-z0-9\-_\.]+", re.IGNORECASE), r"\1[REDACTED_TOKEN]"),
    (re.compile(r"(OTP\s+is\s+)\d{6}", re.IGNORECASE), r"\1[REDACTED_OTP]"),
    (re.compile(r'("?(?:password|secret_key|otp_code|signature_data|token|refresh_token)"?\s*[:=]\s*"?)[^"\s,}]+', re.IGNORECASE), r"\1[REDACTED]"),
]


def redact_sensitive_text(message: str) -> str:
    """Scrub passwords, JWT bearer tokens, OTP codes, and signatures from log lines."""
    if not message:
        return ""
    cleaned = str(message)
    for pattern, repl in _SENSITIVE_PATTERNS:
        cleaned = pattern.sub(repl, cleaned)
    return cleaned


class SensitiveDataFilter(logging.Filter):
    """Logging filter redacting secrets and OTP strings before emission."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            rendered = record.getMessage()
            redacted = redact_sensitive_text(rendered)
            if redacted != rendered:
                record.msg = redacted
                record.args = ()
        except Exception:
            pass
        return True


class JsonFormatter(logging.Formatter):
    """Lightweight structured JSON log formatter compatible with Docker & log aggregators."""

    def format(self, record: logging.LogRecord) -> str:
        payload: Dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "service": getattr(settings, "SERVICE_NAME", "logiflows-backend"),
            "environment": getattr(settings, "ENVIRONMENT", "development"),
            "logger": record.name,
            "message": redact_sensitive_text(record.getMessage()),
        }
        for attr in ("request_id", "method", "path", "status_code", "duration_ms", "user_id", "organization_id"):
            val = getattr(record, attr, None)
            if val is not None:
                payload[attr] = val
        if record.exc_info and not settings.is_production:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def configure_structured_logging() -> None:
    """Configure root logger once with structured JSON formatting and secret scrubbing."""
    level_name = (settings.LOG_LEVEL or "INFO").strip().upper()
    level = getattr(logging, level_name, logging.INFO)
    root = logging.getLogger()
    root.setLevel(level)

    formatter: logging.Formatter
    if (settings.ENVIRONMENT or "").strip().lower() in {"production", "staging"}:
        formatter = JsonFormatter()
    else:
        formatter = logging.Formatter("%(asctime)s %(levelname)s [%(name)s] %(message)s")

    redact_filter = SensitiveDataFilter()
    if not root.handlers:
        handler = logging.StreamHandler()
        root.addHandler(handler)
    for handler in root.handlers:
        handler.setFormatter(formatter)
        if not any(isinstance(f, SensitiveDataFilter) for f in handler.filters):
            handler.addFilter(redact_filter)
