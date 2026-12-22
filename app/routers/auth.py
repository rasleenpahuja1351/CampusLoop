from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.deps import current_user
from collections import Counter
from datetime import timedelta

from sqlalchemy import select

from app.clock import clock, to_ist
from app.models import Dish, Hostel, OrderHistory, Restaurant, User, UserSettings
from app.models import uid as new_id
from pydantic import BaseModel, Field
from app.routers.schemas import GuestIn
from app.services import catalog
from app.services.swiggy import oauth

router = APIRouter(tags=["auth"])


def user_view(db: Session, u: User) -> dict:
    h = db.get(Hostel, u.hostel_id) if u.hostel_id else None
    return {"id": u.id, "name": u.name, "hostel": {"id": h.id, "name": h.name, "zone_id": h.zone_id} if h else None,
            "diet": catalog.user_diet(u), "spice_level": u.spice_level, "budget_band": u.budget_band,
            "onboarded": u.onboarded, "swiggy_connected": bool(u.swiggy_token_enc), "consent_history": u.consent_history,
            "is_guest": u.is_guest, "order_count": len(catalog.history_ids(db, u.id, 500)),
            "dues": u.dues}


@router.post("/auth/guest")
def guest(body: GuestIn, db: Session = Depends(get_db)):
    """Judges join as guests (demo mode). Send the returned id as X-Demo-User."""
    if not settings.demo_mode:
        raise HTTPException(403, "guest login is only available in demo mode")
    u = User(name=body.name, hostel_id=body.hostel_id or "h02", is_veg=body.is_veg, is_guest=True)
    db.add(u)
    db.commit()
    return {"user": user_view(db, u), "header": {"X-Demo-User": u.id}}


@router.get("/auth/me")
def me(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The signed-in student: hostel, diet, Swiggy connection, order count."""
    return user_view(db, user)


@router.get("/me/orders")
def my_orders(limit: int = 10, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Past orders for the Account page: history rows grouped by restaurant and time, newest first."""
    rows = db.execute(select(OrderHistory, Dish.name, Restaurant.name).join(Dish, Dish.id == OrderHistory.dish_id)
                      .join(Restaurant, Restaurant.id == OrderHistory.restaurant_id)
                      .where(OrderHistory.user_id == user.id).order_by(OrderHistory.ordered_at.desc(), OrderHistory.id)).all()
    groups: dict[tuple, list] = {}
    for h, dish, rest in rows:
        key = (h.restaurant_id, h.ordered_at.replace(second=0, microsecond=0))
        if key in groups or len(groups) < limit:
            groups.setdefault(key, []).append((h, dish, rest))
    now = clock.now()
    out = []
    for (_, at), items in groups.items():
        placed = to_ist(at)
        delivered = placed + timedelta(minutes=32)
        qty = Counter(d for _, d, _ in items)
        out.append({"id": f"CL{min(h.id for h, _, _ in items):08d}", "restaurant": items[0][2], "source": items[0][0].source,
                    "placed_at": placed.isoformat(), "delivered_at": delivered.isoformat(),
                    "status": "delivered" if delivered <= now else "on_the_way",
                    "items": [{"name": n, "qty": q} for n, q in qty.items()], "total": sum(h.price for h, _, _ in items)})
    return {"orders": out, "favourites": [n for n, _ in Counter(d for _, d, _ in rows).most_common(4)]}


class SettingsIn(BaseModel):
    sms_reminders: bool


class AddressIn(BaseModel):
    label: str = Field(..., min_length=1, max_length=40)
    line: str = Field(..., min_length=3, max_length=240)
    kind: str = Field("other", pattern="^(hostel|work|other)$")


def _settings(db: Session, user: User) -> UserSettings:
    s = db.get(UserSettings, user.id)
    if not s:
        s = UserSettings(user_id=user.id, sms_reminders=True)
        db.add(s)
    if s.addresses is None:  # made-up campus addresses for the demo
        h = db.get(Hostel, user.hostel_id) if user.hostel_id else None
        campus = "IIT Campus, Hauz Khas, New Delhi 110016"
        s.addresses = [
            {"id": new_id(), "kind": "hostel", "label": "Hostel", "line": f"{h.name if h else 'Hostel'}, {campus}"},
            {"id": new_id(), "kind": "other", "label": "Library", "line": f"Central Library gate, {campus}"},
            {"id": new_id(), "kind": "work", "label": "Department", "line": f"Academic Block 2, {campus}"},
        ]
    db.commit()
    return s


@router.get("/me/settings")
def get_settings_(user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = _settings(db, user)
    return {"sms_reminders": s.sms_reminders, "addresses": s.addresses}


@router.post("/me/settings")
def set_settings(body: SettingsIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = _settings(db, user)
    s.sms_reminders = body.sms_reminders
    db.commit()
    return {"sms_reminders": s.sms_reminders, "addresses": s.addresses}


@router.post("/me/addresses")
def add_address(body: AddressIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = _settings(db, user)
    s.addresses = [*s.addresses, {"id": new_id(), **body.model_dump()}]  # new list so SQLAlchemy sees the change
    db.commit()
    return {"addresses": s.addresses}


@router.put("/me/addresses/{address_id}")
def edit_address(address_id: str, body: AddressIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = _settings(db, user)
    if not any(a["id"] == address_id for a in s.addresses):
        raise HTTPException(404, "address not found")
    s.addresses = [{"id": a["id"], **body.model_dump()} if a["id"] == address_id else a for a in s.addresses]
    db.commit()
    return {"addresses": s.addresses}


@router.delete("/me/addresses/{address_id}")
def delete_address(address_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = _settings(db, user)
    if not any(a["id"] == address_id for a in s.addresses):
        raise HTTPException(404, "address not found")
    s.addresses = [a for a in s.addresses if a["id"] != address_id]
    db.commit()
    return {"addresses": s.addresses}


@router.post("/auth/swiggy/start")
async def swiggy_start(redirect_after: str = "/", user: User = Depends(current_user), db: Session = Depends(get_db)):
    """OAuth 2.1 + PKCE with Swiggy MCP. Returns the URL to open (phone + OTP login on Swiggy)."""
    try:
        url = await oauth.start(db, user, redirect_after)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"Swiggy OAuth discovery failed: {e}. The app keeps working on mock data.") from e
    return {"authorize_url": url}


@router.get("/auth/swiggy/callback")
async def swiggy_callback(code: str, state: str, db: Session = Depends(get_db)):
    """OAuth redirect target: exchanges the code (PKCE), stores the token encrypted, returns to the web app."""
    try:
        _, after = await oauth.callback(db, code, state)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, f"Swiggy login failed: {e}") from e
    return RedirectResponse(settings.public_web_url.rstrip("/") + after + "?swiggy=connected")


@router.get("/auth/swiggy/status")
async def swiggy_status(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Whether this user has a live Swiggy MCP token, and the adapter mode."""
    tok = await oauth.access_token(db, user)
    return {"connected": bool(tok), "mode": settings.swiggy_mode, "real_orders_enabled": settings.allow_real_orders}
