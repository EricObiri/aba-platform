import csv
import io
from datetime import date, datetime, time, timedelta
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from .. import schemas
from ..auth import CAN_MANAGE_DRIVERS, READ_ALL, current_staff, region_filter, require
from ..db import get_db
from ..models import Driver, DriverStatus, LocationPoint, Ride, Shift, StaffUser, Vehicle
from ..services import rides as svc
from ..services.booking_rules import ACCRA
from ..services.settings import all_settings

router = APIRouter(tags=["fleet"])
S = svc.S
STALE_AFTER = timedelta(minutes=5)


@router.get("/drivers", response_model=list[schemas.DriverOut])
def drivers(db: Session = Depends(get_db), user: StaffUser = Depends(current_staff)):
    return db.scalars(select(Driver).options(selectinload(Driver.vehicle))
                      .where(region_filter(user, Driver.region_id)).order_by(Driver.last_name)).all()


@router.post("/drivers/{driver_id}/approve", response_model=schemas.DriverOut)
def approve_driver(driver_id: UUID, db: Session = Depends(get_db),
                   user: StaffUser = Depends(require(CAN_MANAGE_DRIVERS))):
    """Record that staff checked the driver's original documents in person."""
    d = db.get(Driver, driver_id)
    if d is None or (user.region_id and d.region_id != user.region_id):
        raise HTTPException(404, "Driver not found")
    d.status = DriverStatus.approved
    d.documents_checked_at = svc.utcnow()
    d.documents_checked_by = user.id
    db.commit()
    return d


@router.post("/drivers/{driver_id}/suspend", response_model=schemas.DriverOut)
def suspend_driver(driver_id: UUID, db: Session = Depends(get_db),
                   user: StaffUser = Depends(require(CAN_MANAGE_DRIVERS))):
    d = db.get(Driver, driver_id)
    if d is None or (user.region_id and d.region_id != user.region_id):
        raise HTTPException(404, "Driver not found")
    d.status = DriverStatus.suspended
    db.commit()
    return d


@router.get("/vehicles", response_model=list[schemas.VehicleOut])
def vehicles(db: Session = Depends(get_db), user: StaffUser = Depends(current_staff)):
    return db.scalars(select(Vehicle).where(region_filter(user, Vehicle.region_id)).order_by(Vehicle.plate)).all()


@router.get("/fleet/positions", response_model=list[schemas.VehiclePosition])
def positions(db: Session = Depends(get_db), user: StaffUser = Depends(current_staff)):
    """Latest position of every active vehicle, from whichever source reported most recently."""
    now = svc.utcnow()
    latest = (select(LocationPoint.vehicle_id, func.max(LocationPoint.recorded_at).label("t"))
              .group_by(LocationPoint.vehicle_id).subquery())
    points = {p.vehicle_id: p for p in db.scalars(
        select(LocationPoint).join(latest, (LocationPoint.vehicle_id == latest.c.vehicle_id)
                                   & (LocationPoint.recorded_at == latest.c.t)))}
    out = []
    vehicles_ = db.scalars(select(Vehicle).where(Vehicle.active.is_(True), region_filter(user, Vehicle.region_id)))
    for v in vehicles_:
        p = points.get(v.id)
        if p is None:
            continue
        driver = db.scalars(select(Driver).where(Driver.vehicle_id == v.id)).first()
        ride = db.scalars(select(Ride).options(selectinload(Ride.rider)).where(
            Ride.vehicle_id == v.id, Ride.status.in_([S.en_route, S.arrived, S.onboard])
        ).order_by(Ride.pickup_at).limit(1)).first()
        if driver is None or not driver.on_shift:
            state = "offline"
        elif ride is None:
            state = "idle"
        elif ride.status == S.onboard:
            state = "with_rider"
        else:
            state = "to_pickup"
        out.append(schemas.VehiclePosition(
            vehicle_id=v.id, plate=v.plate, make_model=v.make_model, capabilities=v.capabilities,
            driver_id=driver.id if driver else None, driver_name=driver.full_name if driver else None,
            state=state, ride_ref=ride.ref if ride else None,
            rider_name=ride.rider.full_name if ride else None, lat=p.lat, lng=p.lng,
            recorded_at=p.recorded_at, source=p.source.value, stale=now - p.recorded_at > STALE_AFTER,
        ))
    return out


@router.get("/dashboard/summary", response_model=schemas.SummaryOut)
def summary(db: Session = Depends(get_db), user: StaffUser = Depends(current_staff)):
    now, cfg = svc.utcnow(), all_settings(db)
    reg = region_filter(user, Ride.region_id)

    def count(*conds) -> int:
        return db.scalar(select(func.count()).select_from(Ride).where(reg, *conds)) or 0

    start = datetime.combine(now.astimezone(ACCRA).date(), time.min, ACCRA)
    today = (Ride.pickup_at >= start, Ride.pickup_at < start + timedelta(days=1))
    confirmed = db.scalars(select(Ride).where(reg, Ride.status == S.confirmed)).all()
    drivers_on = db.scalars(select(Driver).where(region_filter(user, Driver.region_id), Driver.on_shift.is_(True))).all()
    busy = set(db.scalars(select(Ride.driver_id).where(Ride.status.in_([S.en_route, S.arrived, S.onboard]))))
    return schemas.SummaryOut(
        pending=count(Ride.status == S.requested),
        needs_info=count(Ride.status == S.needs_info),
        confirmed_unclaimed=len(confirmed),
        unclaimed_alerts=sum(1 for r in confirmed if svc.is_unclaimed_alert(r, cfg, now)),
        today_total=count(*today),
        today_completed=count(*today, Ride.status == S.completed),
        in_progress=count(Ride.status.in_([S.en_route, S.arrived, S.onboard])),
        drivers_on_shift=len(drivers_on),
        drivers_idle=sum(1 for d in drivers_on if d.id not in busy),
    )


@router.get("/shifts/export.csv")
def export_shifts(start: date = Query(...), end: date = Query(...), db: Session = Depends(get_db),
                  user: StaffUser = Depends(require(READ_ALL))):
    """Driver shift hours for a date range, for manual payroll until the payroll module ships."""
    t0 = datetime.combine(start, time.min, ACCRA)
    t1 = datetime.combine(end, time.min, ACCRA) + timedelta(days=1)
    rows = db.execute(
        select(Shift, Driver).join(Driver, Shift.driver_id == Driver.id)
        .where(Shift.started_at >= t0, Shift.started_at < t1, region_filter(user, Driver.region_id))
        .order_by(Driver.last_name, Shift.started_at)
    ).all()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["driver", "phone", "contract", "shift_start", "shift_end", "hours"])
    for shift, d in rows:
        end_t = shift.ended_at
        hours = round((end_t - shift.started_at).total_seconds() / 3600, 2) if end_t else ""
        w.writerow([d.full_name, d.phone, d.contract_type.value,
                    shift.started_at.astimezone(ACCRA).isoformat(timespec="minutes"),
                    end_t.astimezone(ACCRA).isoformat(timespec="minutes") if end_t else "open", hours])
    buf.seek(0)
    name = f"aba-shifts-{start}-{end}.csv"
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="{name}"'})
