from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from .. import schemas
from ..auth import CAN_BOOK, check_region, current_staff, region_filter, require
from ..db import get_db
from ..models import Caregiver, Rider, RiderStatus, StaffUser
from ..services.rides import utcnow

router = APIRouter(prefix="/riders", tags=["riders"])


def _digits(s: str) -> str:
    return "".join(ch for ch in s if ch.isdigit())


@router.get("", response_model=list[schemas.RiderOut])
def list_riders(status: RiderStatus | None = None, db: Session = Depends(get_db),
                user: StaffUser = Depends(current_staff)):
    q = select(Rider).options(selectinload(Rider.caregivers)).where(region_filter(user, Rider.region_id))
    if status:
        q = q.where(Rider.status == status)
    return db.scalars(q.order_by(Rider.last_name, Rider.first_name).limit(500)).all()


@router.get("/lookup", response_model=list[schemas.RiderOut])
def lookup(q: str = Query(min_length=3), db: Session = Depends(get_db), user: StaffUser = Depends(current_staff)):
    """Find riders by phone (rider's or a caregiver's), NHIS number, or name."""
    term = q.strip()
    digits = _digits(term)
    conds = [Rider.nhis_number.ilike(f"%{term}%"),
             (Rider.first_name + " " + Rider.last_name).ilike(f"%{term}%")]
    if len(digits) >= 6:
        tail = digits[-9:]  # match 024..., +23324..., 23324... alike
        conds += [Rider.phone.like(f"%{tail}"),
                  Rider.id.in_(select(Caregiver.rider_id).where(Caregiver.phone.like(f"%{tail}")))]
    return db.scalars(
        select(Rider).options(selectinload(Rider.caregivers))
        .where(or_(*conds), region_filter(user, Rider.region_id)).order_by(Rider.last_name).limit(20)
    ).all()


@router.get("/{rider_id}", response_model=schemas.RiderOut)
def get_rider(rider_id: UUID, db: Session = Depends(get_db), user: StaffUser = Depends(current_staff)):
    rider = db.get(Rider, rider_id)
    if rider is None:
        raise HTTPException(404, "Rider not found")
    check_region(user, rider.region_id)
    return rider


@router.post("", response_model=schemas.RiderOut, status_code=201)
def create_rider(body: schemas.RiderIn, db: Session = Depends(get_db), user: StaffUser = Depends(require(CAN_BOOK))):
    check_region(user, body.region_id)
    if db.scalars(select(Rider).where(Rider.nhis_number == body.nhis_number)).first():
        raise HTTPException(409, "A rider with this NHIS number is already registered")
    data = body.model_dump(exclude={"caregivers"})
    rider = Rider(**data, status=RiderStatus.active)
    rider.caregivers = [Caregiver(**c.model_dump()) for c in body.caregivers]
    db.add(rider)
    db.commit()
    return rider


@router.put("/{rider_id}", response_model=schemas.RiderOut)
def update_rider(rider_id: UUID, body: schemas.RiderIn, db: Session = Depends(get_db),
                 user: StaffUser = Depends(require(CAN_BOOK))):
    rider = db.get(Rider, rider_id)
    if rider is None:
        raise HTTPException(404, "Rider not found")
    check_region(user, rider.region_id)
    if body.nhis_number != rider.nhis_number:
        rider.nhis_verified_at = rider.nhis_verified_by = None  # a changed number must be checked again
    for k, v in body.model_dump(exclude={"caregivers"}).items():
        setattr(rider, k, v)
    rider.caregivers = [Caregiver(**c.model_dump()) for c in body.caregivers]
    db.commit()
    return rider


@router.post("/{rider_id}/status", response_model=schemas.RiderOut)
def set_status(rider_id: UUID, status: RiderStatus, db: Session = Depends(get_db),
               user: StaffUser = Depends(require(CAN_BOOK))):
    rider = db.get(Rider, rider_id)
    if rider is None:
        raise HTTPException(404, "Rider not found")
    check_region(user, rider.region_id)
    rider.status = status
    db.commit()
    return rider


@router.post("/{rider_id}/verify-nhis", response_model=schemas.RiderOut)
def verify_nhis(rider_id: UUID, verified: bool = True, db: Session = Depends(get_db),
                user: StaffUser = Depends(require(CAN_BOOK))):
    """Record that staff have checked the rider's NHIS card. A rider awaiting verification becomes active."""
    rider = db.get(Rider, rider_id)
    if rider is None:
        raise HTTPException(404, "Rider not found")
    check_region(user, rider.region_id)
    if verified:
        rider.nhis_verified_at, rider.nhis_verified_by = utcnow(), user.id
        if rider.status == RiderStatus.awaiting_verification:
            rider.status = RiderStatus.active
    else:
        rider.nhis_verified_at = rider.nhis_verified_by = None
    db.commit()
    return rider
