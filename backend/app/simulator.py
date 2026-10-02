"""Development-only fleet simulator: nudges on-shift vehicles around Accra every few seconds.

Enabled with ABA_SIMULATE_FLEET=true. Never runs when ABA_ENV=production.
"""
import asyncio
import logging
import math
import random

from sqlalchemy import select

from .db import SessionLocal
from .models import Driver, LocationPoint, LocationSource, Ride, RideStatus
from .services.rides import utcnow

log = logging.getLogger("aba.simulator")
ACCRA_CENTRE = (5.5800, -0.2050)


def _step(lat: float, lng: float, tlat: float, tlng: float, km: float) -> tuple[float, float, float]:
    dlat, dlng = tlat - lat, tlng - lng
    dist = math.hypot(dlat, dlng) * 111
    if dist < 0.05:
        return tlat, tlng, 0.0
    f = min(1.0, km / dist)
    heading = (math.degrees(math.atan2(dlng, dlat)) + 360) % 360
    return lat + dlat * f, lng + dlng * f, heading


def tick() -> None:
    with SessionLocal() as db:
        drivers = db.scalars(select(Driver).where(Driver.on_shift.is_(True), Driver.vehicle_id.isnot(None))).all()
        now = utcnow()
        for d in drivers:
            last = db.scalars(select(LocationPoint).where(LocationPoint.vehicle_id == d.vehicle_id)
                              .order_by(LocationPoint.recorded_at.desc()).limit(1)).first()
            lat, lng = (last.lat, last.lng) if last else (
                ACCRA_CENTRE[0] + random.uniform(-0.05, 0.05), ACCRA_CENTRE[1] + random.uniform(-0.06, 0.06))
            ride = db.scalars(select(Ride).where(
                Ride.driver_id == d.id, Ride.status.in_([RideStatus.en_route, RideStatus.onboard])).limit(1)).first()
            if ride is not None:
                target = (ride.pickup_lat, ride.pickup_lng) if ride.status == RideStatus.en_route else (
                    ride.dropoff_lat, ride.dropoff_lng)
                lat, lng, heading = _step(lat, lng, *target, km=0.12)
                speed = 28.0
            else:
                lat += random.uniform(-0.0006, 0.0006)
                lng += random.uniform(-0.0006, 0.0006)
                heading, speed = random.uniform(0, 360), random.uniform(0, 8)
            db.add(LocationPoint(source=LocationSource.simulator, vehicle_id=d.vehicle_id, driver_id=d.id,
                                 ride_id=ride.id if ride else None, recorded_at=now, lat=lat, lng=lng,
                                 speed_kmh=speed, heading=heading, ignition=True))
        db.commit()


async def run(interval: float = 5.0) -> None:
    log.info("Fleet simulator running every %.0fs", interval)
    while True:
        try:
            await asyncio.to_thread(tick)
        except Exception:
            log.exception("Simulator tick failed")
        await asyncio.sleep(interval)
