"""Standardized data quality statuses and measurement envelope helpers."""
from datetime import datetime, timezone
from typing import Any, Literal

QualityStatus = Literal[
    "LIVE",
    "DELAYED",
    "HISTORICAL",
    "ESTIMATED",
    "UNAVAILABLE",
    "AUTH_REQUIRED",
]


def now_utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def measurement(
    value: Any,
    unit: str,
    source: str,
    quality_status: QualityStatus,
    geo_resolution: str = "point",
    observed_at: str | None = None,
    retrieved_at: str | None = None,
    note: str | None = None,
) -> dict:
    """Create a standardized traceable measurement object."""
    status: QualityStatus = "UNAVAILABLE" if value is None and quality_status != "AUTH_REQUIRED" else quality_status
    payload = {
        "value": value,
        "unit": unit,
        "source": source,
        "observed_at": observed_at,
        "retrieved_at": retrieved_at or now_utc_iso(),
        "geo_resolution": geo_resolution,
        "quality_status": status,
    }
    if note:
        payload["note"] = note
    return payload
