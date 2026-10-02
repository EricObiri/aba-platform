"""Fare calculation from a rate card, and trip distance/time estimates."""
import math
from dataclasses import dataclass

import httpx


@dataclass
class TripEstimate:
    distance_km: float
    duration_min: float
    source: str  # "google" | "estimate"


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def estimate_trip(
    lat1: float, lng1: float, lat2: float, lng2: float, *, road_factor: float, avg_speed_kmh: float,
    google_key: str = "",
) -> TripEstimate:
    if google_key:
        try:
            return _google_route(lat1, lng1, lat2, lng2, google_key)
        except Exception:  # fall back rather than block a booking on a maps outage
            pass
    km = haversine_km(lat1, lng1, lat2, lng2) * road_factor
    return TripEstimate(round(km, 2), round(km / avg_speed_kmh * 60, 1), "estimate")


def _google_route(lat1: float, lng1: float, lat2: float, lng2: float, key: str) -> TripEstimate:
    resp = httpx.post(
        "https://routes.googleapis.com/directions/v2:computeRoutes",
        headers={"X-Goog-Api-Key": key, "X-Goog-FieldMask": "routes.distanceMeters,routes.duration"},
        json={
            "origin": {"location": {"latLng": {"latitude": lat1, "longitude": lng1}}},
            "destination": {"location": {"latLng": {"latitude": lat2, "longitude": lng2}}},
            "travelMode": "DRIVE",
            "routingPreference": "TRAFFIC_AWARE",
        },
        timeout=8,
    )
    resp.raise_for_status()
    route = resp.json()["routes"][0]
    seconds = float(route["duration"].rstrip("s"))
    return TripEstimate(round(route["distanceMeters"] / 1000, 2), round(seconds / 60, 1), "google")


@dataclass
class Fare:
    total: int  # pesewas
    breakdown: dict


def calculate_fare(card, est: TripEstimate, options: list[str]) -> Fare:
    """card: anything with base_fare, per_km, per_minute, minimum_fare, surcharges (pesewas)."""
    distance = round(card.per_km * est.distance_km)
    time_part = round(card.per_minute * est.duration_min)
    surcharges = {code: int(card.surcharges.get(code, 0)) for code in options if card.surcharges.get(code)}
    subtotal = card.base_fare + distance + time_part + sum(surcharges.values())
    total = max(subtotal, card.minimum_fare)
    return Fare(
        total=total,
        breakdown={
            "base": card.base_fare,
            "distance": distance,
            "time": time_part,
            "surcharges": surcharges,
            "minimum_applied": total > subtotal,
            "distance_km": est.distance_km,
            "duration_min": est.duration_min,
        },
    )
