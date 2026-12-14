"""API key management and outbound webhook configuration endpoints."""
from datetime import datetime, timezone
import hashlib
import hmac
import secrets
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.dependencies.auth_deps import require_org_admin, require_staff
from app.models.enums import UserRole
from app.models.user import User
from app.models.webhook import ApiKey, WebhookEndpoint, WebhookDelivery

router = APIRouter(tags=["Developer APIs & Webhooks"])


class ApiKeyCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=100)
    expires_in_days: Optional[int] = Field(None, ge=1, le=365)


class ApiKeyCreateResponse(BaseModel):
    id: int
    name: str
    key_prefix: str
    api_key: str
    created_at: datetime


class ApiKeyItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    key_prefix: str
    is_active: bool
    last_used_at: Optional[datetime] = None
    created_at: datetime


class WebhookEndpointCreateRequest(BaseModel):
    url: str = Field(..., min_length=10, max_length=500)
    event_types: List[str] = Field(..., min_length=1)
    secret: Optional[str] = Field(None, min_length=16, max_length=128)


class WebhookEndpointResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    url: str
    event_types: str
    is_active: bool
    created_at: datetime


@router.post("/api-keys", response_model=ApiKeyCreateResponse, status_code=status.HTTP_201_CREATED)
def create_api_key(
    req: ApiKeyCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_org_admin),
):
    """Generate a high-security API key for programmatic B2B integration."""
    raw_key = f"lf_{secrets.token_urlsafe(32)}"
    key_prefix = raw_key[:10]
    hashed = hashlib.sha256(raw_key.encode("utf-8")).hexdigest()

    key_record = ApiKey(
        organization_id=current_user.organization_id or 1,
        key_prefix=key_prefix,
        hashed_key=hashed,
        name=req.name.strip(),
        is_active=True,
    )
    db.add(key_record)
    db.commit()
    db.refresh(key_record)

    return ApiKeyCreateResponse(
        id=key_record.id,
        name=key_record.name,
        key_prefix=key_record.key_prefix,
        api_key=raw_key,
        created_at=key_record.created_at,
    )


@router.get("/api-keys", response_model=List[ApiKeyItemResponse])
def list_api_keys(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_org_admin),
):
    """List all registered API keys for organization."""
    return (
        db.query(ApiKey)
        .filter(ApiKey.organization_id == current_user.organization_id, ApiKey.is_active == True)
        .order_by(ApiKey.created_at.desc())
        .all()
    )


@router.delete("/api-keys/{key_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_api_key(
    key_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_org_admin),
):
    """Revoke an active API key."""
    key = db.query(ApiKey).filter(ApiKey.id == key_id, ApiKey.organization_id == current_user.organization_id).first()
    if not key:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="API key not found")
    key.is_active = False
    db.commit()


@router.post("/webhooks", response_model=WebhookEndpointResponse, status_code=status.HTTP_201_CREATED)
def create_webhook_endpoint(
    req: WebhookEndpointCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_org_admin),
):
    """Register an outbound webhook listener endpoint for real-time delivery lifecycle events."""
    secret = req.secret or secrets.token_hex(24)
    endpoint = WebhookEndpoint(
        organization_id=current_user.organization_id or 1,
        url=req.url.strip(),
        secret=secret,
        event_types=",".join(req.event_types),
        is_active=True,
    )
    db.add(endpoint)
    db.commit()
    db.refresh(endpoint)
    return WebhookEndpointResponse.model_validate(endpoint)


@router.get("/webhooks", response_model=List[WebhookEndpointResponse])
def list_webhooks(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_org_admin),
):
    """List registered webhooks for tenant."""
    return (
        db.query(WebhookEndpoint)
        .filter(WebhookEndpoint.organization_id == current_user.organization_id, WebhookEndpoint.is_active == True)
        .order_by(WebhookEndpoint.created_at.desc())
        .all()
    )


@router.delete("/webhooks/{webhook_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_webhook(
    webhook_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_org_admin),
):
    """Delete a webhook endpoint."""
    ep = db.query(WebhookEndpoint).filter(WebhookEndpoint.id == webhook_id, WebhookEndpoint.organization_id == current_user.organization_id).first()
    if not ep:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Webhook endpoint not found")
    ep.is_active = False
    db.commit()
