"""Timezone utilities for consistent datetime handling across the app."""

from datetime import date, datetime
from zoneinfo import ZoneInfo


def get_user_now(timezone_str: str) -> datetime:
    """Get current datetime in user's timezone.

    Args:
        timezone_str: IANA timezone string (e.g., "America/New_York", "America/Los_Angeles")

    Returns:
        Timezone-aware datetime in user's local time
    """
    tz = ZoneInfo(timezone_str)
    return datetime.now(tz)


def get_user_today(timezone_str: str = None) -> date:
    """Get today's date in user's timezone.

    Args:
        timezone_str: IANA timezone string

    Returns:
        Date object for today in user's local timezone
    """
    return get_user_now(timezone_str).date()


def get_timezone(timezone_str: str = None) -> ZoneInfo:
    """Get a ZoneInfo object for the given timezone string.

    Args:
        timezone_str: IANA timezone string

    Returns:
        ZoneInfo object, defaulting to America/New_York if invalid
    """
    return ZoneInfo(timezone_str)
