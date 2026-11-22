"""Demo auto-dispatch for rider-app requests.

With the `demo_auto_dispatch` setting on (staging only), a rider-app request is confirmed straight away and
given to the nearest suitable on-shift driver, so a walkthrough goes from "Request ride" to "Driver on the
way" in seconds. With it off, requests wait in the dispatch queue for staff, as in production.
"""
import math
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import Driver, DriverStatus, LocationPoint, Ride, RideStatus
from . import rides as svc
from .settings import all_settings

S = RideStatus
BUSY = [S.en_route, S.arrived, S.onboard]


def km_between(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle distance in km."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(a))


def latest_position(db: Session, vehicle_id) -> LocationPoint | None:
    return db.scalars(select(LocationPoint).where(LocationPoint.vehicle_id == vehicle_id)
                      .order_by(LocationPoint.recorded_at.desc()).limit(1)).first()


def nearest_driver(db: Session, ride: Ride) -> Driver | None:
    """The closest approved, on-shift driver whose vehicle can carry the ride and who is free right now."""
    busy = select(Ride.driver_id).where(Ride.status.in_(BUSY), Ride.driver_id.isnot(None))
    candidates = db.scalars(select(Driver).where(
        Driver.on_shift.is_(True), Driver.status == DriverStatus.approved, Driver.vehicle_id.isnot(None),
        Driver.region_id == ride.region_id, Driver.id.not_in(busy),
    )).all()
    best, best_km = None, math.inf
    for d in candidates:
        if svc.driver_problems(db, d, ride):
            continue
        pos = latest_position(db, d.vehicle_id)
        if pos is None:
            continue
        km = km_between(pos.lat, pos.lng, ride.pickup_lat, ride.pickup_lng)
        if km < best_km:
            best, best_km = d, km
    return best


def auto_dispatch(db: Session, rides: list[Ride], *, on_demand: bool, now: datetime | None = None) -> dict[str, str]:
    """Confirm the booking, give the first leg to the nearest driver and, for "now" rides, send them on
    their way. Returns the pickup codes {ride_ref: code}. If no driver fits, the ride stays on the board."""
    first = rides[0]
    codes = svc.confirm_booking(db, first, svc.SYSTEM, now=now)
    driver = nearest_driver(db, first)
    if driver is not None:
        svc.claim(db, first, driver, svc.Actor("system", None, "Auto-dispatch (demo)"), now=now)
        if on_demand:
            svc.start_trip_to_pickup(first, svc.Actor("driver", driver.id, driver.full_name))
    return codes


def eta_minutes(db: Session, ride: Ride) -> float | None:
    """Rough minutes until the driver reaches pickup, from the vehicle's last position."""
    if ride.vehicle_id is None or ride.status != S.en_route:
        return None
    pos = latest_position(db, ride.vehicle_id)
    if pos is None:
        return None
    cfg = all_settings(db)
    km = km_between(pos.lat, pos.lng, ride.pickup_lat, ride.pickup_lng) * cfg["road_factor"]
    speed = max(pos.speed_kmh or 0, cfg["avg_speed_kmh"])
    return max(1.0, km / speed * 60)


def demo_on(db: Session) -> bool:
    return get_settings().env != "production" and bool(all_settings(db).get("demo_auto_dispatch"))


