"""Versioned English & Tamil notification templates with Asia/Kolkata customer timestamps and identifier preservation."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, Tuple
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.models.reliability import NotificationTemplate

IST_TZ = ZoneInfo("Asia/Kolkata")


def format_ist_timestamp(dt: datetime | str | None = None) -> str:
    """Format an authoritative UTC datetime as Asia/Kolkata (IST) for customer-facing notifications."""
    if dt is None:
        d = datetime.now(timezone.utc)
    elif isinstance(dt, str):
        try:
            d = datetime.fromisoformat(dt.replace("Z", "+00:00"))
        except Exception:
            return dt
    else:
        d = dt
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(IST_TZ).strftime("%d %b %Y, %I:%M %p IST")


BUILTIN_TEMPLATES: Dict[str, Dict[str, Tuple[str, str]]] = {
    "PARCEL_BOOKED": {
        "en": (
            "Booking Confirmed: {tracking_number}",
            "Your parcel #{tracking_number} from {sender_city} to {receiver_city} is booked ({eta_ist}).",
        ),
        "ta": (
            "முன்பதிவு உறுதி: {tracking_number}",
            "உங்கள் பார்சல் #{tracking_number} ({sender_city} -> {receiver_city}) பதிவு செய்யப்பட்டது ({eta_ist}).",
        ),
    },
    "ASSIGNMENT_CONFIRMED": {
        "en": (
            "Agent Assigned: {tracking_number}",
            "Pickup agent {agent_label} is assigned for parcel #{tracking_number}.",
        ),
        "ta": (
            "பிக்அப் முகவர் நியமனம்: {tracking_number}",
            "பார்சல் #{tracking_number}-க்கு முகவர் {agent_label} நியமிக்கப்பட்டுள்ளார்.",
        ),
    },
    "AGENT_APPROACHING": {
        "en": (
            "Agent Approaching: {tracking_number}",
            "Agent {agent_label} started pickup navigation for parcel #{tracking_number}.",
        ),
        "ta": (
            "முகவர் வருகிறார்: {tracking_number}",
            "பார்சல் #{tracking_number}-ஐ எடுக்க முகவர் {agent_label} புறப்பட்டுள்ளார்.",
        ),
    },
    "PARCEL_PICKED_UP": {
        "en": (
            "Parcel Picked Up: {tracking_number}",
            "Parcel #{tracking_number} was verified and picked up at {event_ist}.",
        ),
        "ta": (
            "பார்சல் எடுக்கப்பட்டது: {tracking_number}",
            "பார்சல் #{tracking_number} {event_ist} அன்று சரிபார்க்கப்பட்டு எடுக்கப்பட்டது.",
        ),
    },
    "ORIGIN_BRANCH_RECEIVED": {
        "en": (
            "Received at Origin Branch: {tracking_number}",
            "Parcel #{tracking_number} arrived at origin branch ({location}) at {event_ist}.",
        ),
        "ta": (
            "தொடக்கக் கிளையில் பெறப்பட்டது: {tracking_number}",
            "பார்சல் #{tracking_number} {event_ist} அன்று {location} கிளையை அடைந்தது.",
        ),
    },
    "LINEHAUL_DEPARTED": {
        "en": (
            "Intercity Transit Started: {tracking_number}",
            "Parcel #{tracking_number} departed towards {receiver_city} ({location}) at {event_ist}.",
        ),
        "ta": (
            "நகரங்களுக்கு இடையிலான பயணம்: {tracking_number}",
            "பார்சல் #{tracking_number} {receiver_city} நோக்கி {event_ist} அன்று புறப்பட்டது.",
        ),
    },
    "DESTINATION_BRANCH_RECEIVED": {
        "en": (
            "Arrived at Destination Hub: {tracking_number}",
            "Parcel #{tracking_number} received at destination branch ({location}) at {event_ist}.",
        ),
        "ta": (
            "சேரும் கிளையில் பெறப்பட்டது: {tracking_number}",
            "பார்சல் #{tracking_number} {event_ist} அன்று {location} கிளையில் பெறப்பட்டது.",
        ),
    },
    "OUT_FOR_DELIVERY": {
        "en": (
            "Out for Delivery: {tracking_number}",
            "Parcel #{tracking_number} is out for delivery with {agent_label}. ETA window: {eta_ist}.",
        ),
        "ta": (
            "டெலிவரிக்குப் புறப்பட்டது: {tracking_number}",
            "பார்சல் #{tracking_number} முகவர் {agent_label} மூலம் டெலிவரிக்கு வருகிறது. எதிர்பார்க்கப்படும் நேரம்: {eta_ist}.",
        ),
    },
    "PARCEL_DELIVERED": {
        "en": (
            "Delivered: {tracking_number}",
            "Parcel #{tracking_number} was delivered safely at {event_ist}. Proof of delivery recorded.",
        ),
        "ta": (
            "டெலிவரி செய்யப்பட்டது: {tracking_number}",
            "பார்சல் #{tracking_number} {event_ist} அன்று பாதுகாப்பாக டெலிவரி செய்யப்பட்டது.",
        ),
    },
    "ETA_UPDATED": {
        "en": (
            "Updated ETA: {tracking_number}",
            "Estimated delivery window for parcel #{tracking_number} updated to {eta_ist}.",
        ),
        "ta": (
            "புதிய டெலிவரி நேரம்: {tracking_number}",
            "பார்சல் #{tracking_number} எதிர்பார்க்கப்படும் டெலிவரி நேரம்: {eta_ist}.",
        ),
    },
    "DELAY_RISK_DETECTED": {
        "en": (
            "Delay Risk Alert: {tracking_number}",
            "Shipment #{tracking_number} flagged with {risk_level} delay risk near {location}.",
        ),
        "ta": (
            "தாமத எச்சரிக்கை: {tracking_number}",
            "பார்சல் #{tracking_number} ({location}) பகுதி தாமத அபாயம்: {risk_level}.",
        ),
    },
    "DELIVERY_FAILED": {
        "en": (
            "Delivery Attempt Failed: {tracking_number}",
            "Delivery exception for parcel #{tracking_number} at {event_ist}: {reason}.",
        ),
        "ta": (
            "டெலிவரி முயற்சி தோல்வி: {tracking_number}",
            "பார்சல் #{tracking_number} ({event_ist}) டெலிவரி நடைபெறவில்லை: {reason}.",
        ),
    },
    "DISPATCH_OFFER_CREATED": {
        "en": (
            "New Assignment Offer: {tracking_number}",
            "Parcel #{tracking_number} pickup offer ready near {sender_city}. Please respond within timeout.",
        ),
        "ta": (
            "புதிய பிக்அப் வாய்ப்பு: {tracking_number}",
            "{sender_city} பகுதியில் பார்சல் #{tracking_number} எடுக்க புதிய வாய்ப்பு உள்ளது. விரைவில் பதிலளிக்கவும்.",
        ),
    },
    "DISPATCH_ESCALATED": {
        "en": (
            "15-Min Dispatch Escalation: {tracking_number}",
            "Parcel #{tracking_number} exceeded 900s auto-dispatch deadline. Pickup coordination is in progress.",
        ),
        "ta": (
            "15 நிமிட மேலாண்மை எச்சரிக்கை: {tracking_number}",
            "பார்சல் #{tracking_number} தானியங்கி ஒதுக்கீட்டு நேரம் முடிந்தது. கையேடு ஒதுக்கீடு நடைபெறுகிறது.",
        ),
    },
    "PENDING_BOOKING_REVIEW": {
        "en": (
            "Booking Review Needed: {tracking_number}",
            "Parcel #{tracking_number} awaits branch review & dispatch assignment.",
        ),
        "ta": (
            "முன்பதிவு சரிபார்ப்பு தேவை: {tracking_number}",
            "பார்சல் #{tracking_number} கிளை மேலாளர் ஒப்புதலுக்காகக் காத்திருக்கிறது.",
        ),
    },
    "OPERATIONAL_EXCEPTION": {
        "en": (
            "Operational Exception: {tracking_number}",
            "Exception {exception_type} raised on shipment #{tracking_number}: {reason}.",
        ),
        "ta": (
            "செயல்பாட்டு சிக்கல்: {tracking_number}",
            "பார்சல் #{tracking_number}-ல் {exception_type} சிக்கல்: {reason}.",
        ),
    },
}


class SafeDict(dict):
    def __missing__(self, key: str) -> str:
        return "-"


def ensure_default_templates(db: Session) -> int:
    """Idempotently seed versioned EN/TA templates in DB."""
    existing = {
        (t.template_code, t.language)
        for t in db.query(NotificationTemplate.template_code, NotificationTemplate.language).all()
    }
    created = 0
    for code, langs in BUILTIN_TEMPLATES.items():
        for lang, (title_tpl, body_tpl) in langs.items():
            if (code, lang) not in existing:
                db.add(
                    NotificationTemplate(
                        template_code=code,
                        language=lang,
                        version=1,
                        channel="IN_APP",
                        title_template=title_tpl,
                        body_template=body_tpl,
                        is_active=True,
                    )
                )
                created += 1
    if created:
        db.commit()
    return created


def render_notification_template(
    db: Optional[Session],
    template_code: str,
    language: str,
    params: Dict[str, Any],
) -> Tuple[str, str, int]:
    """Render EN or TA notification title & body preserving tracking codes, employee IDs & plates."""
    lang = "ta" if str(language or "en").strip().lower().startswith("ta") else "en"
    safe_params = SafeDict(
        {
            "tracking_number": params.get("tracking_number", "-"),
            "sender_city": params.get("sender_city", "-"),
            "receiver_city": params.get("receiver_city", "-"),
            "location": params.get("location", "-"),
            "agent_label": params.get("agent_label", params.get("employee_code", "Agent")),
            "vehicle_number": params.get("vehicle_number", "-"),
            "risk_level": params.get("risk_level", "HIGH"),
            "reason": params.get("reason", params.get("remarks", "Operational update")),
            "exception_type": params.get("exception_type", "ALERT"),
            "eta_ist": format_ist_timestamp(params.get("eta_at")) if params.get("eta_at") else "Pending confirmation",
            "event_ist": format_ist_timestamp(params.get("event_at")),
        }
    )

    if db is not None:
        tpl_row = (
            db.query(NotificationTemplate)
            .filter(
                NotificationTemplate.template_code == template_code,
                NotificationTemplate.language == lang,
                NotificationTemplate.is_active == True,  # noqa: E712
            )
            .order_by(NotificationTemplate.version.desc())
            .first()
        )
        if tpl_row:
            return (
                tpl_row.title_template.format_map(safe_params),
                tpl_row.body_template.format_map(safe_params),
                int(tpl_row.version or 1),
            )

    code_map = BUILTIN_TEMPLATES.get(template_code) or BUILTIN_TEMPLATES["PENDING_BOOKING_REVIEW"]
    title_tpl, body_tpl = code_map.get(lang) or code_map["en"]
    return title_tpl.format_map(safe_params), body_tpl.format_map(safe_params), 1
