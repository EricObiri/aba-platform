"""Operating rules with defaults. Admins override any key through the settings table."""
from typing import Any

from sqlalchemy.orm import Session

from ..models import Setting

DEFAULTS: dict[str, Any] = {
    # Pickup must be at least this many hours away (same-day bookings allowed past it).
    "min_lead_hours": 4,
    # Furthest ahead a single ride, or a recurring series, can be booked.
    "max_days_ahead": 7,
    "max_days_ahead_recurring": 14,
    # Local operating hours for pickups, "HH:MM" in Africa/Accra.
    "operating_start": "09:00",
    "operating_end": "23:00",
    "max_companions": 1,
    # Cancelling at least this many hours before pickup is free; later is billed in full.
    "free_cancel_hours": 4,
    # Staff are alerted when a confirmed ride is still unclaimed this many hours before pickup...
    "unclaimed_alert_hours": 24,
    # ...or, for rides confirmed inside that window, this many minutes after confirmation.
    "unclaimed_short_notice_minutes": 30,
    # A driver finishing a ride may claim a same-day ride once drop-off is this close.
    "busy_driver_claim_minutes": 15,
    "pickup_code_max_attempts": 5,
    # Distance estimate used when no Google key is configured.
    "road_factor": 1.35,
    # DEMO ONLY (staging): rider-app "Now" rides skip the lead-time and hours rules, and every rider-app
    # request is confirmed and given to the nearest suitable on-shift driver at once. Leave off in production.
    "demo_auto_dispatch": False,
    "avg_speed_kmh": 24,
}


def get_setting(db: Session, key: str) -> Any:
    row = db.get(Setting, key)
    return row.value if row is not None else DEFAULTS[key]


def all_settings(db: Session) -> dict[str, Any]:
    out = dict(DEFAULTS)
    for row in db.query(Setting).all():
        out[row.key] = row.value
    return out


def set_setting(db: Session, key: str, value: Any) -> None:
    if key not in DEFAULTS:
        raise KeyError(key)
    row = db.get(Setting, key)
    if row is None:
        db.add(Setting(key=key, value=value))
    else:
        row.value = value
