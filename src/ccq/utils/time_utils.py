"""Timestamp and timezone utilities."""

from __future__ import annotations

import time
from datetime import UTC, datetime


def now_ms() -> int:
    """Current UTC timestamp in milliseconds."""
    return int(time.time() * 1000)


def ms_to_datetime(ts_ms: int) -> datetime:
    """Convert millisecond timestamp to UTC datetime."""
    return datetime.fromtimestamp(ts_ms / 1000, tz=UTC)


def datetime_to_ms(dt: datetime) -> int:
    """Convert datetime to millisecond timestamp."""
    return int(dt.timestamp() * 1000)


def iso_to_ms(iso_str: str) -> int:
    """Convert ISO 8601 string to millisecond timestamp."""
    dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
    return datetime_to_ms(dt)


def ms_to_iso(ts_ms: int) -> str:
    """Convert millisecond timestamp to ISO 8601 string."""
    return ms_to_datetime(ts_ms).isoformat()


def date_str_to_ms(date_str: str) -> int:
    """Convert 'YYYY-MM-DD' to millisecond timestamp (start of day UTC)."""
    dt = datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=UTC)
    return datetime_to_ms(dt)
