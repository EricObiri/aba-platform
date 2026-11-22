"""Rider app API: phone sign-in, booking a ride, and following it until the driver arrives.

A phone number signs in with a one-time code sent by SMS. The session covers every rider that number
can book for: the rider's own phone, or a caregiver phone marked as handling bookings.
Outside production the code is also returned in the response, because SMS goes to a log until Aba
chooses a gateway.
"""
import time
from datetime import datetime, timedelta
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, status
from jose import JWTError, jwt
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from ..config import get_settings
from ..db import get_db
from ..models import Caregiver, Facility, MobilityOption, Ride, Rider, RiderLoginCode, RiderStatus
from ..services import codes, dispatch, notify
from ..services import rides as svc
from ..services.fares import estimate_trip
from ..services.settings import all_settings

router = APIRouter(prefix="/rider", tags=["rider app"])
CODE_MINUTES = 10
CODE_ATTEMPTS = 5
BOOKING_LINE = "+233 53 295 1284"


def phone_key(phone: str) -> str:
    """Last 9 digits, so 024..., +23324... and 23324... are the same number."""
    digits = "".join(ch for ch in phone if ch.isdigit())
    return digits[-9:]


def riders_for_phone(db: Session, key: str) -> list[Rider]:
    """Riders this phone can book for: their own number, or a caregiver who handles booking."""
    if len(key) < 9:
        return []
    cg = select(Caregiver.rider_id).where(Caregiver.phone.like(f"%{key}"), Caregiver.handles_booking.is_(True))
    return list(db.scalars(
        select(Rider).options(selectinload(Rider.caregivers))
        .where(or_(Rider.phone.like(f"%{key}"), Rider.id.in_(cg)), Rider.status != RiderStatus.inactive)
        .order_by(Rider.first_name)
    ))


# ---------- Sign-in ----------

class StartIn(BaseModel):
    phone: str = Field(min_length=9, max_length=20)


class StartOut(BaseModel):
    sent_to: str
    demo_code: str | None = None  # only outside production


class VerifyIn(BaseModel):
    phone: str
    code: str = Field(min_length=6, max_length=6)


class SessionOut(BaseModel):
    token: str
    expires_at: datetime


@router.post("/auth/start", response_model=StartOut)
def start_sign_in(body: StartIn, db: Session = Depends(get_db)):
    key = phone_key(body.phone)
    riders = riders_for_phone(db, key)
    if not riders:
        raise HTTPException(404, f"This number isn't registered with Aba Transport yet. Call {BOOKING_LINE} "
                                 "and our team will set you up.")
    code = codes.new_code()
    now = svc.utcnow()
    db.add(RiderLoginCode(phone=key, code_hash=codes.hash_code(code, key, get_settings().code_pepper),
                          expires_at=now + timedelta(minutes=CODE_MINUTES)))
    notify.send_sms(db, None, body.phone, f"Aba Transport: your sign-in code is {code}. It expires in "
                    f"{CODE_MINUTES} minutes. Don't share it.", rider_id=riders[0].id)
    db.commit()
    masked = "•" * 5 + key[-4:]
    return StartOut(sent_to=masked, demo_code=code if get_settings().env != "production" else None)


@router.post("/auth/verify", response_model=SessionOut)
def verify_sign_in(body: VerifyIn, db: Session = Depends(get_db)):
    key = phone_key(body.phone)
    now = svc.utcnow()
    row = db.scalars(select(RiderLoginCode).where(
        RiderLoginCode.phone == key, RiderLoginCode.used_at.is_(None), RiderLoginCode.expires_at > now,
    ).order_by(RiderLoginCode.created_at.desc()).limit(1)).first()
    if row is None:
        raise HTTPException(400, "That code has expired. Ask for a new one.")
    if row.attempts >= CODE_ATTEMPTS:
        raise HTTPException(429, "Too many wrong codes. Ask for a new one.")
    if not codes.code_matches(body.code, key, get_settings().code_pepper, row.code_hash):
        row.attempts += 1
        db.commit()
        raise HTTPException(400, "That code isn't right. Check the SMS and try again.")
    row.used_at = now
    db.commit()
    s = get_settings()
    exp = now + timedelta(days=s.rider_session_days)
    token = jwt.encode({"sub": key, "typ": "rider", "exp": int(exp.timestamp())}, s.rider_token_secret,
                       algorithm="HS256")
    return SessionOut(token=token, expires_at=exp)


def current_phone(authorization: str | None = Header(default=None)) -> str:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in required")
    try:
        claims = jwt.decode(authorization.split(" ", 1)[1], get_settings().rider_token_secret, algorithms=["HS256"])
    except JWTError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Your sign-in has expired. Sign in again.")
    if claims.get("typ") != "rider" or claims.get("exp", 0) < time.time():
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Your sign-in has expired. Sign in again.")
    return claims["sub"]


# ---------- Profile and reference data ----------

class RiderBrief(BaseModel):
    id: UUID
    first_name: str
    full_name: str
    is_self: bool
    home_address: str
    home_lat: float
    home_lng: float
    standing_options: list[str]
    nhis_verified: bool
    can_book: bool


class PlaceOut(BaseModel):
    id: UUID
    name: str
    address: str
    lat: float
    lng: float


class OptionOut(BaseModel):
    code: str
    name: str


class MeOut(BaseModel):
    phone_last4: str
    riders: list[RiderBrief]
    facilities: list[PlaceOut]
    options: list[OptionOut]
    demo_auto_dispatch: bool
    min_lead_hours: float
    max_days_ahead: int
    operating_start: str
    operating_end: str
    booking_line: str = BOOKING_LINE


@router.get("/me", response_model=MeOut)
def me(db: Session = Depends(get_db), phone: str = Depends(current_phone)):
    riders = riders_for_phone(db, phone)
    if not riders:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "This number no longer has riders to book for.")
    cfg = all_settings(db)
    region_ids = {r.region_id for r in riders}
    return MeOut(
        phone_last4=phone[-4:],
        riders=[RiderBrief(
            id=r.id, first_name=r.first_name, full_name=r.full_name, is_self=phone_key(r.phone) == phone,
            home_address=r.home_address, home_lat=r.home_lat, home_lng=r.home_lng,
            standing_options=r.standing_options or [], nhis_verified=r.nhis_verified_at is not None,
            can_book=r.status == RiderStatus.active,
        ) for r in riders],
        facilities=[PlaceOut(id=f.id, name=f.name, address=f.address, lat=f.lat, lng=f.lng) for f in db.scalars(
            select(Facility).where(Facility.active.is_(True), Facility.region_id.in_(region_ids)).order_by(Facility.name))],
        options=[OptionOut(code=o.code, name=o.name) for o in db.scalars(
            select(MobilityOption).where(MobilityOption.active.is_(True)).order_by(MobilityOption.sort_order))],
        demo_auto_dispatch=dispatch.demo_on(db),
        min_lead_hours=cfg["min_lead_hours"], max_days_ahead=cfg["max_days_ahead"],
        operating_start=cfg["operating_start"], operating_end=cfg["operating_end"],
    )


def _my_rider(db: Session, phone: str, rider_id: UUID) -> Rider:
    for r in riders_for_phone(db, phone):
        if r.id == rider_id:
            return r
    raise HTTPException(404, "Rider not found")


def _my_ride(db: Session, phone: str, ride_id: UUID) -> Ride:
    ride = db.get(Ride, ride_id)
    if ride is None or ride.rider_id not in {r.id for r in riders_for_phone(db, phone)}:
        raise HTTPException(404, "Ride not found")
    return ride


# ---------- Booking ----------

class Point(BaseModel):
    address: str = Field(min_length=2, max_length=300)
    lat: float
    lng: float


class EstimateIn(BaseModel):
    pickup: Point
    dropoff: Point


class EstimateOut(BaseModel):
    distance_km: float
    duration_min: float


@router.post("/estimate", response_model=EstimateOut)
def estimate(body: EstimateIn, db: Session = Depends(get_db), phone: str = Depends(current_phone)):
    cfg = all_settings(db)
    est = estimate_trip(body.pickup.lat, body.pickup.lng, body.dropoff.lat, body.dropoff.lng,
                        road_factor=cfg["road_factor"], avg_speed_kmh=cfg["avg_speed_kmh"],
                        google_key=get_settings().google_maps_api_key)
    return EstimateOut(distance_km=round(est.distance_km, 1), duration_min=round(est.duration_min))


class RideRequestIn(BaseModel):
    rider_id: UUID
    pickup: Point
    dropoff: Point
    facility_id: UUID | None = None
    when: Literal["now"] | datetime
    return_at: datetime | None = None
    mobility_options: list[str] = []
    companion_name: str | None = Field(default=None, max_length=120)
    notes_for_driver: str | None = Field(default=None, max_length=500)


class DriverView(BaseModel):
    first_name: str
    phone: str
    vehicle: str
    plate: str
    capabilities: list[str]


class RideView(BaseModel):
    id: UUID
    ref: str
    booking_ref: str
    leg: str
    rider_first_name: str
    status: str
    pickup_address: str
    pickup_lat: float
    pickup_lng: float
    dropoff_address: str
    dropoff_lat: float
    dropoff_lng: float
    pickup_at: datetime
    mobility_options: list[str]
    companion_name: str | None
    est_distance_km: float | None
    est_duration_min: float | None
    driver: DriverView | None
    vehicle_lat: float | None = None
    vehicle_lng: float | None = None
    vehicle_heading: float | None = None
    eta_min: float | None = None
    can_cancel: bool
    cancel_is_free: bool


class RequestOut(BaseModel):
    rides: list[RideView]
    # Pickup codes, shown to the rider once (they're also texted). Only hashes are stored.
    codes: dict[str, str]


def view(db: Session, ride: Ride) -> RideView:
    d, v = ride.driver, ride.vehicle
    pos = dispatch.latest_position(db, ride.vehicle_id) if ride.vehicle_id and ride.status in (
        svc.S.claimed, svc.S.en_route, svc.S.arrived, svc.S.onboard) else None
    free_hours = all_settings(db)["free_cancel_hours"]
    return RideView(
        id=ride.id, ref=ride.ref, booking_ref=ride.booking_ref, leg=ride.leg.value,
        rider_first_name=ride.rider.first_name, status=ride.status.value,
        pickup_address=ride.pickup_address, pickup_lat=ride.pickup_lat, pickup_lng=ride.pickup_lng,
        dropoff_address=ride.dropoff_address, dropoff_lat=ride.dropoff_lat, dropoff_lng=ride.dropoff_lng,
        pickup_at=ride.pickup_at, mobility_options=ride.mobility_options or [], companion_name=ride.companion_name,
        est_distance_km=ride.est_distance_km, est_duration_min=ride.est_duration_min,
        driver=DriverView(first_name=d.first_name, phone=d.phone, vehicle=v.make_model if v else "Aba vehicle",
                          plate=v.plate if v else "", capabilities=v.capabilities if v else []) if d else None,
        vehicle_lat=pos.lat if pos else None, vehicle_lng=pos.lng if pos else None,
        vehicle_heading=pos.heading if pos else None, eta_min=dispatch.eta_minutes(db, ride),
        can_cancel=ride.status in (svc.S.requested, svc.S.needs_info, svc.S.confirmed, svc.S.claimed, svc.S.en_route),
        cancel_is_free=ride.status in (svc.S.requested, svc.S.needs_info)
        or svc.cancellation_is_free(ride.pickup_at, svc.utcnow(), free_hours),
    )


def _err(e: svc.RideError) -> HTTPException:
    return HTTPException(422, {"message": str(e), "problems": e.problems})


@router.post("/rides", response_model=RequestOut, status_code=201)
def request_ride(body: RideRequestIn, db: Session = Depends(get_db), phone: str = Depends(current_phone)):
    rider = _my_rider(db, phone, body.rider_id)
    demo = dispatch.demo_on(db)
    now = svc.utcnow()
    on_demand = body.when == "now"
    if on_demand and not demo:
        raise HTTPException(422, {"message": "Rides are booked ahead. Choose a pickup time.",
                                  "problems": ["Rides are booked ahead. Choose a pickup time."]})
    pickup_at = now + timedelta(minutes=5) if on_demand else body.when
    actor = svc.Actor("rider", rider.id, rider.full_name)
    try:
        created = svc.create_booking(
            db, actor, rider,
            svc.LegInput(body.pickup.address, body.pickup.lat, body.pickup.lng,
                         body.dropoff.address, body.dropoff.lat, body.dropoff.lng, pickup_at),
            return_pickup_at=body.return_at, facility_id=body.facility_id,
            mobility_options=body.mobility_options, companion_name=body.companion_name or None,
            companion_relationship="Companion" if body.companion_name else None,
            notes_for_driver=body.notes_for_driver, booked_via="rider_app",
            check_times=not on_demand, now=now,
        )
        issued = dispatch.auto_dispatch(db, created, on_demand=on_demand, now=now) if demo else {}
    except svc.RideError as e:
        db.rollback()
        raise _err(e)
    db.commit()
    return RequestOut(rides=[view(db, r) for r in created], codes=issued)


@router.get("/rides", response_model=list[RideView])
def my_rides(db: Session = Depends(get_db), phone: str = Depends(current_phone)):
    ids = [r.id for r in riders_for_phone(db, phone)]
    since = svc.utcnow() - timedelta(days=2)
    rides = db.scalars(select(Ride).where(Ride.rider_id.in_(ids), Ride.pickup_at >= since)
                       .order_by(Ride.pickup_at).limit(30)).all()
    return [view(db, r) for r in rides]


@router.get("/rides/{ride_id}", response_model=RideView)
def ride_status(ride_id: UUID, db: Session = Depends(get_db), phone: str = Depends(current_phone)):
    return view(db, _my_ride(db, phone, ride_id))


class RiderCancelIn(BaseModel):
    reason: str = Field(default="Cancelled by the rider in the app", max_length=300)


@router.post("/rides/{ride_id}/cancel", response_model=list[RideView])
def cancel_ride(ride_id: UUID, body: RiderCancelIn, db: Session = Depends(get_db),
                phone: str = Depends(current_phone)):
    ride = _my_ride(db, phone, ride_id)
    try:
        changed = svc.cancel(db, ride, svc.Actor("rider", ride.rider_id, ride.rider.full_name), body.reason)
    except svc.RideError as e:
        raise _err(e)
    db.commit()
    return [view(db, r) for r in changed]
