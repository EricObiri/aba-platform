"""Checks a requested pickup against Aba's booking rules. Pure functions, easy to test."""
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

ACCRA = ZoneInfo("Africa/Accra")


@dataclass
class BookingRules:
    min_lead_hours: float
    max_days_ahead: int
    max_days_ahead_recurring: int
    operating_start: str
    operating_end: str
    max_companions: int

    @classmethod
    def from_settings(cls, s: dict) -> "BookingRules":
        return cls(
            min_lead_hours=s["min_lead_hours"],
            max_days_ahead=s["max_days_ahead"],
            max_days_ahead_recurring=s["max_days_ahead_recurring"],
            operating_start=s["operating_start"],
            operating_end=s["operating_end"],
            max_companions=s["max_companions"],
        )


def _hhmm(s: str) -> time:
    h, m = s.split(":")
    return time(int(h), int(m))


def check_pickup_time(
    pickup_at: datetime, now: datetime, rules: BookingRules, *, recurring: bool = False
) -> list[str]:
    """Return a list of plain-language problems; empty means the time is allowed."""
    problems: list[str] = []
    if pickup_at.tzinfo is None:
        raise ValueError("pickup_at must be timezone-aware")
    lead = pickup_at - now
    if lead < timedelta(hours=rules.min_lead_hours):
        problems.append(f"Pickup must be at least {rules.min_lead_hours:g} hours from now.")
    max_days = rules.max_days_ahead_recurring if recurring else rules.max_days_ahead
    if lead > timedelta(days=max_days):
        problems.append(f"Pickup can be at most {max_days} days ahead.")
    local = pickup_at.astimezone(ACCRA).time()
    start, end = _hhmm(rules.operating_start), _hhmm(rules.operating_end)
    if not (start <= local <= end):
        problems.append(f"Pickup must be between {rules.operating_start} and {rules.operating_end}.")
    return problems


def check_companions(count: int, rules: BookingRules) -> list[str]:
    if count > rules.max_companions:
        return [f"At most {rules.max_companions} companion can ride along."]
    return []


def cancellation_is_free(pickup_at: datetime, now: datetime, free_cancel_hours: float) -> bool:
    return pickup_at - now >= timedelta(hours=free_cancel_hours)
