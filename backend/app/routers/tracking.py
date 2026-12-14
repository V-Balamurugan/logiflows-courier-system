import asyncio
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, Header, Request, HTTPException, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.database.session import SessionLocal, get_db
from app.schemas.tracking import (
    PublicTrackingResponse,
    TrackingUpdateRequest,
    TrackingHistoryResponse,
    AuthenticatedTrackingDetailResponse
)
from app.models.user import User
from app.models.parcel import Parcel
from app.services.tracking_service import TrackingService
from app.services.broadcaster import format_sse_frame, milestone_broadcaster, replay_outbox_events_since
from app.dependencies.auth_deps import require_staff, get_current_user

router = APIRouter(prefix="/tracking", tags=["Tracking"])


@router.get("/public/{tracking_number}", response_model=PublicTrackingResponse)
def get_public_tracking(
    tracking_number: str,
    db: Session = Depends(get_db)
):
    """Public tracking endpoint for guests and customers without exposing sensitive customer info."""
    return TrackingService.get_public_tracking(db, tracking_number)


@router.get("/live/{tracking_number}")
async def stream_live_milestones(
    tracking_number: str,
    request: Request,
    last_event_id: str | None = Header(None, alias="Last-Event-ID"),
    db: Session = Depends(get_db),
):
    """
    Sanitized cross-instance Server-Sent Events (SSE) endpoint for real-time shipment updates.
    Closes DB session immediately after initial lookup and replays missed events via Last-Event-ID.
    """
    clean_tn = tracking_number.strip().upper()
    try:
        parcel = db.query(Parcel).filter(Parcel.tracking_number == clean_tn).first()
        if not parcel:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shipment tracking number not found")
        tn_exact = parcel.tracking_number
        deliv_status = parcel.delivery_status.value
        curr_loc = parcel.current_location
        replay = replay_outbox_events_since(last_event_id, tracking_number=clean_tn, db=db, limit=50)
    finally:
        db.close()

    queue = milestone_broadcaster.subscribe(clean_tn)

    async def event_generator():
        seen_ids: set[str] = set()
        initial_data = {
            "type": "INITIAL_STATE",
            "tracking_number": tn_exact,
            "status": deliv_status,
            "current_location": curr_loc,
            "resync_required": replay["resync_required"],
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        yield format_sse_frame(initial_data)
        for evt in replay["events"]:
            eid = str(evt.get("event_id") or "")
            if eid:
                seen_ids.add(eid)
            yield format_sse_frame(evt)

        try:
            while True:
                if await request.is_disconnected():
                    break
                try:
                    event_data = await asyncio.wait_for(queue.get(), timeout=15.0)
                    eid = str(event_data.get("event_id") or "")
                    if eid and eid in seen_ids:
                        continue
                    if eid:
                        if len(seen_ids) > 500:
                            seen_ids.clear()
                        seen_ids.add(eid)
                    yield format_sse_frame(event_data)
                except asyncio.TimeoutError:
                    yield ": keep-alive\n\n"
        finally:
            milestone_broadcaster.unsubscribe(clean_tn, queue)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/{tracking_number}", response_model=AuthenticatedTrackingDetailResponse)
def get_authenticated_tracking(
    tracking_number: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Authenticated endpoint returning detailed tracking and metadata with tenant/owner authorization."""
    return TrackingService.get_authenticated_tracking(db, current_user, tracking_number)


@router.post("/{tracking_number}/update", response_model=TrackingHistoryResponse)
def manual_tracking_update(
    tracking_number: str,
    req: TrackingUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff)
):
    """Staff manual update for parcel tracking milestone and physical location."""
    return TrackingService.add_tracking_event(db, current_user, tracking_number, req)
