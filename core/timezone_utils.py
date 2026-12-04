import datetime
from typing import Optional
from zoneinfo import ZoneInfo

IST_TZ = ZoneInfo("Asia/Kolkata")
UTC_TZ = datetime.timezone.utc


def ist_now() -> datetime.datetime:
    """Return current timezone-aware datetime in Indian Standard Time (Asia/Kolkata, UTC+05:30)."""
    return datetime.datetime.now(IST_TZ)


def ist_today() -> datetime.date:
    """Return today's date in Indian Standard Time (Asia/Kolkata, UTC+05:30)."""
    return ist_now().date()


def to_ist(dt_val: Optional[datetime.datetime]) -> Optional[datetime.datetime]:
    """Convert a naive UTC or aware datetime into Indian Standard Time (Asia/Kolkata)."""
    if dt_val is None:
        return None
    if dt_val.tzinfo is None:
        dt_val = dt_val.replace(tzinfo=UTC_TZ)
    return dt_val.astimezone(IST_TZ)


def format_ist(
    dt_val: Optional[datetime.datetime],
    fmt: str = "%Y-%m-%d %I:%M %p IST",
    default: str = "",
) -> str:
    """Format a datetime in IST with graceful None fallback."""
    converted = to_ist(dt_val)
    if converted is None:
        return default
    return converted.strftime(fmt)
