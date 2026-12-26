"""Standardized FastAPI exception handlers and API error schemas."""
from __future__ import annotations

import logging
from typing import Any, List, Optional
import uuid

from fastapi import Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger("logiflows.access")


class ErrorResponse(BaseModel):
    """Consistent HTTP error response shape shared across all LogiFlows endpoints."""

    detail: Any
    error_code: str
    request_id: str
    errors: Optional[List[Any]] = None


def _request_id(request: Request) -> str:
    return getattr(request.state, "request_id", None) or uuid.uuid4().hex[:16]


def _security_headers(request_id: str) -> dict[str, str]:
    return {
        "X-Request-Id": request_id,
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
    }


async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    """Return HTTP errors in unified envelope while preserving top-level `detail`."""
    rid = _request_id(request)
    headers = {**_security_headers(rid), **(exc.headers or {})}
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "detail": exc.detail,
            "error_code": f"HTTP_{exc.status_code}",
            "request_id": rid,
        },
        headers=headers,
    )


async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    """Return Pydantic request validation errors consistently alongside standard `detail`."""
    rid = _request_id(request)
    errors = jsonable_encoder(exc.errors())
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        content={
            "detail": errors,
            "error_code": "VALIDATION_ERROR",
            "request_id": rid,
            "errors": errors,
        },
        headers=_security_headers(rid),
    )


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Fail safely without exposing tracebacks, SQL errors, or secrets."""
    rid = _request_id(request)
    logger.exception("Unhandled application exception [%s]: %s", rid, type(exc).__name__)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "detail": "An internal server error occurred. Please retry or contact support.",
            "error_code": "INTERNAL_SERVER_ERROR",
            "request_id": rid,
        },
        headers=_security_headers(rid),
    )
