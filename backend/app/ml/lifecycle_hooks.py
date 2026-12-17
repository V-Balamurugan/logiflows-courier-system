"""Non-blocking post-commit lifecycle hooks syncing ML predictions & outcomes with parcel state transitions."""
from __future__ import annotations

import logging
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.enums import ParcelStatus
from app.models.parcel import Parcel

logger = logging.getLogger(__name__)


def safe_handle_parcel_ml_event(
    db: Session,
    parcel: Parcel,
    *,
    trigger_event: str,
    force_recalculate: bool = False,
) -> None:
    """
    Safely refresh ML prediction or record final outcome after a committed shipment milestone.
    Never aborts core logistics operations if ML inference or telemetry fails.
    """
    if not settings.ML_ENABLED or not settings.INTELLIGENT_ETA_ENABLED or parcel is None:
        return
    try:
        from app.ml.inference import predict_for_parcel, record_actual_outcome_for_parcel

        if parcel.delivery_status == ParcelStatus.DELIVERED:
            record_actual_outcome_for_parcel(db, parcel)
        else:
            predict_for_parcel(
                db,
                parcel,
                trigger_event=trigger_event,
                force_recalculate=force_recalculate,
                persist=True,
                publish_events=True,
            )
    except Exception as exc:
        logger.debug("Non-blocking ML lifecycle hook skipped for %s (%s): %s", parcel.tracking_number, trigger_event, exc)
