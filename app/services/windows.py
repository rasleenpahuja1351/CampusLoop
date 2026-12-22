"""Hostel Community windows and Deal Windows.

* The nightly / evening job forecasts demand per zone per 20-minute slot and opens a
  window on the best slot when at least 6 joiners are expected.
* Each student orders from any restaurant with their own cart and payment; we only
  batch the delivery to the zone's pickup point.
* Fee per person drops by tier as people join (UI: 1–3 ₹40, 4–7 ₹20, 8–11 ₹10, 12+ ₹8).
  Everyone pays the final fee; earlier joiners get the difference back as credit.
* Deal Window (2 + 3): opens only if confirmed leftover stock >= 10 and zone demand >= 8;
  discount steps 30% / 40% at 10 joiners / 50% at 20, capped by the restaurant.
* 5 votes on a suggested window time opens a trial window.
"""
from __future__ import annotations

import logging
import random
from datetime import datetime, time, timedelta

import httpx
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clock import IST, clock, hm, evening_of, to_ist
from app.config import settings
from app.models import (Dish, FeedEvent, FlashDeal, Hostel, Payment, Restaurant, Sponsorship, User, Window, WindowMember, WindowOrder,
                        WindowSuggestion, Zone)
from app.money import deal_window_discount, window_fee
from app.realtime import publish
from app.services import catalog, payments
from app.services.ml_client import ml
from app.services.swiggy.mock import _km

log = logging.getLogger("campusloop.windows")
DEAL_WINDOW_MIN_STOCK = 10
DEAL_WINDOW_MIN_DEMAND = 8
TRIAL_VOTES = 5


def zone_of(db: Session, user: User) -> Zone | None:
    h = db.get(Hostel, user.hostel_id) if user.hostel_id else None
    return db.get(Zone, h.zone_id) if h and h.zone_id else None


def _slot_dt(date, slot: int) -> datetime:
    return datetime.combine(date, time(19, 0), IST) + timedelta(minutes=20 * slot)


# --------------------------------------------------------------- scheduling
def open_windows(db: Session, date=None) -> list[dict]:
    date = date or evening_of(clock.now())
    out = []
    for z in db.execute(select(Zone)).scalars():
        exists = [w for w in db.execute(select(Window).where(Window.zone_id == z.id, Window.source == "forecast")).scalars()
                  if evening_of(to_ist(w.opens_at)) == date]
        if exists:
            continue
        pred = ml.window_demand(z.id, date.isoformat())
        best = pred.get("best")
        if not best:
            continue
        opens = _slot_dt(date, best["slot"])
        w = Window(zone_id=z.id, opens_at=opens, closes_at=opens + timedelta(minutes=settings.window_minutes),
                   expected_joiners=best["expected_joiners"], base_fee=settings.delivery_fee * 100,
                   fee_per_person=window_fee(0), source="forecast")
        db.add(w)
        out.append({"zone": z.name, "slot": best["label"], "expected_joiners": best["expected_joiners"]})
    db.commit()
    return out


def open_deal_windows(db: Session) -> list[dict]:
    """Line a hostel window up with a live flash deal so one rider carries both."""
    out = []
    now = clock.now()
    for d in db.execute(select(FlashDeal).where(FlashDeal.status.in_(["confirmed", "live"]))).scalars():
        if d.qty_left < DEAL_WINDOW_MIN_STOCK:
            continue
        rest = db.get(Restaurant, d.restaurant_id)
        for z in db.execute(select(Zone)).scalars():
            if _km((z.pickup_point_lat, z.pickup_point_lng), (rest.lat, rest.lng)) > 3.0:
                continue
            if db.execute(select(Window).where(Window.zone_id == z.id, Window.deal_id == d.id)).scalar_one_or_none():
                continue
            pred = ml.window_demand(z.id, d.date)
            live, last = to_ist(d.live_at), to_ist(d.last_order_at)
            demand = sum(s["expected_joiners"] for s in pred.get("slots", [])
                         if live <= _slot_dt(datetime.fromisoformat(d.date).date(), s["slot"]) < last)
            if demand < DEAL_WINDOW_MIN_DEMAND:
                continue
            w = Window(zone_id=z.id, opens_at=max(live, now) if now > live else live, closes_at=last,
                       expected_joiners=demand, deal_id=d.id, base_fee=settings.delivery_fee * 100,
                       fee_per_person=window_fee(0), source="deal", status="open" if now >= live else "scheduled")
            db.add(w)
            out.append({"zone": z.name, "deal_id": d.id, "expected": round(demand, 1)})
    db.commit()
    return out


def tick(db: Session) -> dict:
    now, out = clock.now(), {"opened": 0, "closed": 0}
    for w in db.execute(select(Window).where(Window.status.in_(["scheduled", "open"]))).scalars().all():
        if w.status == "scheduled" and to_ist(w.opens_at) <= now < to_ist(w.closes_at):
            w.status = "open"
            out["opened"] += 1
            db.add(FeedEvent(zone_id=w.zone_id, kind="window_open", payload={"window_id": w.id,
                                                                            "closes_at": to_ist(w.closes_at).isoformat()}))
            publish(f"window:{w.id}", "open", view(db, w))
            lock_if_target_reached(db, w)  # orders placed while it was scheduled may already hit the target
        elif now >= to_ist(w.closes_at):
            close(db, w)
            out["closed"] += 1
    db.commit()
    return out


# ------------------------------------------------------------------ joining
def join(db: Session, w: Window, user: User) -> dict:
    now = clock.now()
    if w.status not in ("open", "scheduled") or now >= to_ist(w.closes_at):
        raise HTTPException(409, "window is closed")
    z = zone_of(db, user)
    if not z or z.id != w.zone_id:
        raise HTTPException(403, "this window is for another hostel zone")
    m = db.execute(select(WindowMember).where(WindowMember.window_id == w.id, WindowMember.user_id == user.id)).scalar_one_or_none()
    if m is None:
        w.joined_count += 1
        w.fee_per_person = window_fee(w.joined_count)
        m = WindowMember(window_id=w.id, user_id=user.id, fee_at_join=w.fee_per_person)
        db.add(m)
        db.add(FeedEvent(zone_id=w.zone_id, kind="window_join", payload={"name": user.name, "joined": w.joined_count}))
        db.commit()
        from app.services import community
        if (now - to_ist(w.opens_at)).total_seconds() < 300:
            community.award(db, user, "early_bird")
        if to_ist(w.opens_at).hour >= 23 or to_ist(w.opens_at).hour < 4:
            community.award(db, user, "night_owl")
        community.check_streak(db, user)
    v = view(db, w, user)
    publish(f"window:{w.id}", "joined", {"joined_count": w.joined_count, "fee_per_person": w.fee_per_person,
                                         "discount": v.get("deal", {}).get("discount") if v.get("deal") else None})
    return v


def start_now(db: Session, user: User) -> dict:
    """User A starts an order: a pool opens for everyone at the same drop point and stays open until the
    group's food total reaches the free-delivery amount (then it locks; see lock_if_target_reached)."""
    z = zone_of(db, user)
    if not z:
        raise HTTPException(400, "set your hostel first")
    tick(db)
    now = clock.now()
    live = [w for w in db.execute(select(Window).where(Window.zone_id == z.id, Window.status.in_(["open", "scheduled"]),
                                                       Window.deal_id.is_(None))).scalars()
            if to_ist(w.closes_at) > now]
    w = min(live, key=lambda x: (x.status != "open", to_ist(x.opens_at))) if live else None  # open pool first
    if w is None:
        w = Window(zone_id=z.id, opens_at=now, closes_at=now + timedelta(minutes=settings.window_minutes), status="open",
                   source="manual", fee_per_person=window_fee(0), base_fee=settings.delivery_fee * 100, expected_joiners=1)
        db.add(w)
        db.flush()
        db.add(FeedEvent(zone_id=z.id, kind="window_open", payload={"window_id": w.id, "by": user.name,
                                                                     "closes_at": to_ist(w.closes_at).isoformat()}))
        db.commit()
    return join(db, w, user)


def place_order(db: Session, w: Window, user: User, restaurant_id: str, items: list[dict],
                payment_method: str = "upi") -> dict:
    """The person's own order inside the window (any restaurant, own payment or COD)."""
    if user.dues > 0:
        raise HTTPException(402, f"Clear your pending dues of ₹{user.dues // 100} from a cancelled COD order first")
    if not db.execute(select(WindowMember).where(WindowMember.window_id == w.id, WindowMember.user_id == user.id)).scalar_one_or_none():
        join(db, w, user)
    rest = db.get(Restaurant, restaurant_id)
    if not rest:
        raise HTTPException(404, "restaurant not found")
    lines, amount = [], 0
    for it in items:
        dish = db.get(Dish, it["dish_id"])
        if not dish or dish.restaurant_id != rest.id:
            raise HTTPException(400, f"dish {it['dish_id']} is not on {rest.name}'s menu")
        price = dish.price
        if w.deal_id:
            deal = db.get(FlashDeal, w.deal_id)
            if deal and deal.dish_id == dish.id and deal.status == "live":
                disc = max(deal.discount, deal_window_discount(w.joined_count, deal.max_discount))
                price = int(round(deal.original_price * (1 - disc) / 100)) * 100
        qty = max(1, int(it.get("qty", 1)))
        lines.append({"dish_id": dish.id, "name": dish.name, "price": price, "qty": qty})
        amount += price * qty
    taxes = int(round(amount * settings.gst_rate)) + 200
    o = WindowOrder(window_id=w.id, user_id=user.id, restaurant_id=rest.id, items=lines, amount=amount,
                    delivery_fee=w.fee_per_person, deal_id=w.deal_id, cod=payment_method == "cod")
    db.add(o)
    db.flush()
    to_pay = amount + w.fee_per_person + taxes
    if o.cod:  # placed right away; paid in cash at the drop point and cannot be cancelled
        db.commit()
        placed = confirm_paid(db, o.id)
        return {"window_order_id": o.id, "items": lines, "item_total": amount, "delivery": w.fee_per_person,
                "taxes_and_charges": taxes, "to_pay": to_pay, "payment_method": "cod", "payment": None,
                "order_id": placed.get("order_id"),
                "note": "Cash on delivery. This order can't be cancelled; if you refuse it, the amount is added to your dues."}
    pay = payments.create_order(db, user.id, "window", o.id, amount + w.fee_per_person + taxes, {"window_id": w.id})
    o.razorpay_order_id = pay["razorpay_order_id"]
    db.commit()
    return {"window_order_id": o.id, "items": lines, "item_total": amount, "delivery": w.fee_per_person,
            "taxes_and_charges": taxes, "to_pay": amount + w.fee_per_person + taxes, "payment": pay,
            "note": "Flat handling fee instead of delivery. Your order goes out with the pool once the group reaches the free-delivery amount."}


def confirm_paid(db: Session, order_id: str) -> dict:
    o = db.get(WindowOrder, order_id)
    if not o or o.paid or o.cancelled:
        return {"ok": bool(o)}
    o.paid = True
    o.swiggy_order_id = f"SIM-WIN-{o.id[:8].upper()}"  # each person's own order; delivery batched by us
    from app.models import OrderHistory
    for it in o.items:
        db.add(OrderHistory(user_id=o.user_id, dish_id=it["dish_id"], restaurant_id=o.restaurant_id, price=it["price"],
                            ordered_at=clock.now(), source="campusloop"))
    if o.deal_id:
        deal = db.get(FlashDeal, o.deal_id)
        n = sum(it["qty"] for it in o.items if deal and it["dish_id"] == deal.dish_id)
        if deal and n:
            deal.qty_left = max(0, deal.qty_left - n)
            u = db.get(User, o.user_id)
            from app.services.deals import add_food_saved
            if u.hostel_id:
                add_food_saved(db, u.hostel_id, deal.date, n)
            publish(f"deal:{deal.id}", "stock", {"qty_left": deal.qty_left})
    w = db.get(Window, o.window_id)
    rest = db.get(Restaurant, o.restaurant_id)
    db.add(FeedEvent(zone_id=w.zone_id, kind="order", payload={"dish": o.items[0]["name"], "restaurant": rest.name}))
    db.commit()
    publish(f"window:{w.id}", "order", {"orders": db.query(WindowOrder).filter_by(window_id=w.id, paid=True).count()})
    locked = lock_if_target_reached(db, w)
    return {"ok": True, "order_id": o.swiggy_order_id, "pool_locked": locked}


def group_total(db: Session, w: Window) -> int:
    """Food total (paise) of the pool's placed, non-cancelled orders."""
    return sum(o.amount for o in db.execute(select(WindowOrder).where(
        WindowOrder.window_id == w.id, WindowOrder.paid.is_(True), WindowOrder.cancelled.is_(False))).scalars())


def pool_tiers() -> list[dict]:
    return [{"at": settings.pool_target_rupees * 100, "key": "free_delivery", "label": "Free delivery · group order can be placed"},
            {"at": settings.pool_dessert_rupees * 100, "key": "dessert", "label": "Free dessert for the top order"},
            {"at": settings.pool_discount_rupees * 100, "key": "discount",
             "label": f"{settings.pool_discount_pct}% off for everyone"}]


def compute_rewards(db: Session, w: Window) -> dict:
    """Restaurant-funded rewards for the tiers the group reached."""
    total = group_total(db, w)
    orders = db.execute(select(WindowOrder).where(WindowOrder.window_id == w.id, WindowOrder.paid.is_(True),
                                                  WindowOrder.cancelled.is_(False)).order_by(WindowOrder.created_at)).scalars().all()
    out = {"group_total": total, "free_delivery": total >= settings.pool_target_rupees * 100, "dessert": None, "discount": None}
    if total >= settings.pool_dessert_rupees * 100 and orders:
        by_user: dict[str, list] = {}
        for o in orders:  # per person: total spend, and when they first ordered
            t = by_user.setdefault(o.user_id, [0, o.created_at])
            t[0] += o.amount
        uid, (amt, _) = max(by_user.items(), key=lambda kv: (kv[1][0], -kv[1][1].timestamp()))  # tie: earliest order wins
        out["dessert"] = {"user_id": uid, "name": db.get(User, uid).name, "order_total": amt}
    if total >= settings.pool_discount_rupees * 100:
        pct = settings.pool_discount_pct
        out["discount"] = {"pct": pct, "savings": {o.user_id: 0 for o in orders}}
        for o in orders:
            out["discount"]["savings"][o.user_id] += o.amount * pct // 100
    return out


def lock(db: Session, w: Window) -> dict:
    """Lock the pool, apply rewards (10% back as credit), send one rider, open the next pool after the cooldown."""
    w.rewards = compute_rewards(db, w)
    for uid, saved in ((w.rewards.get("discount") or {}).get("savings") or {}).items():
        m = db.execute(select(WindowMember).where(WindowMember.window_id == w.id, WindowMember.user_id == uid)).scalar_one_or_none()
        if m:
            m.credit += saved
    close(db, w)
    opens = clock.now() + timedelta(minutes=settings.pool_cooldown_minutes)
    db.add(Window(zone_id=w.zone_id, opens_at=opens, closes_at=opens + timedelta(minutes=settings.window_minutes),
                  status="scheduled", source="manual", fee_per_person=window_fee(0), base_fee=settings.delivery_fee * 100))
    db.add(FeedEvent(zone_id=w.zone_id, kind="pool_locked", payload={"window_id": w.id, "next_opens_at": opens.isoformat()}))
    db.commit()
    return w.rewards


def lock_if_target_reached(db: Session, w: Window) -> bool:
    """Pools keep growing after free delivery; they lock on their own at the top tier."""
    if w.deal_id or w.status != "open" or group_total(db, w) < settings.pool_discount_rupees * 100:
        return False
    lock(db, w)
    return True


def place_group_order(db: Session, w: Window, user: User) -> dict:
    """Any member can send the group order once it reaches the free-delivery amount."""
    if w.deal_id or w.status != "open":
        raise HTTPException(409, "this Community Order is not open")
    if not db.execute(select(WindowMember).where(WindowMember.window_id == w.id, WindowMember.user_id == user.id)).scalar_one_or_none():
        raise HTTPException(403, "join this Community Order first")
    if group_total(db, w) < settings.pool_target_rupees * 100:
        raise HTTPException(409, f"the group order can be placed from ₹{settings.pool_target_rupees}")
    lock(db, w)
    return view(db, w, user)


def cancel_order(db: Session, order_id: str, user: User) -> dict:
    """COD can't be cancelled: cancelling or refusing anyway locks the amount into the user's dues."""
    o = db.get(WindowOrder, order_id)
    if not o or o.user_id != user.id:
        raise HTTPException(404, "order not found")
    if o.cancelled:
        return {"cancelled": True, "dues": user.dues}
    o.cancelled = True
    total = o.amount + o.delivery_fee + int(round(o.amount * settings.gst_rate)) + 200
    if o.cod and o.paid:
        user.dues += total
        db.commit()
        return {"cancelled": True, "cod": True, "dues": user.dues,
                "message": f"COD orders can't be cancelled. ₹{total // 100} is now in your dues; clear it to order again."}
    if o.paid:
        pay = db.query(Payment).filter_by(razorpay_order_id=o.razorpay_order_id).one_or_none()
        if pay:
            payments.refund(pay, pay.amount)
    db.commit()
    return {"cancelled": True, "cod": False, "dues": user.dues, "message": "Order cancelled."}


def pay_dues(db: Session, user: User) -> dict:
    if user.dues <= 0:
        return {"dues": 0, "payment": None}
    pay = payments.create_order(db, user.id, "dues", user.id, user.dues)
    db.commit()
    return {"dues": user.dues, "payment": pay}


# ------------------------------------------------------------------ closing
def close(db: Session, w: Window):
    final = window_fee(w.joined_count)
    w.fee_per_person = final
    w.status = "closed"
    for m in db.execute(select(WindowMember).where(WindowMember.window_id == w.id)).scalars():
        m.credit = max(0, m.fee_at_join - final)  # earlier joiners get the difference back
    orders = db.execute(select(WindowOrder).where(WindowOrder.window_id == w.id, WindowOrder.paid.is_(True))).scalars().all()
    w.route = plan_route(db, w, orders)
    db.commit()
    publish(f"window:{w.id}", "closed", {"final_fee": final, "orders": len(orders), "route": w.route})


def plan_route(db: Session, w: Window, orders: list[WindowOrder]) -> dict:
    """One rider: visit each restaurant (nearest-neighbour order), end at the zone pickup point.
    Uses the public OSRM server for real road distance when reachable; straight lines otherwise."""
    z = db.get(Zone, w.zone_id)
    rests = {o.restaurant_id: db.get(Restaurant, o.restaurant_id) for o in orders}
    pts = [(r.lat, r.lng, r.name) for r in rests.values()]
    if not pts:
        return {"stops": [], "km": 0}
    order, cur = [], (z.pickup_point_lat, z.pickup_point_lng)
    remaining = pts[:]
    while remaining:  # start from the farthest restaurant, end at the pickup point
        nxt = max(remaining, key=lambda p: _km(cur, p[:2])) if not order else min(remaining, key=lambda p: _km(cur, p[:2]))
        order.append(nxt)
        remaining.remove(nxt)
        cur = nxt[:2]
    stops = [{"name": n, "lat": la, "lng": ln} for la, ln, n in order] + [
        {"name": z.pickup_label or "Pickup point", "lat": z.pickup_point_lat, "lng": z.pickup_point_lng}]
    coords = ";".join(f"{s['lng']},{s['lat']}" for s in stops)
    try:
        r = httpx.get(f"https://router.project-osrm.org/route/v1/driving/{coords}",
                      params={"overview": "simplified", "geometries": "geojson"}, timeout=4)
        route = r.json()["routes"][0]
        return {"stops": stops, "km": round(route["distance"] / 1000, 2), "minutes": round(route["duration"] / 60),
                "geometry": route["geometry"], "source": "osrm"}
    except Exception:  # noqa: BLE001
        km = sum(_km((a["lat"], a["lng"]), (b["lat"], b["lng"])) for a, b in zip(stops, stops[1:]))
        return {"stops": stops, "km": round(km * 1.3, 2), "minutes": round(km * 1.3 / 18 * 60), "source": "straight_line"}


# --------------------------------------------------------------- suggestions
def suggest(db: Session, user: User, hhmm: str) -> dict:
    z = zone_of(db, user)
    if not z:
        raise HTTPException(400, "set your hostel first")
    h, m = map(int, hhmm.split(":"))
    hhmm = f"{h:02d}:{(m // 10) * 10:02d}"  # snap to 10 minutes
    s = db.execute(select(WindowSuggestion).where(WindowSuggestion.zone_id == z.id,
                                                  WindowSuggestion.time_hhmm == hhmm)).scalar_one_or_none()
    if s is None:
        s = WindowSuggestion(zone_id=z.id, time_hhmm=hhmm, created_by=user.id, votes=1, voter_ids=[user.id])
        db.add(s)
        db.commit()
        return suggestion_view(s)
    return vote(db, s, user)


def vote(db: Session, s: WindowSuggestion, user: User) -> dict:
    if user.id not in (s.voter_ids or []):
        s.voter_ids = (s.voter_ids or []) + [user.id]
        s.votes = len(s.voter_ids)
    if s.votes >= TRIAL_VOTES and not s.trial_window_id:
        h, m = map(int, s.time_hhmm.split(":"))
        now = clock.now()
        opens = datetime.combine(now.date(), time(h, m), IST)
        if opens <= now:
            opens += timedelta(days=1)
        w = Window(zone_id=s.zone_id, opens_at=opens, closes_at=opens + timedelta(minutes=settings.window_minutes),
                   source="votes", fee_per_person=window_fee(0), base_fee=settings.delivery_fee * 100,
                   expected_joiners=s.votes)
        db.add(w)
        db.flush()
        s.trial_window_id = w.id
        db.add(FeedEvent(zone_id=s.zone_id, kind="trial_window", payload={"time": s.time_hhmm, "votes": s.votes}))
    db.commit()
    publish(f"zone:{s.zone_id}:feed", "vote", suggestion_view(s))
    return suggestion_view(s)


def suggestion_view(s: WindowSuggestion) -> dict:
    t = datetime.strptime(s.time_hhmm, "%H:%M")
    return {"id": s.id, "time": s.time_hhmm, "label": hm(t), "votes": s.votes,
            "trial_window_id": s.trial_window_id, "votes_to_trial": max(0, TRIAL_VOTES - s.votes)}


# --------------------------------------------------------------------- views
def view(db: Session, w: Window, user: User | None = None) -> dict:
    now = clock.now()
    z = db.get(Zone, w.zone_id)
    members = db.execute(select(WindowMember).where(WindowMember.window_id == w.id)
                         .order_by(WindowMember.joined_at)).scalars().all()
    tiers = settings.fee_tiers
    nxt = next(((n, f) for n, f in tiers if n > w.joined_count), None)
    out = {
        "id": w.id, "zone": {"id": z.id, "name": z.name, "pickup": z.pickup_label}, "status": w.status,
        "opens_at": to_ist(w.opens_at).isoformat(), "closes_at": to_ist(w.closes_at).isoformat(),
        "label": f"{hm(to_ist(w.opens_at), False)} – {hm(to_ist(w.closes_at))}",
        "seconds_left": max(0, int((to_ist(w.closes_at) - now).total_seconds())) if w.status == "open" and w.deal_id else None,
        "seconds_to_open": max(0, int((to_ist(w.opens_at) - now).total_seconds())) if w.status == "scheduled" else None,
        "joined_count": w.joined_count, "fee_per_person": w.fee_per_person, "base_fee": w.base_fee,
        "expected_joiners": round(w.expected_joiners, 1), "source": w.source,
        "tiers": [{"from": n, "to": (tiers[i + 1][0] - 1) if i + 1 < len(tiers) else None, "fee": f * 100}
                  for i, (n, f) in enumerate(tiers)],
        "next_tier": {"more_needed": nxt[0] - w.joined_count, "fee": nxt[1] * 100} if nxt else None,
        "avatars": [db.get(User, m.user_id).name[:1] for m in members[:3]],
        "joined_by_me": bool(user and any(m.user_id == user.id for m in members)),
        "route": w.route,
    }
    if not w.deal_id:
        total = group_total(db, w)
        target = settings.pool_target_rupees * 100
        ts = pool_tiers()
        nxt_t = next((t for t in ts if t["at"] > total), None)
        out["pool"] = {"group_total": total, "target": target, "remaining": max(0, target - total),
                       "max": ts[-1]["at"], "tiers": [{**t, "reached": total >= t["at"]} for t in ts],
                       "next_tier": {**nxt_t, "more": nxt_t["at"] - total} if nxt_t else None,
                       "can_place": w.status == "open" and total >= target,
                       "locked": w.status in ("closed", "delivered"), "rewards": w.rewards,
                       "cooldown_minutes": settings.pool_cooldown_minutes}
    if w.deal_id:
        d = db.get(FlashDeal, w.deal_id)
        disc = deal_window_discount(w.joined_count, d.max_discount)
        steps = [(1, settings.surplus_discount)]
        nxt_step = next(((n, s) for n, s in steps if n > w.joined_count and s <= d.max_discount), None)
        rest = db.get(Restaurant, d.restaurant_id)
        nearby = [x for x in db.execute(select(FlashDeal).where(FlashDeal.status == "live")).scalars()]
        out["deal"] = {
            "deal_id": d.id, "discount": disc, "max_discount": d.max_discount,
            "steps": [{"joined": n, "discount": s} for n, s in steps],
            "next_step": {"more_needed": nxt_step[0] - w.joined_count, "discount": nxt_step[1]} if nxt_step else None,
            "deals": [{"deal_id": x.id, "dish": db.get(Dish, x.dish_id).name, "restaurant": db.get(Restaurant, x.restaurant_id).name,
                       "price": int(round(x.original_price * (1 - max(x.discount, deal_window_discount(w.joined_count, x.max_discount))) / 100)) * 100,
                       "original_price": x.original_price, "qty_left": x.qty_left} for x in nearby],
            "restaurant": rest.name,
        }
        from app.services import community
        out["leaderboard"] = community.leaderboard(db, d.date)[:5]
    return out


def list_for_user(db: Session, user: User | None, hostel_id: str | None = None) -> list[dict]:
    tick(db)  # shortcut: open/close pools on read since there is no background scheduler locally; fine at demo scale
    zid = None
    if hostel_id:
        h = db.get(Hostel, hostel_id)
        zid = h.zone_id if h else None
    elif user:
        z = zone_of(db, user)
        zid = z.id if z else None
    q = select(Window).where(Window.status.in_(["scheduled", "open"]))
    if zid:
        q = q.where(Window.zone_id == zid)
    ws = sorted(db.execute(q).scalars().all(), key=lambda w: to_ist(w.opens_at))
    return [view(db, w, user) for w in ws]


def seed_bots(db: Session, w: Window, n: int) -> int:
    """Demo: seeded bot students join the window so the live counter climbs on stage."""
    hostels = [h.id for h in db.execute(select(Hostel).where(Hostel.zone_id == w.zone_id)).scalars()]
    added = 0
    for i in range(n):
        bot = User(name=random.choice(["Arjun", "Kavya", "Ishaan", "Meera", "Rohan", "Ananya", "Vikram", "Diya", "Kabir",
                                       "Tara", "Neel", "Riya"]) + f" {random.randint(10, 99)}",
                   hostel_id=random.choice(hostels), is_bot=True, is_veg=random.random() < 0.4)
        db.add(bot)
        db.flush()
        join(db, w, bot)
        added += 1
    return added


def zone_menu_for_window(db: Session, w: Window) -> list[dict]:
    """Restaurants a window member can order from (any restaurant near the zone)."""
    z = db.get(Zone, w.zone_id)
    rs = db.execute(select(Restaurant)).scalars().all()
    spons = {s.restaurant_id: s.offer for s in db.execute(select(Sponsorship).where(
        Sponsorship.zone_id == z.id, Sponsorship.active.is_(True))).scalars()}
    out = [{**catalog.restaurant_dict(r), "distance_km": round(_km((z.pickup_point_lat, z.pickup_point_lng), (r.lat, r.lng)), 1),
            "sponsored": r.id in spons, "sponsor_offer": spons.get(r.id)} for r in rs]
    return sorted(out, key=lambda r: (not r["sponsored"], r["distance_km"]))  # paid spots first
