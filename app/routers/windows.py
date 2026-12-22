"""Hostel Community windows, Deal Windows and the community feed (screens 06, 07, 11)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import current_user, optional_user
from app.models import User, Window, WindowSuggestion
from app.routers.schemas import SuggestWindowIn, WindowOrderIn
from app.services import catalog, community
from app.services import windows as svc

router = APIRouter(tags=["hostel windows"])


def _w(db, wid) -> Window:
    w = db.get(Window, wid)
    if not w:
        raise HTTPException(404, "window not found")
    return w


@router.get("/windows")
def list_windows(hostel_id: str | None = None, user: User | None = Depends(optional_user), db: Session = Depends(get_db)):
    """Open and upcoming windows for the user's zone."""
    return {"windows": svc.list_for_user(db, user, hostel_id)}


@router.post("/windows/start")
def start(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Starts (or joins) a 5-minute pooling window at the user's drop point."""
    return svc.start_now(db, user)


@router.post("/windows/{window_id}/place")
def place_group(window_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Send the group order (from ₹299); locks the pool, applies rewards and opens the next pool 5 minutes later."""
    return svc.place_group_order(db, _w(db, window_id), user)


@router.post("/windows/orders/{order_id}/cancel")
def cancel(order_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Prepaid: cancelled and refunded. COD: locked into dues."""
    return svc.cancel_order(db, order_id, user)


@router.post("/me/dues/pay")
def pay_dues(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Pay off dues (from refused COD orders); verify with POST /payments/verify."""
    return svc.pay_dues(db, user)


@router.get("/windows/{window_id}")
def get_window(window_id: str, user: User | None = Depends(optional_user), db: Session = Depends(get_db)):
    """Countdown, joined count, fee tiers; with a deal: discount steps and leaderboard (Deal Window)."""
    svc.tick(db)
    v = svc.view(db, _w(db, window_id), user)
    nxt = sorted([x for x in svc.list_for_user(db, user) if x["id"] != window_id],
                 key=lambda x: bool(x.get("deal")) != bool(v.get("deal")))  # same kind first: pool -> next pool
    v["next_window"] = nxt[0] if nxt else None
    sugg = db.query(WindowSuggestion).filter_by(zone_id=v["zone"]["id"]).order_by(WindowSuggestion.votes.desc()).first()
    v["top_suggestion"] = svc.suggestion_view(sugg) if sugg else None
    return v


@router.post("/windows/{window_id}/join")
def join(window_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Joins a window and returns the live fee (broadcast on window:{id})."""
    return svc.join(db, _w(db, window_id), user)


@router.get("/windows/{window_id}/restaurants")
def restaurants(window_id: str, db: Session = Depends(get_db)):
    """Any restaurant near the zone: everyone orders their own food."""
    return {"restaurants": svc.zone_menu_for_window(db, _w(db, window_id))}


@router.get("/restaurants/{restaurant_id}/menu")
def restaurant_menu(restaurant_id: str, db: Session = Depends(get_db)):
    """A restaurant's menu from our synced copy of Swiggy MCP data."""
    return {"restaurant_id": restaurant_id, "items": catalog.menu_dicts(db, restaurant_id)}


@router.post("/windows/{window_id}/order")
def order(window_id: str, body: WindowOrderIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Places the person's own order inside the window; pay with POST /payments/verify."""
    return svc.place_order(db, _w(db, window_id), user, body.restaurant_id, body.items, body.payment_method)


@router.post("/windows/suggest")
def suggest(body: SuggestWindowIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Student proposes a window time (5 votes opens a trial window)."""
    return svc.suggest(db, user, body.time)


@router.post("/windows/suggestions/{suggestion_id}/vote")
def vote(suggestion_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = db.get(WindowSuggestion, suggestion_id)
    if not s:
        raise HTTPException(404, "suggestion not found")
    return svc.vote(db, s, user)


@router.get("/feed")
def feed(zone_id: str | None = None, user: User | None = Depends(optional_user), db: Session = Depends(get_db)):
    """Popular tonight, badges, streaks, leaderboard, window-time suggestions (screen 07)."""
    if not zone_id:
        z = svc.zone_of(db, user) if user else None
        if not z:
            raise HTTPException(400, "zone_id required")
        zone_id = z.id
    return community.feed(db, zone_id, user)


@router.get("/leaderboard")
def leaderboard(date: str | None = None, db: Session = Depends(get_db)):
    """Food saved per hostel (kg), for the Deal Window."""
    return {"leaderboard": community.leaderboard(db, date)}
