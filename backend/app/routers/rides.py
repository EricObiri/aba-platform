from datetime import date, datetime, time, timedelta
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import and_, select
from sqlalchemy.orm import Session, selectinload

from .. import schemas
from ..auth import CAN_BOOK, CAN_DISPATCH, CAN_PRICE, actor_for, check_region, current_staff, region_filter, require
from ..db import get_db
from ..models import Driver, DriverStatus, Message, MessageChannel, MessageDirection, Ride, Rider, StaffUser
from ..services import notify
from ..services import rides as svc
from ..services.booking_rules import ACCRA
from ..services.fares import calculate_fare, estimate_trip, haversine_km
from ..services.settings import all_settings

router = APIRouter(prefix="/rides", tags=["rides"])
S = svc.S

VIEWS = {
    "pending": [S.requested],
    "needs_info": [S.needs_info],
    "confirmed": [S.confirmed, S.claimed],
    "in_progress": [S.en_route, S.arrived, S.onboard],
    "completed": [S.completed],
    "cancelled": [S.cancelled, S.late_cancel, S.no_show],
}


def _load(db: Session, ride_id: UUID, user: StaffUser) -> Ride:
    ride = db.get(Ride, ride_id)
    if ride is None:
        raise HTTPException(404, "Ride not found")
    check_region(user, ride.region_id)
    return ride


def ride_out(ride: Ride, cfg: dict, now: datetime, model=schemas.RideOut, **extra):
    out = model.model_validate(ride, from_attributes=True).model_copy(update=extra)
    out.alert_due_at = svc.unclaimed_alert_at(ride, cfg)
    out.unclaimed_alert = svc.is_unclaimed_alert(ride, cfg, now)
    return out


def detail(db: Session, ride: Ride) -> schemas.RideDetailOut:
    db.refresh(ride)
    cfg, now = all_settings(db), svc.utcnow()
    others = [ride_out(r, cfg, now) for r in svc.legs(db, ride) if r.id != ride.id]
    return ride_out(ride, cfg, now, schemas.RideDetailOut, other_legs=others)


def _wrap(fn):
    try:
        return fn()
    except svc.RideError as e:
        raise HTTPException(422, {"message": str(e), "problems": e.problems})


@router.get("", response_model=list[schemas.RideOut])
def list_rides(
    view: str = Query("pending", pattern="^(pending|needs_info|confirmed|today|in_progress|completed|cancelled|exceptions|all)$"),
    day: date | None = None,
    rider_id: UUID | None = None,
    db: Session = Depends(get_db),
    user: StaffUser = Depends(current_staff),
):
    q = (select(Ride).options(selectinload(Ride.rider).selectinload(Rider.caregivers),
                              selectinload(Ride.driver), selectinload(Ride.vehicle))
         .where(region_filter(user, Ride.region_id)))
    cfg, now = all_settings(db), svc.utcnow()
    if rider_id:
        q = q.where(Ride.rider_id == rider_id)
    if view in VIEWS:
        q = q.where(Ride.status.in_(VIEWS[view]))
    elif view == "today" or day:
        d = day or now.astimezone(ACCRA).date()
        start = datetime.combine(d, time.min, ACCRA)
        q = q.where(and_(Ride.pickup_at >= start, Ride.pickup_at < start + timedelta(days=1)))
    elif view == "exceptions":
        q = q.where(Ride.status == S.confirmed)
    q = q.order_by(Ride.pickup_at).limit(500)
    rides = [ride_out(r, cfg, now) for r in db.scalars(q)]
    if view == "exceptions":
        rides = [r for r in rides if r.unclaimed_alert]
    return rides


@router.get("/{ride_id}", response_model=schemas.RideDetailOut)
def get_ride(ride_id: UUID, db: Session = Depends(get_db), user: StaffUser = Depends(current_staff)):
    return detail(db, _load(db, ride_id, user))


@router.post("/quote")
def quote(body: schemas.BookingIn, db: Session = Depends(get_db), user: StaffUser = Depends(require(CAN_BOOK))):
    """Fare estimate shown while booking. The fare is fixed at confirmation."""
    rider = db.get(Rider, body.rider_id)
    if rider is None:
        raise HTTPException(404, "Rider not found")
    cfg = all_settings(db)
    from ..config import get_settings

    est = estimate_trip(body.pickup.lat, body.pickup.lng, body.dropoff.lat, body.dropoff.lng,
                        road_factor=cfg["road_factor"], avg_speed_kmh=cfg["avg_speed_kmh"],
                        google_key=get_settings().google_maps_api_key)
    card = _wrap(lambda: svc.active_rate_card(db, rider.region_id, svc.utcnow()))
    fare = calculate_fare(card, est, body.mobility_options)
    legs = 2 if body.return_pickup_at else 1
    return {"per_leg": fare.total, "legs": legs, "total": fare.total * legs, "breakdown": fare.breakdown,
            "distance_source": est.source, "rate_card": card.name}


@router.post("", response_model=schemas.BookingOut, status_code=201)
def book(body: schemas.BookingIn, db: Session = Depends(get_db), user: StaffUser = Depends(require(CAN_BOOK))):
    rider = db.get(Rider, body.rider_id)
    if rider is None:
        raise HTTPException(404, "Rider not found")
    check_region(user, rider.region_id)
    leg = svc.LegInput(body.pickup.address, body.pickup.lat, body.pickup.lng,
                       body.dropoff.address, body.dropoff.lat, body.dropoff.lng, body.pickup_at)
    created = _wrap(lambda: svc.create_booking(
        db, actor_for(user), rider, leg, return_pickup_at=body.return_pickup_at,
        appointment_at=body.appointment_at, facility_id=body.facility_id,
        mobility_options=body.mobility_options, companion_name=body.companion_name,
        companion_relationship=body.companion_relationship, notes_for_driver=body.notes_for_driver,
    ))
    db.commit()
    cfg, now = all_settings(db), svc.utcnow()
    return {"rides": [ride_out(r, cfg, now) for r in created]}


@router.post("/{ride_id}/request-info", response_model=schemas.RideDetailOut)
def request_info(ride_id: UUID, body: schemas.InfoRequestIn, db: Session = Depends(get_db),
                 user: StaffUser = Depends(require(CAN_BOOK))):
    ride = _load(db, ride_id, user)
    _wrap(lambda: svc.request_info(db, ride, actor_for(user), body.question))
    db.commit()
    return detail(db, ride)


@router.post("/{ride_id}/info-received", response_model=schemas.RideDetailOut)
def info_received(ride_id: UUID, db: Session = Depends(get_db), user: StaffUser = Depends(require(CAN_BOOK))):
    ride = _load(db, ride_id, user)
    _wrap(lambda: svc.mark_info_received(db, ride, actor_for(user)))
    db.commit()
    return detail(db, ride)


@router.post("/{ride_id}/confirm", response_model=schemas.ConfirmOut)
def confirm(ride_id: UUID, db: Session = Depends(get_db), user: StaffUser = Depends(require(CAN_DISPATCH))):
    ride = _load(db, ride_id, user)
    issued = _wrap(lambda: svc.confirm_booking(db, ride, actor_for(user)))
    db.commit()
    cfg, now = all_settings(db), svc.utcnow()
    return {"rides": [ride_out(r, cfg, now) for r in svc.legs(db, ride)], "codes": issued}


@router.post("/{ride_id}/cancel", response_model=schemas.RideDetailOut)
def cancel(ride_id: UUID, body: schemas.CancelIn, db: Session = Depends(get_db),
           user: StaffUser = Depends(require(CAN_BOOK))):
    ride = _load(db, ride_id, user)
    _wrap(lambda: svc.cancel(db, ride, actor_for(user), body.reason, whole_booking=body.whole_booking))
    db.commit()
    return detail(db, ride)


@router.post("/{ride_id}/messages", response_model=schemas.RideDetailOut)
def message(ride_id: UUID, body: schemas.MessageIn, db: Session = Depends(get_db),
            user: StaffUser = Depends(require(CAN_BOOK))):
    ride = _load(db, ride_id, user)
    if body.channel == "note":
        db.add(Message(ride_id=ride.id, rider_id=ride.rider_id, channel=MessageChannel.note,
                       direction=MessageDirection.internal, body=body.body, sender_staff_id=user.id,
                       sender_name=user.name, delivery_status="logged"))
    else:
        notify.send_sms(db, ride, notify.contact_phone(ride), body.body, staff_id=user.id, staff_name=user.name)
    db.commit()
    return detail(db, ride)


@router.get("/{ride_id}/eligible-drivers", response_model=list[schemas.EligibleDriverOut])
def eligible_drivers(ride_id: UUID, db: Session = Depends(get_db), user: StaffUser = Depends(require(CAN_DISPATCH))):
    """Approved drivers in the ride's region, best first, with any reason they can't take it."""
    from ..models import LocationPoint

    ride = _load(db, ride_id, user)
    drivers = db.scalars(select(Driver).options(selectinload(Driver.vehicle))
                         .where(Driver.region_id == ride.region_id, Driver.status == DriverStatus.approved)).all()
    out = []
    for d in drivers:
        last = None
        if d.vehicle_id:
            last = db.scalars(select(LocationPoint).where(LocationPoint.vehicle_id == d.vehicle_id)
                              .order_by(LocationPoint.recorded_at.desc()).limit(1)).first()
        dist = round(haversine_km(last.lat, last.lng, ride.pickup_lat, ride.pickup_lng), 1) if last else None
        out.append(schemas.EligibleDriverOut(driver=schemas.DriverOut.model_validate(d),
                                             problems=svc.driver_problems(db, d, ride), distance_km=dist))
    out.sort(key=lambda e: (len(e.problems) > 0, not e.driver.on_shift, e.distance_km if e.distance_km is not None else 1e9))
    return out


@router.post("/{ride_id}/assign", response_model=schemas.RideDetailOut)
def assign(ride_id: UUID, body: schemas.AssignIn, db: Session = Depends(get_db),
           user: StaffUser = Depends(require(CAN_DISPATCH))):
    ride = _load(db, ride_id, user)
    driver = db.get(Driver, body.driver_id)
    if driver is None:
        raise HTTPException(404, "Driver not found")
    _wrap(lambda: svc.claim(db, ride, driver, actor_for(user), override=body.override))
    db.commit()
    return detail(db, ride)


@router.post("/{ride_id}/release", response_model=schemas.RideDetailOut)
def release(ride_id: UUID, body: schemas.ReleaseIn, db: Session = Depends(get_db),
            user: StaffUser = Depends(require(CAN_DISPATCH))):
    ride = _load(db, ride_id, user)
    _wrap(lambda: svc.release(db, ride, actor_for(user), body.reason))
    db.commit()
    return detail(db, ride)


@router.post("/{ride_id}/reissue-code")
def reissue_code(ride_id: UUID, db: Session = Depends(get_db), user: StaffUser = Depends(require(CAN_DISPATCH))):
    ride = _load(db, ride_id, user)
    code = _wrap(lambda: svc.reissue_code(db, ride, actor_for(user)))
    db.commit()
    return {"ref": ride.ref, "code": code}


@router.post("/{ride_id}/fare-override", response_model=schemas.RideDetailOut)
def fare_override(ride_id: UUID, body: schemas.FareOverrideIn, db: Session = Depends(get_db),
                  user: StaffUser = Depends(require(CAN_PRICE | CAN_DISPATCH))):
    ride = _load(db, ride_id, user)
    _wrap(lambda: svc.override_fare(ride, actor_for(user), body.amount, body.reason))
    db.commit()
    return detail(db, ride)
