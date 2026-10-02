"""Staff authentication and role checks.

- dev:     the X-Dev-User header names a staff email (default: the first super admin). Local only.
- cognito: a Cognito ID or access token in `Authorization: Bearer ...`, matched to a staff user by `sub`
           (or by email on first sign-in, after which the `sub` is stored).
"""
import time
from functools import lru_cache

import httpx
from fastapi import Depends, Header, HTTPException, status
from jose import jwt
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_db
from .models import StaffRole, StaffUser
from .services.rides import Actor

R = StaffRole
CAN_BOOK = {R.booking_agent, R.dispatcher, R.regional_admin, R.super_admin}
CAN_DISPATCH = {R.dispatcher, R.regional_admin, R.super_admin}
CAN_PRICE = {R.regional_admin, R.super_admin}
CAN_MANAGE_DRIVERS = {R.regional_admin, R.super_admin}
CAN_SETTINGS = {R.super_admin}
READ_ALL = set(R)


@lru_cache
def _jwks(url: str) -> dict:
    return httpx.get(url, timeout=5).json()


def _verify_cognito(token: str) -> dict:
    s = get_settings()
    issuer = f"https://cognito-idp.{s.cognito_region}.amazonaws.com/{s.cognito_user_pool_id}"
    keys = _jwks(f"{issuer}/.well-known/jwks.json")["keys"]
    kid = jwt.get_unverified_header(token)["kid"]
    key = next((k for k in keys if k["kid"] == kid), None)
    if key is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Unknown signing key")
    claims = jwt.decode(token, key, algorithms=["RS256"], issuer=issuer, options={"verify_aud": False})
    aud = claims.get("aud") or claims.get("client_id")
    if aud != s.cognito_app_client_id or claims.get("exp", 0) < time.time():
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Token not valid for this app")
    return claims


def current_staff(
    db: Session = Depends(get_db),
    authorization: str | None = Header(default=None),
    x_dev_user: str | None = Header(default=None),
) -> StaffUser:
    s = get_settings()
    if s.auth_mode == "dev":
        if s.env == "production":
            raise HTTPException(500, "Dev auth is not allowed in production")
        q = select(StaffUser).where(StaffUser.active.is_(True))
        q = q.where(StaffUser.email == x_dev_user) if x_dev_user else q.where(StaffUser.role == R.super_admin)
        user = db.scalars(q.limit(1)).first()
    else:
        if not authorization or not authorization.lower().startswith("bearer "):
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in required")
        try:
            claims = _verify_cognito(authorization.split(" ", 1)[1])
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign-in expired or invalid")
        user = db.scalars(select(StaffUser).where(StaffUser.cognito_sub == claims["sub"])).first()
        if user is None and claims.get("email"):
            user = db.scalars(select(StaffUser).where(StaffUser.email == claims["email"].lower())).first()
            if user is not None:
                user.cognito_sub = claims["sub"]
                db.commit()
    if user is None or not user.active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "No active staff account for this sign-in")
    return user


def require(roles: set[StaffRole]):
    def dep(user: StaffUser = Depends(current_staff)) -> StaffUser:
        if user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Your role can't do this")
        return user

    return dep


def actor_for(user: StaffUser) -> Actor:
    return Actor("staff", user.id, user.name)


def region_filter(user: StaffUser, column):
    """SQL condition limiting regional staff to their own region; HQ staff see all."""
    return True if user.region_id is None else column == user.region_id


def check_region(user: StaffUser, region_id) -> None:
    if user.region_id is not None and user.region_id != region_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
