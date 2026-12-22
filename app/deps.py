"""Request dependencies: the current user and admin / job guards.

Auth options, in order:
  1. Authorization: Bearer <Supabase access token>  (verified with the JWT secret or the project's JWKS)
  2. X-Demo-User: <user id or golden name>           (DEMO_MODE only; judges join as guests)
"""
from __future__ import annotations

import logging
from functools import lru_cache

import jwt
from fastapi import Depends, Header, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.models import User

log = logging.getLogger("campusloop.auth")


@lru_cache
def _jwks():
    return jwt.PyJWKClient(f"{settings.supabase_url}/auth/v1/.well-known/jwks.json")


def _decode(token: str) -> dict:
    if settings.supabase_jwt_secret:
        return jwt.decode(token, settings.supabase_jwt_secret, algorithms=["HS256"], audience="authenticated")
    if settings.supabase_url:
        key = _jwks().get_signing_key_from_jwt(token)
        return jwt.decode(token, key.key, algorithms=["ES256", "RS256"], audience="authenticated")
    raise HTTPException(401, "Supabase auth is not configured")


def current_user(db: Session = Depends(get_db), authorization: str | None = Header(default=None),
                 x_demo_user: str | None = Header(default=None)) -> User:
    if authorization and authorization.lower().startswith("bearer "):
        try:
            claims = _decode(authorization.split(" ", 1)[1])
        except jwt.PyJWTError as e:
            raise HTTPException(401, f"invalid token: {e}") from e
        sub = claims["sub"]
        user = db.execute(select(User).where(User.auth_user_id == sub)).scalar_one_or_none()
        if user is None:
            meta = claims.get("user_metadata") or {}
            user = User(auth_user_id=sub, name=meta.get("full_name") or meta.get("name") or (claims.get("email") or "Student").split("@")[0])
            db.add(user)
            db.commit()
        return user
    if settings.demo_mode and x_demo_user:
        key = x_demo_user.strip()
        user = db.get(User, key) or db.get(User, f"u_{key.lower()}")
        if user is None:
            user = db.execute(select(User).where(User.name.ilike(key))).scalars().first()
        if user is None:
            raise HTTPException(401, f"unknown demo user {key!r}; create one with POST /api/v1/auth/guest")
        return user
    raise HTTPException(401, "Sign in with Supabase, or send X-Demo-User in demo mode")


def optional_user(db: Session = Depends(get_db), authorization: str | None = Header(default=None),
                  x_demo_user: str | None = Header(default=None)) -> User | None:
    try:
        return current_user(db, authorization, x_demo_user)
    except HTTPException:
        return None


def admin_user(user: User = Depends(current_user)) -> User:
    if settings.demo_mode or user.id in settings.admin_user_ids.split(","):
        return user
    raise HTTPException(403, "ops only")


def job_guard(x_job_token: str | None = Header(default=None)):
    if x_job_token != settings.job_token:
        raise HTTPException(401, "bad job token")
