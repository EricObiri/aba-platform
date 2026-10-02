from datetime import datetime, timedelta
from types import SimpleNamespace

from app.services import codes
from app.services.booking_rules import ACCRA, BookingRules, cancellation_is_free, check_companions, check_pickup_time
from app.services.fares import TripEstimate, calculate_fare
from app.services.settings import DEFAULTS

RULES = BookingRules.from_settings(DEFAULTS)
NOW = datetime(2026, 10, 5, 10, 0, tzinfo=ACCRA)  # a Monday, 10:00 in Accra


def test_next_day_morning_is_allowed():
    assert check_pickup_time(NOW + timedelta(days=1), NOW, RULES) == []


def test_same_day_needs_four_hours():
    assert check_pickup_time(NOW + timedelta(hours=3, minutes=59), NOW, RULES)
    assert check_pickup_time(NOW + timedelta(hours=4), NOW, RULES) == []


def test_single_rides_limited_to_seven_days_recurring_to_fourteen():
    eight_days = NOW + timedelta(days=8)
    assert check_pickup_time(eight_days, NOW, RULES)
    assert check_pickup_time(eight_days, NOW, RULES, recurring=True) == []
    assert check_pickup_time(NOW + timedelta(days=15), NOW, RULES, recurring=True)


def test_operating_hours_nine_to_eleven():
    assert check_pickup_time(datetime(2026, 10, 6, 8, 59, tzinfo=ACCRA), NOW, RULES)
    assert check_pickup_time(datetime(2026, 10, 6, 9, 0, tzinfo=ACCRA), NOW, RULES) == []
    assert check_pickup_time(datetime(2026, 10, 6, 23, 0, tzinfo=ACCRA), NOW, RULES) == []
    assert check_pickup_time(datetime(2026, 10, 6, 23, 1, tzinfo=ACCRA), NOW, RULES)


def test_one_companion_only():
    assert check_companions(1, RULES) == []
    assert check_companions(2, RULES)


def test_free_cancellation_boundary():
    pickup = NOW + timedelta(hours=4)
    assert cancellation_is_free(pickup, NOW, 4)
    assert not cancellation_is_free(pickup, NOW + timedelta(minutes=1), 4)


def test_fare_adds_parts_and_surcharges():
    card = SimpleNamespace(base_fare=2500, per_km=450, per_minute=60, minimum_fare=5000,
                           surcharges={"wheelchair": 4000})
    fare = calculate_fare(card, TripEstimate(10, 25, "estimate"), ["wheelchair", "walker"])
    assert fare.total == 2500 + 4500 + 1500 + 4000
    assert fare.breakdown["surcharges"] == {"wheelchair": 4000}


def test_minimum_fare_applies_to_short_trips():
    card = SimpleNamespace(base_fare=2500, per_km=450, per_minute=60, minimum_fare=5000, surcharges={})
    fare = calculate_fare(card, TripEstimate(1, 3, "estimate"), [])
    assert fare.total == 5000 and fare.breakdown["minimum_applied"]


def test_codes_are_six_digits_and_only_match_their_ride():
    code = codes.new_code()
    assert len(code) == 6 and code.isdigit()
    h = codes.hash_code(code, "ride-a", "pepper")
    assert codes.code_matches(code, "ride-a", "pepper", h)
    assert not codes.code_matches(code, "ride-b", "pepper", h)
    assert not codes.code_matches("12345", "ride-a", "pepper", h)
