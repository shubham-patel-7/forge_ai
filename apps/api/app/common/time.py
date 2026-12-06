"""Time helpers. Daily logs are keyed by the user's local date, never the UTC date (rule 9)."""

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.errors import ApiError


def utcnow() -> datetime:
    return datetime.now(UTC)


def zone(name: str) -> ZoneInfo:
    """An IANA timezone, or a 422 that names the field."""
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        raise ApiError(
            422, "invalid_timezone", "Unknown timezone. Use an IANA name such as Asia/Kolkata."
        ) from None


def local_today(timezone: str) -> date:
    return datetime.now(zone(timezone)).date()
