"""Screen 01 (Home) in one call, plus read-only Swiggy browsing through our adapter
(the web app never calls Swiggy MCP or the ML service directly)."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.clock import clock
from app.config import settings
from app.db import get_db
from app.deps import current_user, optional_user
from app.models import Hostel, Party, User
from app.services import deals, windows
from app.services.swiggy.factory import get_swiggy

router = APIRouter(tags=["home"])


@router.get("/home")
def home(user: User | None = Depends(optional_user), db: Session = Depends(get_db)):
    """Screen 01: hostel, the three feature cards with live window countdown and deal count."""
    h = db.get(Hostel, user.hostel_id) if user and user.hostel_id else None
    ws = windows.list_for_user(db, user) if user else []
    live = deals.list_live(db, user)
    party = None
    if user:
        p = (db.query(Party).filter(Party.host_id == user.id, Party.status.notin_(["ordered", "cancelled"]))
             .order_by(Party.created_at.desc()).first())
        if p:
            party = {"id": p.id, "status": p.status, "members": len([m for m in p.members if not m.dropped])}
    open_w = next((w for w in ws if w["status"] == "open" and not w.get("deal")), None)  # the hostel pool, not a deal window
    return {
        "now": clock.now().isoformat(), "user": {"id": user.id, "name": user.name} if user else None,
        "location": {"hostel": h.name if h else None, "campus": "IIT Campus, Hauz Khas"},
        "cards": {
            "party_split": {"title": "Party Split", "subtitle": "Order with friends, pay separately", "active": party},
            "hostel_window": {"title": "Community Order", "subtitle": f"Order with your hostel. Delivery is free once the group order reaches ₹{settings.pool_target_rupees}",
                              "live": bool(open_w), "seconds_left": (open_w or {}).get("seconds_left"),
                              "window_id": (open_w or {}).get("id"), "pool": (open_w or {}).get("pool"),
                              "joined": (open_w or {}).get("joined_count", 0),
                              "next": next(({"id": w["id"], "seconds_to_open": w["seconds_to_open"]} for w in ws
                                            if w["status"] == "scheduled" and not w.get("deal")), None)},
            "flash_deals": {"title": "Late Night Flash Deals", "subtitle": "Fresh food at 50% off, every night after 9 PM", "count": len(live),
                            "until": live[0]["times"]["last_order_at"] if live else None},
        },
        "config": {"swiggy_mode": settings.swiggy_mode, "demo_mode": settings.demo_mode, "llm": settings.llm_provider},
    }


@router.get("/swiggy/restaurants")
async def swiggy_restaurants(q: str = "food", user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Swiggy MCP search_restaurants through the adapter (live, else mock)."""
    sw = await get_swiggy(db, user)
    aid = await sw.address_id(user)
    return {"restaurants": await sw.restaurants(aid, q), "source": sw.last_source}


@router.get("/swiggy/addresses")
async def swiggy_addresses(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Swiggy MCP get_addresses for the user."""
    sw = await get_swiggy(db, user)
    return {**(await sw._call("get_addresses", cache=False)), "source": sw.last_source}
