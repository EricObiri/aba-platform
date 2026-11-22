from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import schemas
from ..auth import CAN_PRICE, CAN_SETTINGS, READ_ALL, current_staff, region_filter, require
from ..db import get_db
from ..models import Facility, MobilityOption, RateCard, Region, StaffUser
from ..config import get_settings as get_app_settings
from ..services.settings import all_settings, set_setting

router = APIRouter(tags=["reference"])


@router.get("/me", response_model=schemas.StaffOut)
def me(user: StaffUser = Depends(current_staff)):
    return user


@router.get("/staff", response_model=list[schemas.StaffOut])
def staff(db: Session = Depends(get_db), user: StaffUser = Depends(current_staff)):
    """Used by the dev sign-in picker and user admin."""
    return db.scalars(select(StaffUser).where(StaffUser.active.is_(True)).order_by(StaffUser.name)).all()


@router.get("/regions", response_model=list[schemas.RegionOut])
def regions(db: Session = Depends(get_db), user: StaffUser = Depends(current_staff)):
    return db.scalars(select(Region).where(region_filter(user, Region.id)).order_by(Region.name)).all()


@router.get("/facilities", response_model=list[schemas.FacilityOut])
def facilities(db: Session = Depends(get_db), user: StaffUser = Depends(current_staff)):
    return db.scalars(
        select(Facility).where(Facility.active.is_(True), region_filter(user, Facility.region_id)).order_by(Facility.name)
    ).all()


@router.get("/mobility-options", response_model=list[schemas.MobilityOptionOut])
def mobility_options(db: Session = Depends(get_db), user: StaffUser = Depends(current_staff)):
    return db.scalars(select(MobilityOption).order_by(MobilityOption.sort_order, MobilityOption.name)).all()


@router.post("/mobility-options", response_model=schemas.MobilityOptionOut)
def add_mobility_option(body: schemas.MobilityOptionIn, db: Session = Depends(get_db),
                        user: StaffUser = Depends(require(CAN_SETTINGS))):
    if db.scalars(select(MobilityOption).where(MobilityOption.code == body.code)).first():
        raise HTTPException(409, "An option with that code already exists")
    opt = MobilityOption(**body.model_dump())
    db.add(opt)
    db.commit()
    return opt


@router.put("/mobility-options/{code}", response_model=schemas.MobilityOptionOut)
def edit_mobility_option(code: str, body: schemas.MobilityOptionIn, db: Session = Depends(get_db),
                         user: StaffUser = Depends(require(CAN_SETTINGS))):
    opt = db.scalars(select(MobilityOption).where(MobilityOption.code == code)).first()
    if opt is None:
        raise HTTPException(404, "Not found")
    for k, v in body.model_dump(exclude={"code"}).items():
        setattr(opt, k, v)
    db.commit()
    return opt


@router.get("/rate-cards", response_model=list[schemas.RateCardOut])
def rate_cards(db: Session = Depends(get_db), user: StaffUser = Depends(require(READ_ALL))):
    return db.scalars(
        select(RateCard).where(region_filter(user, RateCard.region_id)).order_by(RateCard.effective_from.desc())
    ).all()


@router.post("/rate-cards", response_model=schemas.RateCardOut)
def add_rate_card(body: schemas.RateCardIn, db: Session = Depends(get_db),
                  user: StaffUser = Depends(require(CAN_PRICE))):
    """Rate cards are never edited in place: a new version takes effect from its date."""
    if user.region_id is not None and body.region_id != user.region_id:
        raise HTTPException(403, "You can only set prices for your region")
    card = RateCard(**body.model_dump())
    db.add(card)
    db.commit()
    return card


@router.get("/settings")
def get_settings_(db: Session = Depends(get_db), user: StaffUser = Depends(current_staff)) -> dict[str, Any]:
    return all_settings(db)


@router.put("/settings/{key}")
def put_setting(key: str, value: Any = Body(..., embed=True), db: Session = Depends(get_db),
                user: StaffUser = Depends(require(CAN_SETTINGS))) -> dict[str, Any]:
    if key == "demo_auto_dispatch" and value and get_app_settings().env == "production":
        raise HTTPException(400, "Demo auto-dispatch can't be turned on in production")
    try:
        set_setting(db, key, value)
    except KeyError:
        raise HTTPException(404, "Unknown setting")
    db.commit()
    return all_settings(db)
