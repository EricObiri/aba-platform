"""Ride lifecycle: booking, confirmation, claiming, pickup verification, completion, cancellation.

Every status change goes through `_move`, which checks the transition is allowed and writes an audit
event. Routers never set `ride.status` directly.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import (
    Driver,
    DriverStatus,
    LegType,
    MobilityOption,
    RateCard,
    RefCounter,
    Ride,
    RideEvent,
    RideStatus,
    Rider,
    RiderStatus,
)
from . import codes, notify
from .booking_rules import ACCRA, BookingRules, cancellation_is_free, check_companions, check_pickup_time
from .fares import calculate_fare, estimate_trip
from .settings import all_settings

S = RideStatus

ALLOWED: dict[RideStatus, set[RideStatus]] = {
    S.requested: {S.needs_info, S.confirmed, S.cancelled},
    S.needs_info: {S.requested, S.confirmed, S.cancelled},
    S.confirmed: {S.claimed, S.cancelled, S.late_cancel},
    S.claimed: {S.confirmed, S.en_route, S.cancelled, S.late_cancel},
    S.en_route: {S.arrived, S.confirmed, S.late_cancel},
    S.arrived: {S.onboard, S.no_show, S.late_cancel},
    S.onboard: {S.completed},
    S.completed: set(),
    S.cancelled: set(),
    S.late_cancel: set(),
    S.no_show: set(),
}
OPEN_STATUSES = {S.requested, S.needs_info, S.confirmed, S.claimed, S.en_route, S.arrived, S.onboard}
BILLABLE_END = {S.completed, S.late_cancel, S.no_show}


class RideError(Exception):
    """A request that breaks a ride rule. The message is shown to staff as-is."""

    def __init__(self, message: str, problems: list[str] | None = None):
        super().__init__(message)
        self.problems = problems or [message]


@dataclass
class Actor:
    type: str  # staff | driver | rider | system
    id: UUID | None
    name: str


SYSTEM = Actor("system", None, "System")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _event(ride: Ride, actor: Actor, kind: str, note: str | None = None, **kw) -> RideEvent:
    ev = RideEvent(
        kind=kind, actor_type=actor.type, actor_id=actor.id, actor_name=actor.name, note=note, **kw
    )
    ride.events.append(ev)
    return ev


def _move(ride: Ride, to: RideStatus, actor: Actor, note: str | None = None, **kw) -> None:
    if to not in ALLOWED[ride.status]:
        raise RideError(f"A ride that is {ride.status.value.replace('_', ' ')} can't move to {to.value.replace('_', ' ')}.")
    frm = ride.status
    ride.status = to
    _event(ride, actor, "status", note, from_status=frm.value, to_status=to.value, **kw)


def _next_booking_number(db: Session) -> int:
    row = db.execute(
        select(RefCounter).where(RefCounter.name == "booking").with_for_update()
    ).scalar_one_or_none()
    if row is None:
        row = RefCounter(name="booking", value=10000)
        db.add(row)
    row.value += 1
    db.flush()
    return row.value


def legs(db: Session, ride: Ride) -> list[Ride]:
    return list(
        db.scalars(select(Ride).where(Ride.booking_ref == ride.booking_ref).order_by(Ride.pickup_at))
    )


def active_rate_card(db: Session, region_id: UUID, at: datetime) -> RateCard:
    card = db.scalars(
        select(RateCard)
        .where(RateCard.region_id == region_id, RateCard.effective_from <= at)
        .order_by(RateCard.effective_from.desc())
        .limit(1)
    ).first()
    if card is None:
        raise RideError("No rate card is set up for this region yet.")
    return card


def _validate_options(db: Session, options: list[str]) -> None:
    known = set(db.scalars(select(MobilityOption.code).where(MobilityOption.active.is_(True))))
    unknown = [o for o in options if o not in known]
    if unknown:
        raise RideError(f"Unknown mobility option: {', '.join(unknown)}.")


@dataclass
class LegInput:
    pickup_address: str
    pickup_lat: float
    pickup_lng: float
    dropoff_address: str
    dropoff_lat: float
    dropoff_lng: float
    pickup_at: datetime


def price_ride(db: Session, ride: Ride, at: datetime) -> None:
    cfg = all_settings(db)
    est = estimate_trip(
        ride.pickup_lat, ride.pickup_lng, ride.dropoff_lat, ride.dropoff_lng,
        road_factor=cfg["road_factor"], avg_speed_kmh=cfg["avg_speed_kmh"],
        google_key=get_settings().google_maps_api_key,
    )
    card = active_rate_card(db, ride.region_id, at)
    fare = calculate_fare(card, est, ride.mobility_options)
    ride.est_distance_km, ride.est_duration_min, ride.distance_source = (
        est.distance_km, est.duration_min, est.source,
    )
    ride.rate_card_id, ride.fare, ride.fare_breakdown = card.id, fare.total, fare.breakdown


def create_booking(
    db: Session,
    actor: Actor,
    rider: Rider,
    outbound: LegInput,
    *,
    return_pickup_at: datetime | None = None,
    appointment_at: datetime | None = None,
    facility_id: UUID | None = None,
    mobility_options: list[str] | None = None,
    companion_name: str | None = None,
    companion_relationship: str | None = None,
    notes_for_driver: str | None = None,
    booked_via: str = "phone",
    recurring: bool = False,
    check_times: bool = True,
    now: datetime | None = None,
) -> list[Ride]:
    """Create the outbound ride and, if a return time is given, the return leg. Both start as Requested."""
    now = now or utcnow()
    if rider.status != RiderStatus.active:
        raise RideError("This rider can't book until their record is active.")
    options = mobility_options or []
    _validate_options(db, options)
    rules = BookingRules.from_settings(all_settings(db))
    # check_times=False is only used for demo on-demand rides from the rider app (see dispatch.py).
    problems = check_pickup_time(outbound.pickup_at, now, rules, recurring=recurring) if check_times else []
    problems += check_companions(1 if companion_name else 0, rules)
    if return_pickup_at is not None:
        if return_pickup_at <= outbound.pickup_at:
            problems.append("The return pickup must be after the outbound pickup.")
        else:
            problems += [f"Return: {p}" for p in check_pickup_time(return_pickup_at, now, rules, recurring=recurring)]
    if problems:
        raise RideError("The booking doesn't meet the booking rules.", problems)

    number = _next_booking_number(db)
    booking_ref = f"ABA-{number}"
    shared = dict(
        region_id=rider.region_id, rider_id=rider.id, booked_by_staff_id=actor.id if actor.type == "staff" else None,
        booked_via=booked_via, facility_id=facility_id, mobility_options=options,
        companion_name=companion_name, companion_relationship=companion_relationship,
        notes_for_driver=notes_for_driver, booking_ref=booking_ref,
    )
    out = Ride(
        ref=f"{booking_ref}-1", leg=LegType.outbound, appointment_at=appointment_at,
        pickup_address=outbound.pickup_address, pickup_lat=outbound.pickup_lat, pickup_lng=outbound.pickup_lng,
        dropoff_address=outbound.dropoff_address, dropoff_lat=outbound.dropoff_lat,
        dropoff_lng=outbound.dropoff_lng, pickup_at=outbound.pickup_at, **shared,
    )
    created = [out]
    if return_pickup_at is not None:
        created.append(Ride(
            ref=f"{booking_ref}-2", leg=LegType.return_,
            pickup_address=outbound.dropoff_address, pickup_lat=outbound.dropoff_lat,
            pickup_lng=outbound.dropoff_lng, dropoff_address=outbound.pickup_address,
            dropoff_lat=outbound.pickup_lat, dropoff_lng=outbound.pickup_lng,
            pickup_at=return_pickup_at, **shared,
        ))
    for r in created:
        r.rider = rider
        db.add(r)
        price_ride(db, r, now)  # estimate shown to staff; re-priced at confirmation
        _event(r, actor, "status", "Booking created", to_status=S.requested.value)
    db.flush()
    return created


def request_info(db: Session, ride: Ride, actor: Actor, question: str) -> None:
    for leg in legs(db, ride):
        if leg.status == S.requested:
            _move(leg, S.needs_info, actor, question)
    notify.send_sms(db, ride, notify.contact_phone(ride), f"Aba Transport ({ride.booking_ref}): {question}",
                    staff_id=actor.id, staff_name=actor.name)


def mark_info_received(db: Session, ride: Ride, actor: Actor, note: str | None = None) -> None:
    for leg in legs(db, ride):
        if leg.status == S.needs_info:
            _move(leg, S.requested, actor, note or "Information received")


def confirm_booking(db: Session, ride: Ride, actor: Actor, now: datetime | None = None) -> dict[str, str]:
    """Confirm every open leg of the booking at once, post them to the driver board and text the codes.

    Returns {ride_ref: plain_code} so the caller can show them once; only hashes are stored.
    """
    now = now or utcnow()
    to_confirm = [r for r in legs(db, ride) if r.status in (S.requested, S.needs_info)]
    if not to_confirm:
        raise RideError("Nothing in this booking is waiting for confirmation.")
    pepper = get_settings().code_pepper
    issued: dict[str, str] = {}
    for leg in to_confirm:
        if leg.pickup_at <= now:
            raise RideError(f"{leg.ref} has a pickup time in the past. Change the time before confirming.")
        price_ride(db, leg, now)
        code = codes.new_code()
        leg.pickup_code_hash = codes.hash_code(code, str(leg.id), pepper)
        leg.pickup_code_attempts = 0
        leg.confirmed_at = now
        _move(leg, S.confirmed, actor, "Confirmed and posted to the driver board")
        issued[leg.ref] = code
    lines = [
        f"{'Return' if leg.leg == LegType.return_ else 'Pickup'} "
        f"{leg.pickup_at.astimezone(ACCRA):%a %d %b %H:%M}, code {issued[leg.ref]}"
        for leg in to_confirm
    ]
    notify.send_sms(
        db, ride, notify.contact_phone(ride),
        f"Aba Transport: ride {ride.booking_ref} for {ride.rider.first_name} is confirmed. "
        + "; ".join(lines) + ". Give the code to your driver at pickup.",
        staff_id=actor.id, staff_name=actor.name,
    )
    return issued


def reissue_code(db: Session, ride: Ride, actor: Actor) -> str:
    if ride.status not in (S.confirmed, S.claimed, S.en_route, S.arrived):
        raise RideError("A new code can only be issued for a confirmed ride that hasn't started.")
    code = codes.new_code()
    ride.pickup_code_hash = codes.hash_code(code, str(ride.id), get_settings().code_pepper)
    ride.pickup_code_attempts = 0
    _event(ride, actor, "code_reissued", "New pickup code sent; the old one no longer works")
    notify.send_sms(db, ride, notify.contact_phone(ride),
                    f"Aba Transport: new pickup code for {ride.ref} is {code}.",
                    staff_id=actor.id, staff_name=actor.name)
    return code


def cancel(db: Session, ride: Ride, actor: Actor, reason: str, *, whole_booking: bool = True,
           now: datetime | None = None) -> list[Ride]:
    now = now or utcnow()
    free_hours = all_settings(db)["free_cancel_hours"]
    targets = legs(db, ride) if whole_booking else [ride]
    changed = []
    for leg in targets:
        if leg.status not in OPEN_STATUSES or leg.status == S.onboard:
            continue
        free = leg.status in (S.requested, S.needs_info) or cancellation_is_free(leg.pickup_at, now, free_hours)
        to = S.cancelled if free else S.late_cancel
        _move(leg, to, actor, reason)
        leg.cancelled_at, leg.cancel_reason, leg.billable = now, reason, not free
        changed.append(leg)
    if not changed:
        raise RideError("There's nothing left to cancel on this booking.")
    return changed


# ---------- Driver side ----------

def vehicle_can_carry(vehicle, ride: Ride, option_caps: dict[str, str | None]) -> bool:
    needed = {option_caps.get(o) for o in ride.mobility_options} - {None}
    seats_needed = 1 + (1 if ride.companion_name else 0)
    return needed <= set(vehicle.capabilities or []) and vehicle.seats >= seats_needed


def option_capabilities(db: Session) -> dict[str, str | None]:
    return dict(db.execute(select(MobilityOption.code, MobilityOption.requires_capability)).all())


def overlaps(db: Session, driver_id: UUID, ride: Ride) -> Ride | None:
    """Another ride the driver holds whose window overlaps this one (pickup → est. drop-off + 15 min)."""
    start = ride.pickup_at
    end = start + timedelta(minutes=(ride.est_duration_min or 30) + 15)
    held = db.scalars(select(Ride).where(
        Ride.driver_id == driver_id, Ride.id != ride.id,
        Ride.status.in_([S.claimed, S.en_route, S.arrived, S.onboard]),
    ))
    for other in held:
        o_start = other.pickup_at
        o_end = o_start + timedelta(minutes=(other.est_duration_min or 30) + 15)
        if o_start < end and start < o_end:
            return other
    return None


def driver_problems(db: Session, driver: Driver, ride: Ride) -> list[str]:
    problems = []
    if driver.status != DriverStatus.approved:
        problems.append("Driver isn't approved yet.")
    if driver.region_id != ride.region_id:
        problems.append("Driver works in a different region.")
    if driver.vehicle is None:
        problems.append("Driver has no vehicle assigned.")
    elif not vehicle_can_carry(driver.vehicle, ride, option_capabilities(db)):
        problems.append("Driver's vehicle can't carry this ride's mobility needs.")
    clash = overlaps(db, driver.id, ride)
    if clash:
        problems.append(f"Driver already holds {clash.ref} at an overlapping time.")
    return problems


def claim(db: Session, ride: Ride, driver: Driver, actor: Actor, *, override: bool = False,
          now: datetime | None = None) -> None:
    """First claim wins: the update only succeeds while the ride is still Confirmed."""
    now = now or utcnow()
    problems = driver_problems(db, driver, ride)
    if problems and not override:
        raise RideError("This driver can't take the ride.", problems)
    result = db.execute(
        update(Ride)
        .where(Ride.id == ride.id, Ride.status == S.confirmed)
        .values(status=S.claimed, driver_id=driver.id, vehicle_id=driver.vehicle_id, claimed_at=now)
        .execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        db.refresh(ride)
        raise RideError("Another driver claimed this ride first." if ride.status == S.claimed
                        else "This ride is no longer open to claim.")
    db.refresh(ride)
    note = "Assigned by dispatcher" if actor.type == "staff" else "Claimed from the ride board"
    if problems:
        note += " (override: " + "; ".join(problems) + ")"
    _event(ride, actor, "status", note, from_status=S.confirmed.value, to_status=S.claimed.value)
    vehicle = driver.vehicle
    notify.send_sms(
        db, ride, notify.contact_phone(ride),
        f"Aba Transport: {driver.first_name} will collect {ride.rider.first_name} for {ride.ref} "
        f"in {vehicle.make_model if vehicle else 'an Aba vehicle'} {vehicle.plate if vehicle else ''}.".strip(),
    )


def release(db: Session, ride: Ride, actor: Actor, reason: str) -> None:
    """Take a ride back from its driver and put it back on the board."""
    if ride.status not in (S.claimed, S.en_route):
        raise RideError("Only a claimed ride that hasn't reached pickup can be released.")
    _move(ride, S.confirmed, actor, reason)
    ride.driver_id = ride.vehicle_id = ride.claimed_at = None


def start_trip_to_pickup(ride: Ride, actor: Actor) -> None:
    _move(ride, S.en_route, actor)


def mark_arrived(ride: Ride, actor: Actor, lat: float | None = None, lng: float | None = None,
                 now: datetime | None = None) -> None:
    _move(ride, S.arrived, actor, lat=lat, lng=lng)
    ride.arrived_at = now or utcnow()


def verify_pickup_code(db: Session, ride: Ride, actor: Actor, code: str, now: datetime | None = None) -> bool:
    if ride.status != S.arrived:
        raise RideError("Mark arrival before entering the pickup code.")
    limit = all_settings(db)["pickup_code_max_attempts"]
    if ride.pickup_code_attempts >= limit:
        raise RideError("Too many wrong codes. Ask dispatch to issue a new code.")
    if codes.code_matches(code, str(ride.id), get_settings().code_pepper, ride.pickup_code_hash):
        ride.code_verified_at = now or utcnow()
        _move(ride, S.onboard, actor, "Pickup code verified")
        return True
    ride.pickup_code_attempts += 1
    _event(ride, actor, "code_failed", f"Wrong pickup code ({ride.pickup_code_attempts} of {limit})")
    return False


def complete(ride: Ride, actor: Actor, now: datetime | None = None) -> None:
    _move(ride, S.completed, actor)
    ride.completed_at, ride.billable = now or utcnow(), True


def mark_no_show(ride: Ride, actor: Actor, note: str) -> None:
    _move(ride, S.no_show, actor, note)
    ride.billable = True


def override_fare(ride: Ride, actor: Actor, amount: int, reason: str) -> None:
    if not reason.strip():
        raise RideError("Give a reason for the fare change.")
    old = ride.final_fare
    ride.fare_override, ride.fare_override_reason = amount, reason
    _event(ride, actor, "fare_override", f"{old} → {amount} pesewas: {reason}")


# ---------- Alerts ----------

def unclaimed_alert_at(ride: Ride, cfg: dict) -> datetime | None:
    """When staff should be alerted if this confirmed ride is still unclaimed."""
    if ride.status != S.confirmed or ride.confirmed_at is None:
        return None
    standard = ride.pickup_at - timedelta(hours=cfg["unclaimed_alert_hours"])
    short = ride.confirmed_at + timedelta(minutes=cfg["unclaimed_short_notice_minutes"])
    return standard if ride.confirmed_at <= standard else short


def is_unclaimed_alert(ride: Ride, cfg: dict, now: datetime) -> bool:
    due = unclaimed_alert_at(ride, cfg)
    return due is not None and now >= due
