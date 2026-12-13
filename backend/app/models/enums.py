from enum import Enum


class UserRole(str, Enum):
    SUPER_ADMIN = "SUPER_ADMIN"
    ORG_ADMIN = "ORG_ADMIN"
    BRANCH_MANAGER = "BRANCH_MANAGER"
    DELIVERY_AGENT = "DELIVERY_AGENT"
    CUSTOMER = "CUSTOMER"


class OperatingStatus(str, Enum):
    ACTIVE = "ACTIVE"
    INACTIVE = "INACTIVE"
    UNDER_MAINTENANCE = "UNDER_MAINTENANCE"


class ServiceType(str, Enum):
    STANDARD = "STANDARD"
    EXPRESS = "EXPRESS"
    SAME_DAY = "SAME_DAY"
    OVERNIGHT = "OVERNIGHT"


class PaymentStatus(str, Enum):
    PENDING = "PENDING"
    PAID = "PAID"
    FAILED = "FAILED"
    REFUNDED = "REFUNDED"
    CANCELLED = "CANCELLED"


class ParcelStatus(str, Enum):
    BOOKED = "BOOKED"
    PICKUP_SCHEDULED = "PICKUP_SCHEDULED"
    PICKUP_FAILED = "PICKUP_FAILED"
    PICKED_UP = "PICKED_UP"
    AT_ORIGIN_BRANCH = "AT_ORIGIN_BRANCH"
    SORTED = "SORTED"
    AT_ORIGIN_HUB = "AT_ORIGIN_HUB"
    IN_TRANSIT = "IN_TRANSIT"
    AT_DESTINATION_HUB = "AT_DESTINATION_HUB"
    AT_DESTINATION_BRANCH = "AT_DESTINATION_BRANCH"
    OUT_FOR_DELIVERY = "OUT_FOR_DELIVERY"
    DELIVERED = "DELIVERED"
    DELIVERY_FAILED = "DELIVERY_FAILED"
    RETURN_TO_ORIGIN = "RETURN_TO_ORIGIN"
    RETURN_IN_TRANSIT = "RETURN_IN_TRANSIT"
    RETURNED_TO_SENDER = "RETURNED_TO_SENDER"
    CANCELLED = "CANCELLED"
    ON_HOLD = "ON_HOLD"


class VehicleType(str, Enum):
    BIKE = "BIKE"
    MOTORCYCLE = "MOTORCYCLE"
    SCOOTER = "SCOOTER"
    THREE_WHEELER = "THREE_WHEELER"
    VAN = "VAN"
    LIGHT_COMMERCIAL = "LIGHT_COMMERCIAL"
    MINI_TRUCK = "MINI_TRUCK"
    MEDIUM_TRUCK = "MEDIUM_TRUCK"
    TRUCK = "TRUCK"
    HEAVY_TRUCK = "HEAVY_TRUCK"
    CONTAINER_TRUCK = "CONTAINER_TRUCK"


class VehicleStatus(str, Enum):
    AVAILABLE = "AVAILABLE"
    ASSIGNED = "ASSIGNED"
    IN_TRANSIT = "IN_TRANSIT"
    MAINTENANCE = "MAINTENANCE"
    RETIRED = "RETIRED"


class AssignmentType(str, Enum):
    PICKUP = "PICKUP"
    TRANSFER = "TRANSFER"
    LAST_MILE = "LAST_MILE"


class AssignmentStatus(str, Enum):
    ASSIGNED = "ASSIGNED"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"
    FAILED = "FAILED"


class ScanType(str, Enum):
    PICKUP_VERIFICATION = "PICKUP_VERIFICATION"
    ORIGIN_INWARD = "ORIGIN_INWARD"
    SORTING = "SORTING"
    ORIGIN_HUB_INWARD = "ORIGIN_HUB_INWARD"
    HUB_OUTWARD = "HUB_OUTWARD"
    DEST_HUB_INWARD = "DEST_HUB_INWARD"
    BRANCH_OUTWARD = "BRANCH_OUTWARD"
    DEST_INWARD = "DEST_INWARD"
    OUT_FOR_DELIVERY = "OUT_FOR_DELIVERY"
    DELIVERY_CONFIRMATION = "DELIVERY_CONFIRMATION"
    RETURN_SCAN = "RETURN_SCAN"


class ManifestStatus(str, Enum):
    DRAFT = "DRAFT"
    SEALED = "SEALED"
    IN_TRANSIT = "IN_TRANSIT"
    ARRIVED = "ARRIVED"
    RECONCILED = "RECONCILED"
    CANCELLED = "CANCELLED"


class BagStatus(str, Enum):
    OPEN = "OPEN"
    SEALED = "SEALED"
    IN_TRANSIT = "IN_TRANSIT"
    RECEIVED = "RECEIVED"
    OPENED_AT_DEST = "OPENED_AT_DEST"


class ManifestItemStatus(str, Enum):
    EXPECTED = "EXPECTED"
    RECEIVED = "RECEIVED"
    MISSING = "MISSING"
    DAMAGED = "DAMAGED"


class DiscrepancyType(str, Enum):
    MISSING = "MISSING"
    DAMAGED = "DAMAGED"
    EXCESS = "EXCESS"
    SEAL_BROKEN = "SEAL_BROKEN"


class DiscrepancySeverity(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class DiscrepancyStatus(str, Enum):
    OPEN = "OPEN"
    INVESTIGATING = "INVESTIGATING"
    RESOLVED = "RESOLVED"


class RouteStatus(str, Enum):
    DRAFT = "DRAFT"
    PLANNED = "PLANNED"
    DISPATCHED = "DISPATCHED"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"


class RouteStopType(str, Enum):
    PICKUP = "PICKUP"
    DELIVERY = "DELIVERY"


class RouteStopStatus(str, Enum):
    PENDING = "PENDING"
    EN_ROUTE = "EN_ROUTE"
    ARRIVED = "ARRIVED"
    COMPLETED = "COMPLETED"
    SKIPPED = "SKIPPED"
    FAILED = "FAILED"


class RouteObjective(str, Enum):
    FASTEST = "FASTEST"
    SHORTEST = "SHORTEST"
    SHORTEST_DISTANCE = "SHORTEST_DISTANCE"
    BALANCED = "BALANCED"
    PRIORITY_FIRST = "PRIORITY_FIRST"
    MANUAL = "MANUAL"


class CoordinateSource(str, Enum):
    """Auditable provenance source of geographic latitude and longitude coordinates."""

    VERIFIED_GPS = "VERIFIED_GPS"
    VERIFIED_GEOCODING = "VERIFIED_GEOCODING"
    MANUAL = "MANUAL"
    BRANCH_VICINITY_ESTIMATE = "BRANCH_VICINITY_ESTIMATE"


class CoordinateVerificationStatus(str, Enum):
    """Quality and verification state of geographic coordinates."""

    VERIFIED = "VERIFIED"
    UNVERIFIED = "UNVERIFIED"
    FAILED = "FAILED"


class StopPriority(str, Enum):
    """Priority classifications for route stops with optimization weights."""

    NORMAL = "NORMAL"
    HIGH = "HIGH"
    VIP = "VIP"
    FRAGILE = "FRAGILE"


class RouteAlertType(str, Enum):
    """System and telemetry alert events on active routes."""

    LATE = "LATE"
    OFF_ROUTE = "OFF_ROUTE"
    STALE_GPS = "STALE_GPS"
    FAILED_DELIVERY = "FAILED_DELIVERY"


class AlertSeverity(str, Enum):
    INFO = "INFO"
    WARNING = "WARNING"
    CRITICAL = "CRITICAL"


class NotificationChannel(str, Enum):
    SMS = "SMS"
    WHATSAPP = "WHATSAPP"
    EMAIL = "EMAIL"
    IN_APP = "IN_APP"
    WEB_PUSH = "WEB_PUSH"
    N8N_WEBHOOK = "N8N_WEBHOOK"


class NotificationStatus(str, Enum):
    PENDING = "PENDING"
    QUEUED = "QUEUED"
    PROCESSING = "PROCESSING"
    SENT = "SENT"
    DELIVERED = "DELIVERED"
    FAILED = "FAILED"
    RETRY_SCHEDULED = "RETRY_SCHEDULED"
    DEAD_LETTERED = "DEAD_LETTERED"
    CANCELLED = "CANCELLED"


class NotificationProvider(str, Enum):
    CONSOLE = "CONSOLE"
    SMTP = "SMTP"
    MSG91 = "MSG91"
    GUPSHUP = "GUPSHUP"
    TWILIO = "TWILIO"
    WEB_PUSH = "WEB_PUSH"
    FCM = "FCM"
    N8N = "N8N"
    MOCK = "MOCK"




