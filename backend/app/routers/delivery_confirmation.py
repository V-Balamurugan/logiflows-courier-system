"""Receiver-side Delivery Confirmation Portal & OTP Verification API endpoints."""
from typing import Any, Dict, Optional
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.dependencies.auth_deps import get_current_user, require_staff
from app.models.lifecycle import DeliveryConfirmationSession
from app.models.user import User
from app.services.delivery_confirmation_service import DeliveryConfirmationService

router = APIRouter(tags=["Delivery Confirmation"])


class ReceiverConfirmSubmitRequest(BaseModel):
    otp_code: str = Field(..., min_length=6, max_length=6)
    recipient_name: str = Field(..., min_length=2, max_length=255)
    signature_data: str = Field(..., min_length=12)
    photo_url: Optional[str] = None
    notes: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None


@router.post("/pickups/parcels/{tracking_number}/initiate-delivery-confirmation", response_model=Dict[str, Any])
def initiate_delivery_confirmation(
    tracking_number: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Delivery agent initiates receiver QR confirmation link and dispatches 6-digit OTP to receiver."""
    return DeliveryConfirmationService.initiate_confirmation_session(db, current_user, tracking_number)


@router.get("/confirm-delivery/{session_token}", response_model=Dict[str, Any])
def get_receiver_confirmation_session(
    session_token: str,
    db: Session = Depends(get_db),
):
    """Public receiver endpoint fetching sanitized parcel summary for QR delivery confirmation."""
    return DeliveryConfirmationService.get_public_session_summary(db, session_token)


@router.post("/confirm-delivery/{session_token}/resend-otp", response_model=Dict[str, Any])
def resend_receiver_otp(
    session_token: str,
    db: Session = Depends(get_db),
):
    """Resend fresh 6-digit OTP to verified receiver contact enforcing cooldown."""
    return DeliveryConfirmationService.resend_otp(db, session_token)


@router.post("/confirm-delivery/{session_token}/verify-and-complete", response_model=Dict[str, Any])
def verify_and_complete_delivery_public(
    session_token: str,
    payload: ReceiverConfirmSubmitRequest,
    idempotency_key_header: Optional[str] = Header(None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
):
    """Receiver submits 6-digit OTP and digital signature to atomically finalize delivery (idempotency-protected)."""
    from app.services.idempotency_service import IdempotencyService

    req_dump = {"session_token": session_token, **payload.model_dump(mode="json")}
    if idempotency_key_header:
        cached = IdempotencyService.check_existing(
            db,
            actor_user_id=None,
            scope=f"POST:/confirm-delivery/{session_token}",
            idempotency_key=idempotency_key_header,
            payload=req_dump,
        )
        if cached is not None:
            return cached
    session = (
        db.query(DeliveryConfirmationSession)
        .filter(DeliveryConfirmationSession.session_token == session_token)
        .first()
    )
    if not session:
        raise HTTPException(status_code=404, detail="Confirmation session not found")
    res = DeliveryConfirmationService.verify_and_complete_delivery(
        db,
        session=session,
        otp_code=payload.otp_code,
        recipient_name=payload.recipient_name,
        signature_data=payload.signature_data,
        photo_url=payload.photo_url,
        notes=payload.notes,
        latitude=payload.latitude,
        longitude=payload.longitude,
    )
    if idempotency_key_header:
        IdempotencyService.store_result(
            db,
            actor_user_id=None,
            scope=f"POST:/confirm-delivery/{session_token}",
            idempotency_key=idempotency_key_header,
            payload=req_dump,
            response_body=res,
            response_status=200,
        )
    return res


@router.post("/pickups/parcels/{tracking_number}/complete-delivery-with-otp", response_model=Dict[str, Any])
def complete_delivery_with_otp_staff(
    tracking_number: str,
    payload: ReceiverConfirmSubmitRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Agent-assisted receiver OTP + signature confirmation (agent enters OTP given by receiver)."""
    from app.models.parcel import Parcel

    parcel = db.query(Parcel).filter(Parcel.tracking_number == tracking_number).first()
    if not parcel:
        raise HTTPException(status_code=404, detail="Parcel not found")
    session = (
        db.query(DeliveryConfirmationSession)
        .filter(
            DeliveryConfirmationSession.parcel_id == parcel.id,
            DeliveryConfirmationSession.status.in_(["PENDING", "OTP_SENT", "VERIFIED"]),
        )
        .order_by(DeliveryConfirmationSession.id.desc())
        .first()
    )
    if not session:
        raise HTTPException(status_code=400, detail="No active delivery confirmation OTP session. Initiate confirmation first.")
    return DeliveryConfirmationService.verify_and_complete_delivery(
        db,
        session=session,
        otp_code=payload.otp_code,
        recipient_name=payload.recipient_name,
        signature_data=payload.signature_data,
        photo_url=payload.photo_url,
        notes=payload.notes,
        latitude=payload.latitude,
        longitude=payload.longitude,
        actor=current_user,
    )
