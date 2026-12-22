"""Ops panel (/admin) and model view (/admin/models), plus demo controls."""
from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clock import clock, evening_of
from app.config import settings
from app.db import get_db
from app.deps import admin_user
from app.models import Dish, FlashDeal, LeftoverForecast, Restaurant, Sponsorship, User, Window, Zone
from app.routers.schemas import ClockIn, ConfirmDealIn
from app.services import deals, jobs, windows
from app.services.ml_client import ml

router = APIRouter(prefix="/admin", tags=["admin & demo"], dependencies=[Depends(admin_user)])


@router.get("/deals/suggested")
def suggested(db: Session = Depends(get_db)):
    """The 9 PM alert list: "Punjabi Dhaba: ~15 paneer rolls left, suggest 40% off"."""
    rows = db.execute(select(FlashDeal).where(FlashDeal.date == evening_of(clock.now()).isoformat())
                      .order_by(FlashDeal.alert_at)).scalars().all()
    return {"deals": [deals.deal_view(db, d) for d in rows]}


def _deal(db, did) -> FlashDeal:
    d = db.get(FlashDeal, did)
    if not d:
        raise HTTPException(404, "deal not found")
    return d


@router.post("/deals/{deal_id}/confirm")
def confirm(deal_id: str, body: ConfirmDealIn, db: Session = Depends(get_db)):
    """Restaurant confirmation recorded by ops (real quantity; optional discount cap)."""
    d = deals.confirm(db, _deal(db, deal_id), body.qty, body.confirmed_by, body.max_discount, body.made_today)
    windows.open_deal_windows(db)
    return deals.deal_view(db, d)


@router.post("/deals/{deal_id}/cancel")
def cancel(deal_id: str, db: Session = Depends(get_db)):
    """Restaurant said no: cancel the deal and release reservations."""
    return deals.deal_view(db, deals.cancel(db, _deal(db, deal_id)))


@router.post("/deals/{deal_id}/quantity")
def quantity(deal_id: str, qty_left: int, db: Session = Depends(get_db)):
    """Quantity can only go down after confirmation."""
    return deals.deal_view(db, deals.update_qty(db, _deal(db, deal_id), qty_left))


@router.get("/sponsorships")
def sponsorships(db: Session = Depends(get_db)):
    """Paid spots: which restaurants are featured in which hostel zone's Community Order."""
    return {"sponsorships": [{"id": s.id, "restaurant": db.get(Restaurant, s.restaurant_id).name, "restaurant_id": s.restaurant_id,
                              "zone": db.get(Zone, s.zone_id).name, "zone_id": s.zone_id, "offer": s.offer, "active": s.active}
                             for s in db.query(Sponsorship).order_by(Sponsorship.zone_id)]}


@router.post("/sponsorships")
def add_sponsorship(restaurant_id: str, zone_id: str, offer: str = "", db: Session = Depends(get_db)):
    if not db.get(Restaurant, restaurant_id) or not db.get(Zone, zone_id):
        raise HTTPException(404, "restaurant or zone not found")
    db.add(Sponsorship(restaurant_id=restaurant_id, zone_id=zone_id, offer=offer[:120]))
    db.commit()
    return sponsorships(db)


@router.post("/sponsorships/{sponsorship_id}/toggle")
def toggle_sponsorship(sponsorship_id: int, db: Session = Depends(get_db)):
    sp = db.get(Sponsorship, sponsorship_id)
    if not sp:
        raise HTTPException(404, "sponsorship not found")
    sp.active = not sp.active
    db.commit()
    return sponsorships(db)


@router.get("/models")
def models(restaurant_id: str = "r001", db: Session = Depends(get_db)):
    """Model view for judges: forecasts with p10–p90, recommender metrics, zones, demand curve."""
    date = evening_of(clock.now()).isoformat()
    fc = db.execute(select(LeftoverForecast).where(LeftoverForecast.restaurant_id == restaurant_id,
                                                   LeftoverForecast.date == date)
                    .order_by(LeftoverForecast.predicted_qty.desc()).limit(10)).scalars().all()
    if not fc:
        live = ml.leftovers(restaurant_id, date)[:10]
    else:
        live = [{"dish_id": f.dish_id, "name": db.get(Dish, f.dish_id).name, "predicted_qty": f.predicted_qty,
                 "p10": f.p10, "p90": f.p90, "suggested_discount": f.suggested_discount} for f in fc]
    from app.models import Zone
    zones = db.execute(select(Zone)).scalars().all()
    return {"metrics": ml.metrics(), "leftover_forecast": {"restaurant_id": restaurant_id, "date": date, "dishes": live},
            "zones": [{"id": z.id, "name": z.name, "polygon": z.polygon, "pickup": [z.pickup_point_lat, z.pickup_point_lng]}
                      for z in zones],
            "window_demand": {z.id: ml.window_demand(z.id, date) for z in zones[:3]}}


@router.get("/models/picks-explained")
def picks_explained(user_id: str, restaurant_id: str = "r001", db: Session = Depends(get_db)):
    """Why Priya got veg picks and Aman got something new: history + picks with reasons."""
    from app.services import catalog
    u = db.get(User, user_id)
    if not u:
        raise HTTPException(404, "user not found")
    hist = catalog.history_ids(db, u.id)
    names = [db.get(Dish, h).name for h in hist[-10:]]
    res = ml.picks(hist, catalog.menu_dicts(db, restaurant_id), u.budget_band, catalog.user_diet(u), None, u.hostel_id,
                   catalog.user_taste(u), clock.now().hour)
    return {"user": u.name, "diet": catalog.user_diet(u), "budget": u.budget_band, "recent_orders": names, **res}


# ------------------------------------------------------------------ demo clock
@router.get("/clock")
def get_clock(db: Session = Depends(get_db)):
    """Current demo time and the next timeline events to jump to."""
    return {**clock.state(), "next_events": jobs.next_events(db)}


@router.post("/clock")
def set_clock(body: ClockIn, db: Session = Depends(get_db)):
    """Demo clock: jump to 21:00, advance 15 minutes, freeze... and run the jobs that became due."""
    if not settings.demo_mode:
        raise HTTPException(403, "demo clock is only available in demo mode")
    if body.reset:
        clock.reset()
    if body.time:
        clock.set_hhmm(body.time, freeze=body.freeze)
    if body.advance_minutes:
        clock.advance(body.advance_minutes)
    out = {"clock": clock.state()}
    if body.run_jobs:
        out["jobs"] = jobs.tick(db)
    return out


@router.post("/demo/reset")
def demo_reset():
    """Drops and reseeds the database (golden users, Punjabi Dhaba, the whole synthetic campus)."""
    if not settings.demo_mode:
        raise HTTPException(403, "demo only")
    from app.seed import reset
    clock.reset()
    return reset()


@router.post("/demo/bots")
def demo_bots(window_id: str, n: int = 5, db: Session = Depends(get_db)):
    """Seeded bots join a window so the counter and discount climb on stage."""
    w = db.get(Window, window_id)
    if not w:
        raise HTTPException(404, "window not found")
    added = windows.seed_bots(db, w, n)
    return {"added": added, "window": windows.view(db, w)}


@router.post("/demo/evening")
def demo_evening(db: Session = Depends(get_db)):
    """One tap for the 5-minute demo: 9:00 PM forecast + alerts, auto-confirm Punjabi Dhaba,
    9:15 PM deals live, open the Deal Windows and a hostel window."""
    clock.set_hhmm("21:00")
    out = {"9:00": jobs.tick(db)}
    rest = db.execute(select(Restaurant).where(Restaurant.name == "Punjabi Dhaba")).scalar_one()
    for d in db.execute(select(FlashDeal).where(FlashDeal.restaurant_id == rest.id, FlashDeal.status == "suggested")).scalars():
        deals.confirm(db, d, d.predicted_qty, "demo")
    clock.set_hhmm("21:16")
    out["9:16"] = jobs.tick(db)
    zone_w = db.execute(select(Window).where(Window.zone_id == "z1", Window.status.in_(["scheduled", "open"]))).scalars().all()
    if not any(w.deal_id is None and w.status == "open" for w in zone_w):
        now = clock.now()
        w = Window(zone_id="z1", opens_at=now - timedelta(minutes=1), closes_at=now + timedelta(minutes=settings.window_minutes),
                   status="open", source="manual", expected_joiners=11)
        db.add(w)
        db.commit()
    out["windows"] = windows.list_for_user(db, None, "h02")
    return out


@router.post("/jobs/{name}")
def run_job(name: str, db: Session = Depends(get_db)):
    """Run one job now from the ops panel (same jobs GitHub Actions triggers)."""
    from app.routers.jobs import JOBS
    if name not in JOBS:
        raise HTTPException(404, f"unknown job; one of {sorted(JOBS)}")
    return JOBS[name](db)
