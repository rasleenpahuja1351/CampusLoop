"""Leftover Flash Deals.

Timeline for a restaurant closing at C (11 PM in the demo):
  8:00 PM        forecast leftovers (LightGBM p10/p50/p90) -> leftover_forecasts
  C - 2h         agent alert to ops: "Punjabi Dhaba: ~15 paneer rolls left, suggest 40% off"
  C - 2h         the forecast quantity is confirmed automatically (no ops step)
  C - 1h45       deal goes live, matched students alerted (max 2 alerts per user per night)

  live .. +15    groups get first access (individuals may take at most half the stock)
  C - 45 min     last order, deal closes
  C - 30 min     one rider picks up everything
Safety: only dishes made today, quantity can only go down after confirmation, discount capped at 60%.
"""
from __future__ import annotations

import logging
import math
from datetime import datetime, time, timedelta

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.clock import IST, clock, hm, closing_dt, evening_of, to_ist
from app.config import settings
from app.models import (DealAlert, DealClaim, Dish, FeedEvent, FlashDeal, FoodSaved, Hostel, LeftoverForecast,
                        OrderHistory, Restaurant, User, Window, WindowMember)
from app.money import deal_window_discount
from app.realtime import publish
from app.services import catalog, payments
from app.services.ml_client import ml
from app.services.swiggy.mock import _km

log = logging.getLogger("campusloop.deals")
LIVE_RADIUS_KM = 3.0


def _times(rest: Restaurant, date) -> dict:
    close = closing_dt(rest.closes_at, date)
    alert = close - timedelta(hours=2)
    h, m = map(int, settings.surplus_live_hhmm.split(":"))
    live = max(alert + timedelta(minutes=15), datetime.combine(date, time(h, m), IST))  # post-9 PM only
    return {"alert_at": alert, "live_at": live, "confirm_by": alert + timedelta(minutes=30),
            "group_first_until": alert + timedelta(minutes=30), "last_order_at": close - timedelta(minutes=45),
            "pickup_at": close - timedelta(minutes=30), "closes_at": close}


# ---------------------------------------------------------------- 8 PM job
def run_forecast(db: Session, date: str | None = None) -> dict:
    date = date or evening_of(clock.now()).isoformat()
    rests = db.execute(select(Restaurant).where(Restaurant.partner_flash.is_(True))).scalars().all()
    n = 0
    for r in rests:
        preds = ml.leftovers(r.id, date)
        t = _times(r, clock.today())
        tl = (t["last_order_at"] - t["live_at"]).total_seconds() / 60
        for p in preds:
            if not db.get(Dish, p["dish_id"]):
                continue
            disc = ml.discount(p["predicted_qty"], tl)["discount"]
            row = db.execute(select(LeftoverForecast).where(LeftoverForecast.dish_id == p["dish_id"],
                                                            LeftoverForecast.date == date)).scalar_one_or_none()
            if row is None:
                row = LeftoverForecast(restaurant_id=r.id, dish_id=p["dish_id"], date=date)
                db.add(row)
            row.predicted_qty, row.p10, row.p90, row.suggested_discount = p["predicted_qty"], p["p10"], p["p90"], disc
            n += 1
    db.commit()
    return {"date": date, "restaurants": len(rests), "forecasts": n}


# ------------------------------------------------------- closing - 2h alerts
def plural(name: str) -> str:
    if name.endswith((")", "s")):
        return name
    if name.endswith(("ch", "sh", "x", "potato", "tomato")):
        return name + "es"
    return name + "s"


def create_alerts(db: Session, date: str | None = None, force: bool = False, per_restaurant: int = 1) -> list[dict]:
    date = date or evening_of(clock.now()).isoformat()
    now = clock.now()
    out = []
    rows = db.execute(select(LeftoverForecast).where(LeftoverForecast.date == date,
                                                     LeftoverForecast.predicted_qty >= settings.deal_min_units)
                      .order_by(LeftoverForecast.predicted_qty.desc(), LeftoverForecast.p90.desc(),
                                LeftoverForecast.dish_id)).scalars().all()
    per_rest: dict[str, int] = {}
    for d in db.execute(select(FlashDeal).where(FlashDeal.date == date)).scalars():
        per_rest[d.restaurant_id] = per_rest.get(d.restaurant_id, 0) + 1
    for f in rows:
        rest = db.get(Restaurant, f.restaurant_id)
        t = _times(rest, clock.today())
        if not force and now < t["alert_at"]:
            continue  # alert goes out at closing minus 2 hours
        if per_rest.get(rest.id, 0) >= per_restaurant:
            continue
        exists = db.execute(select(FlashDeal).where(FlashDeal.dish_id == f.dish_id, FlashDeal.date == date)).scalar_one_or_none()
        if exists:
            continue
        dish = db.get(Dish, f.dish_id)
        disc = min(settings.surplus_discount, settings.deal_max_discount)
        price = _round_price(dish.price * (1 - disc))
        text = (f"{rest.name}: ~{f.predicted_qty} {plural(dish.name.lower())} left, "
                f"suggest {int(round(disc * 100))}% off (₹{price // 100}, was ₹{dish.price // 100})")
        deal = FlashDeal(restaurant_id=rest.id, dish_id=dish.id, date=date, qty_total=f.predicted_qty,
                         qty_left=f.predicted_qty, price=price, original_price=dish.price, discount=disc,
                         max_discount=settings.deal_max_discount, predicted_qty=f.predicted_qty, p10=f.p10, p90=f.p90,
                         alert_at=t["alert_at"], confirm_by=t["confirm_by"], live_at=t["live_at"],
                         group_first_until=t["group_first_until"], last_order_at=t["last_order_at"],
                         pickup_at=t["pickup_at"], status="suggested", alert_text=text)
        db.add(deal)
        per_rest[rest.id] = per_rest.get(rest.id, 0) + 1
        out.append(text)
    db.commit()
    if out:
        publish("ops:alerts", "suggested", {"alerts": out})
    return out


def _round_price(paise: float) -> int:
    """Whole rupees, so 50% off ₹200 is exactly ₹100 (pitch example)."""
    return max(900, int(round(paise / 100)) * 100)


def deal_view(db: Session, d: FlashDeal, user: User | None = None, score: float | None = None) -> dict:
    rest, dish = db.get(Restaurant, d.restaurant_id), db.get(Dish, d.dish_id)
    now = clock.now()
    dist = None
    if user and user.hostel_id:
        h = db.get(Hostel, user.hostel_id)
        dist = round(_km((h.lat, h.lng), (rest.lat, rest.lng)), 1)
    sold = d.qty_total - d.qty_left
    return {
        "id": d.id, "status": d.status, "restaurant": {"id": rest.id, "name": rest.name, "emoji": rest.emoji},
        "dish": {"id": dish.id, "name": dish.name, "is_veg": dish.is_veg}, "price": d.price,
        "original_price": d.original_price, "discount_pct": int(round(d.discount * 100)),
        "qty_total": d.qty_total, "qty_left": d.qty_left, "sold": sold, "predicted_qty": d.predicted_qty,
        "range": [d.p10, d.p90], "alert_text": d.alert_text, "distance_km": dist, "match_score": score,
        "made_today": d.made_today,
        "times": {k: to_ist(getattr(d, k)).isoformat() for k in ("alert_at", "confirm_by", "live_at", "group_first_until",
                                                                  "last_order_at", "pickup_at")},
        "seconds_to_last_order": max(0, int((to_ist(d.last_order_at) - now).total_seconds())),
        "group_first_access": to_ist(d.live_at) <= now < to_ist(d.group_first_until),
        "timeline": [
            {"label": "Deal went live", "at": hm(to_ist(d.live_at))},
            {"label": "Last order", "at": hm(to_ist(d.last_order_at))},
            {"label": "One rider picks up all orders", "at": hm(to_ist(d.pickup_at))},
            {"label": "Delivered before the restaurant closes",
             "at": hm(to_ist(d.pickup_at) + timedelta(minutes=20))}],
    }


# ---------------------------------------------------------------- ops panel
def confirm(db: Session, deal: FlashDeal, qty: int, by: str, max_discount: float | None = None,
            made_today: bool = True) -> FlashDeal:
    if deal.status not in ("suggested", "confirmed"):
        raise HTTPException(409, f"deal is {deal.status}")
    if not made_today:
        raise HTTPException(400, "only food made fresh today can be sold as a flash deal")
    if clock.now() > to_ist(deal.confirm_by):
        deal.status = "cancelled"
        db.commit()
        raise HTTPException(409, "too late: unconfirmed deals are cancelled at closing minus 90 minutes")
    if deal.status == "confirmed" and qty > deal.qty_total:
        raise HTTPException(400, "quantity can only go down after confirmation")
    deal.qty_total = deal.qty_left = max(1, int(qty))
    if max_discount is not None:
        deal.max_discount = min(settings.deal_max_discount, max_discount)
        if deal.discount > deal.max_discount:
            deal.discount = deal.max_discount
            deal.price = _round_price(deal.original_price * (1 - deal.discount))
    deal.status, deal.confirmed_by, deal.made_today = "confirmed", by, True
    db.commit()
    publish("ops:alerts", "confirmed", {"deal_id": deal.id})
    if clock.now() >= to_ist(deal.live_at):
        go_live(db, deal)
    return deal


def cancel(db: Session, deal: FlashDeal, reason: str = "cancelled by ops") -> FlashDeal:
    deal.status = "cancelled"
    for c in db.execute(select(DealClaim).where(DealClaim.deal_id == deal.id, DealClaim.status == "reserved")).scalars():
        c.status = "released"
    db.commit()
    publish(f"deal:{deal.id}", "cancelled", {"reason": reason})
    return deal


def update_qty(db: Session, deal: FlashDeal, qty_left: int) -> FlashDeal:
    if qty_left > deal.qty_left:
        raise HTTPException(400, "quantity can only go down after confirmation")
    deal.qty_left = qty_left
    db.commit()
    publish(f"deal:{deal.id}", "stock", {"qty_left": deal.qty_left})
    return deal


# ---------------------------------------------------------------- go live
def go_live(db: Session, deal: FlashDeal) -> dict:
    deal.status = "live"
    db.commit()
    res = match_and_alert(db, deal)
    rest = db.get(Restaurant, deal.restaurant_id)
    for z in {h.zone_id for h in db.execute(select(Hostel)).scalars() if h.zone_id}:
        db.add(FeedEvent(zone_id=z, kind="deal_live", payload={"deal_id": deal.id, "restaurant": rest.name,
                                                               "price": deal.price, "was": deal.original_price}))
    db.commit()
    publish(f"deal:{deal.id}", "live", deal_view(db, deal))
    return res


def match_and_alert(db: Session, deal: FlashDeal) -> dict:
    """Score opted-in users in range with SASRec on the deal dish; alert the top 200,
    at most 2 alerts per user per night, none to users who skipped 3 in a row."""
    rest, dish = db.get(Restaurant, deal.restaurant_id), db.get(Dish, deal.dish_id)
    hostels = {h.id: h for h in db.execute(select(Hostel)).scalars()}
    in_range = {hid for hid, h in hostels.items() if _km((h.lat, h.lng), (rest.lat, rest.lng)) <= LIVE_RADIUS_KM}
    alerted_tonight = dict(db.execute(select(DealAlert.user_id, func.count()).where(DealAlert.date == deal.date)
                                      .group_by(DealAlert.user_id)).all())
    users = db.execute(select(User).where(User.deal_alerts_opt_in.is_(True), User.is_bot.is_(False),
                                          User.skipped_deal_alerts < 3)).scalars().all()
    cands = [u for u in users if u.hostel_id in in_range and alerted_tonight.get(u.id, 0) < settings.deal_alert_cap_per_night]
    hist: dict[str, list[str]] = {}
    for uid_, did in db.execute(select(OrderHistory.user_id, OrderHistory.dish_id)
                                .where(OrderHistory.user_id.in_([u.id for u in cands]))
                                .order_by(OrderHistory.ordered_at)).all():
        hist.setdefault(uid_, []).append(did)
    payload = [{"user_id": u.id, "history": hist.get(u.id, [])[-50:], "is_veg": u.is_veg,
                "budget": u.budget_band} for u in cands]
    ranked = ml.match_deal(catalog.dish_dict(dish, deal.price, deal.id), payload, 200)
    for r in ranked:
        db.add(DealAlert(deal_id=deal.id, user_id=r["user_id"], date=deal.date, score=r["score"]))
        publish(f"user:{r['user_id']}", "deal_alert", {"deal_id": deal.id, "text": f"{dish.name} ₹{deal.price // 100} "
                f"(was ₹{deal.original_price // 100}) at {rest.name}, order by {hm(to_ist(deal.last_order_at))}"})
    deal.matched_user_ids = [r["user_id"] for r in ranked]
    db.commit()
    return {"candidates": len(cands), "alerted": len(ranked)}


# ------------------------------------------------------------------ tick
def tick(db: Session) -> dict:
    now, out = clock.now(), {"cancelled": 0, "live": 0, "closed": 0, "released": 0}
    for d in db.execute(select(FlashDeal).where(FlashDeal.status.in_(["suggested", "confirmed", "live"]))).scalars().all():
        if d.status == "suggested":  # no ops panel: the forecast quantity is confirmed automatically
            d.qty_total = d.qty_left = max(1, d.predicted_qty)
            d.status, d.confirmed_by, d.made_today = "confirmed", "auto", True
            db.commit()
        if d.status == "confirmed" and now >= to_ist(d.live_at):
            go_live(db, d)
            out["live"] += 1
        elif d.status == "live" and (now >= to_ist(d.last_order_at) or d.qty_left <= 0):
            d.status = "closed"
            db.commit()
            publish(f"deal:{d.id}", "closed", {"sold": d.qty_total - d.qty_left})
            out["closed"] += 1
    for c in db.execute(select(DealClaim).where(DealClaim.status == "reserved")).scalars().all():
        if now >= to_ist(c.reserved_until):
            deal = db.get(FlashDeal, c.deal_id)
            c.status = "released"
            if deal and deal.status == "live":
                deal.qty_left += c.qty
                publish(f"deal:{deal.id}", "stock", {"qty_left": deal.qty_left})
            out["released"] += 1
    db.commit()
    return out


# -------------------------------------------------------- browse + claim
def list_live(db: Session, user: User | None, veg: bool = False, under: int | None = None,
              within_km: float | None = None) -> list[dict]:
    now = clock.now()
    deals = [d for d in db.execute(select(FlashDeal).where(FlashDeal.status == "live")).scalars()
             if to_ist(d.live_at) <= now < to_ist(d.last_order_at)]
    scores = {}
    if user:
        scores = dict(db.execute(select(DealAlert.deal_id, DealAlert.score).where(DealAlert.user_id == user.id)).all())
    out = []
    for d in deals:
        v = deal_view(db, d, user, scores.get(d.id))
        if veg and not v["dish"]["is_veg"]:
            continue
        if user and user.is_veg and not v["dish"]["is_veg"]:
            continue
        if under and d.price > under * 100:
            continue
        if within_km and v["distance_km"] is not None and v["distance_km"] > within_km:
            continue
        out.append(v)
    out.sort(key=lambda v: (-(v["match_score"] or 0), v["distance_km"] or 0))
    return out


def _user_zone_window(db: Session, user: User, deal: FlashDeal | None = None) -> Window | None:
    h = db.get(Hostel, user.hostel_id) if user.hostel_id else None
    if not h:
        return None
    now = clock.now()
    for w in db.execute(select(Window).where(Window.zone_id == h.zone_id, Window.status == "open")).scalars():
        if to_ist(w.opens_at) <= now < to_ist(w.closes_at) and (deal is None or w.deal_id in (None, deal.id)):
            return w
    return None


def claim(db: Session, deal: FlashDeal, user: User, qty: int = 1, party_id: str | None = None,
          window_id: str | None = None, hold_minutes: int = 10) -> DealClaim:
    now = clock.now()
    if deal.status != "live" or not (to_ist(deal.live_at) <= now < to_ist(deal.last_order_at)):
        raise HTTPException(409, "deal is not live")
    if qty < 1 or qty > deal.qty_left:
        raise HTTPException(409, f"only {deal.qty_left} left")
    group = bool(party_id or window_id)
    if not group and now < to_ist(deal.group_first_until):
        reserved_by_individuals = db.execute(select(func.coalesce(func.sum(DealClaim.qty), 0)).where(
            DealClaim.deal_id == deal.id, DealClaim.party_id.is_(None), DealClaim.window_id.is_(None),
            DealClaim.status.in_(["reserved", "paid"]))).scalar()
        if reserved_by_individuals + qty > deal.qty_total // 2:
            raise HTTPException(409, f"groups get first access until {hm(to_ist(deal.group_first_until))}")
    until = to_ist(deal.group_first_until) if group and now < to_ist(deal.group_first_until) else now + timedelta(minutes=hold_minutes)
    c = DealClaim(deal_id=deal.id, user_id=user.id, party_id=party_id, window_id=window_id, qty=qty,
                  reserved_until=min(until, to_ist(deal.last_order_at)))
    deal.qty_left -= qty
    db.add(c)
    db.commit()
    publish(f"deal:{deal.id}", "stock", {"qty_left": deal.qty_left})
    return c


def deal_quote(db: Session, deal: FlashDeal, user: User, qty: int = 1) -> dict:
    """Screen 09: item total, delivery (₹10 inside a Deal Window, else ₹40), taxes, savings."""
    w = _user_zone_window(db, user, deal)
    unit = deal.price
    if w and w.deal_id == deal.id:
        disc = max(deal.discount, deal_window_discount(w.joined_count, deal.max_discount))
        unit = min(unit, _round_price(deal.original_price * (1 - disc)))
    item = unit * qty
    delivery = (w.fee_per_person if w else settings.delivery_fee * 100)
    taxes = int(math.ceil(item * settings.gst_rate / 100)) * 100 + 200
    to_pay = item + delivery + taxes
    saved = (deal.original_price - unit) * qty + (settings.delivery_fee * 100 - delivery)
    return {"deal_id": deal.id, "qty": qty, "unit_price": unit, "item_total": item, "delivery": delivery,
            "taxes_and_charges": taxes, "to_pay": to_pay, "you_save": saved,
            "window": {"id": w.id, "joined": w.joined_count} if w else None}


def checkout(db: Session, deal: FlashDeal, user: User, qty: int = 1) -> dict:
    q = deal_quote(db, deal, user, qty)
    c = claim(db, deal, user, qty, window_id=(q["window"] or {}).get("id"))
    c.amount, c.delivery_fee = q["item_total"], q["delivery"]
    order = payments.create_order(db, user.id, "deal", c.id, q["to_pay"], {"deal_id": deal.id})
    c.razorpay_order_id = order["razorpay_order_id"]
    if q["window"]:
        w = db.get(Window, q["window"]["id"])
        if not db.execute(select(WindowMember).where(WindowMember.window_id == w.id,
                                                     WindowMember.user_id == user.id)).scalar_one_or_none():
            from app.services import windows
            windows.join(db, w, user)
    db.commit()
    return {"claim_id": c.id, "quote": q, "payment": order}


def confirm_paid(db: Session, claim_id: str) -> dict:
    c = db.get(DealClaim, claim_id)
    if not c or c.status == "paid":
        return {"ok": bool(c)}
    c.status = "paid"
    c.swiggy_order_id = f"SIM-DEAL-{c.id[:8].upper()}"  # deal orders ride with the batched pickup
    deal = db.get(FlashDeal, c.deal_id)
    u = db.get(User, c.user_id)
    db.add(OrderHistory(user_id=u.id, dish_id=deal.dish_id, restaurant_id=deal.restaurant_id, price=deal.price,
                        ordered_at=clock.now(), source="campusloop"))
    db.query(DealAlert).filter(DealAlert.deal_id == deal.id, DealAlert.user_id == u.id).update({"acted": True})
    u.skipped_deal_alerts = 0
    if u.hostel_id:
        add_food_saved(db, u.hostel_id, deal.date, c.qty)
    db.commit()
    from app.services import community
    community.award(db, u, "saver")
    publish(f"deal:{deal.id}", "sold", {"qty_left": deal.qty_left, "sold": deal.qty_total - deal.qty_left})
    return {"ok": True, "order_id": c.swiggy_order_id, "pickup_at": to_ist(deal.pickup_at).isoformat()}


def add_food_saved(db: Session, hostel_id: str, date: str, dishes: int):
    row = db.execute(select(FoodSaved).where(FoodSaved.hostel_id == hostel_id, FoodSaved.date == date)).scalar_one_or_none()
    if row is None:
        row = FoodSaved(hostel_id=hostel_id, date=date, kg=0, dishes=0)
        db.add(row)
    row.dishes += dishes
    row.kg = round(row.dishes * settings.food_kg_per_deal_dish, 2)
    db.flush()
    h = db.get(Hostel, hostel_id)
    publish(f"zone:{h.zone_id}:feed", "leaderboard", {"hostel": h.name, "kg": row.kg})
