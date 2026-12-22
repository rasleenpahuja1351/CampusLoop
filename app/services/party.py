"""Party Split: plan -> choose -> invite -> join -> picks -> bill -> pay -> one order."""
from __future__ import annotations

import asyncio
import logging
import secrets
import string
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.clock import clock, to_ist
from app.config import settings
from app.models import Dish, FeedEvent, FlashDeal, Hostel, OrderHistory, Party, PartyMember, Restaurant, Suggestion, User
from app.money import shared_fees, split_bill
from app.realtime import publish
from app.services import catalog, payments
from app.services.agent.llm import LLM, LLMUnavailable
from app.services.agent.parser import Constraints, parse_request
from app.services.agent.solver import solve_group
from app.services.ml_client import ml
from app.services.swiggy.factory import get_swiggy

log = logging.getLogger("campusloop.party")
MAX_RESTAURANTS = 25


def _code(n=6) -> str:
    return "".join(secrets.choice(string.ascii_uppercase + string.digits) for _ in range(n))


def pick_budget(c: Constraints) -> int:
    """Per-person pick budget in paise. "₹200 each" is a target, not a hard wall: a pick may stretch
    10% (Rahul's ₹220 biryani in the plan's example) while the solver keeps the group inside the total."""
    return int(round(c.per_head() * settings.pick_budget_stretch)) * 100


def get_party(db: Session, party_id: str) -> Party:
    p = db.get(Party, party_id)
    if not p:
        raise HTTPException(404, "party not found")
    return p


def member_of(party: Party, user: User) -> PartyMember:
    for m in party.members:
        if m.user_id == user.id:
            return m
    raise HTTPException(403, "join the party first")


# ---------------------------------------------------------------- 1. plan
async def candidate_restaurants(db: Session, host: User, c: Constraints, address_id: str | None,
                                exclude: set[str] | None = None) -> tuple[list[dict], dict]:
    swiggy = await get_swiggy(db, host)
    aid = address_id or await swiggy.address_id(host)
    queries = [q.replace("_", " ") for q in c.cuisines] + c.dishes_wanted or [c.meal if c.meal != "late_night" else "food"]
    found: dict[str, dict] = {}
    for q in queries:
        for r in await swiggy.restaurants(aid, q):
            found.setdefault(r["swiggy_id"], r)
    if len(found) < 3:  # widen the search
        for r in await swiggy.restaurants(aid, "food"):
            found.setdefault(r["swiggy_id"], r)
    rests = sorted([r for r in found.values() if r["is_open"]], key=lambda r: -r["rating"])[:MAX_RESTAURANTS]
    menus = await asyncio.gather(*[swiggy.menu(aid, r["swiggy_id"]) for r in rests], return_exceptions=True)
    out = []
    for r, menu in zip(rests, menus):
        if isinstance(menu, Exception) or not menu:
            continue
        rest = catalog.upsert_restaurant(db, r)
        if exclude and rest.id in exclude:
            continue
        dishes = catalog.upsert_menu(db, rest, menu)
        out.append({"restaurant": rest, "raw": r, "menu": [catalog.dish_dict(d) for d in dishes]})
    db.commit()
    return out, {"address_id": aid, "source": swiggy.last_source}


def _members_for_fit(db: Session, party: Party | None, host: User, c: Constraints) -> list[dict]:
    """Known members with their history; empty slots become cold-start placeholders."""
    members = []
    users = [m.user for m in party.members if not m.dropped] if party and party.members else [host]
    for u in users:
        members.append({"user_id": u.id, "name": u.name, "history": catalog.history_ids(db, u.id),
                        "budget": c.per_head() * settings.pick_budget_stretch, "diet": catalog.user_diet(u), "hostel_id": u.hostel_id,
                        "taste": catalog.user_taste(u)})
    veg_known = sum(1 for m in members if m["diet"]["veg"])
    for i in range(len(members), c.size):
        veg = veg_known < c.veg_count
        veg_known += int(veg)
        members.append({"user_id": None, "name": "the veg friend" if veg else f"friend {i + 1}", "history": [],
                        "budget": c.per_head(),
                        "diet": {"veg": veg, "jain": False, "no_egg": c.no_egg}, "hostel_id": host.hostel_id})
    return members


async def plan(db: Session, host: User, text: str, address_id: str | None = None,
               overrides: dict | None = None, party: Party | None = None) -> Party:
    c = await parse_request(text)
    if overrides:
        c = Constraints(**{**c.model_dump(), **{k: v for k, v in overrides.items() if v is not None}})
    cands, meta = await candidate_restaurants(db, host, c, address_id)
    members = _members_for_fit(db, party, host, c)
    feasible = []
    for cand in cands:
        sol = solve_group(cand["menu"], c, [m for m in members if m["user_id"]])
        if sol["feasible"]:
            feasible.append((cand, sol))
    fit = {f["restaurant_id"]: f for f in ml.group_fit(members, [
        {"id": cand["restaurant"].id, "name": cand["restaurant"].name, "menu": cand["menu"]} for cand, _ in feasible])}

    # where the known members already like to order (from their history)
    known = [m["user_id"] for m in members if m["user_id"]]
    visits: dict[str, int] = {}
    for rid_, n in db.execute(select(OrderHistory.restaurant_id, func.count()).where(OrderHistory.user_id.in_(known))
                              .group_by(OrderHistory.restaurant_id)).all():
        visits[rid_] = n
    max_visits = max(visits.values(), default=0) or 1

    def rank(item):
        """Whole-group happiness first, then the places the group already orders from, then rating."""
        cand, sol = item
        r = cand["restaurant"]
        f = fit.get(r.id, {})
        score = 0.55 * f.get("score", 0) + 0.30 * visits.get(r.id, 0) / max_visits + 0.15 * (r.rating - 3.5) / 1.5
        if set(c.cuisines) & set(r.cuisines or []):
            score += 0.10
        if c.spicy:
            score += 0.05 * sum("spicy" in (d.get("tags") or []) for d in cand["menu"]) / max(1, len(cand["menu"]))
        return score

    top = sorted([x for x in feasible if not fit.get(x[0]["restaurant"].id, {}).get("excluded")], key=rank, reverse=True)[:3]
    cards = []
    for i, (cand, sol) in enumerate(top):
        r, f = cand["restaurant"], fit.get(cand["restaurant"].id, {})
        cards.append({
            **catalog.restaurant_dict(r), "restaurant_id": r.id, "best_match": i == 0,
            "distance_km": cand["raw"].get("distance_km"), "group_fit": round(f.get("score", 0), 3),
            "reason": sol["reason"], "detail": f"{sol['veg_dishes']} veg dishes · avg ₹{sol['avg_price']}",
            "fit_reason": f.get("reason"), "at_risk": f.get("at_risk", []), "min_total": sol["min_total"],
        })
    message = await _explain(c, cards)
    if party is None:
        party = Party(host_id=host.id, raw_request=text)
        db.add(party)
    party.raw_request = text
    party.constraints = {**c.model_dump(), "chips": c.chips()}
    party.candidates = cards
    party.address_id = meta["address_id"]
    party.status = "planning" if party.status in (None, "planning") else party.status
    party.agent_log = (party.agent_log or []) + [{"role": "agent", "text": message, "at": clock.now().isoformat(),
                                                  "source": meta["source"]}]
    db.commit()
    return party


async def _explain(c: Constraints, cards: list[dict]) -> str:
    if not cards:
        return (f"I couldn't find a place where all {c.size} of you can eat under ₹{c.per_head()} each. "
                "Try a higher budget or fewer veg-only constraints.")
    base = f"Found {len(cards)} place{'s' if len(cards) > 1 else ''} nearby where all {c.size} of you can eat within ₹{c.per_head()}."
    llm = LLM()
    if not llm.available:
        return base
    try:
        facts = [{k: card[k] for k in ("name", "reason", "detail", "fit_reason", "rating")} for card in cards]
        msg = await llm.chat([
            {"role": "system", "content": "You are CampusLoop's group ordering agent. In at most 2 short sentences, "
             "explain the restaurant options using ONLY the facts given. Never invent dishes or prices."},
            {"role": "user", "content": f"Request: {c.model_dump_json()}\nOptions: {facts}"}], max_tokens=800)  # reasoning models spend part of this thinking
        return (msg.get("content") or base).strip()
    except LLMUnavailable:
        return base


# ---------------------------------------------------------- 2. choose + invite
def choose(db: Session, party: Party, host: User, restaurant_id: str) -> Party:
    if party.host_id != host.id:
        raise HTTPException(403, "only the host can choose")
    if restaurant_id not in {c["restaurant_id"] for c in party.candidates}:
        raise HTTPException(400, "pick one of the suggested restaurants")
    party.restaurant_id = restaurant_id
    party.share_code = party.share_code or _code()
    party.status = "inviting"
    party.lock_at = clock.now() + timedelta(minutes=settings.pick_timeout_min)
    if not any(m.user_id == host.id for m in party.members):
        db.add(PartyMember(party=party, user_id=host.id, is_host=True, consent_history=True,
                           budget=pick_budget(Constraints(**_c(party))), diet=catalog.user_diet(host)))
    db.commit()
    host_m = member_of(party, host)
    compute_picks(db, party, host_m)
    publish(f"party:{party.id}", "status", {"status": party.status, "restaurant_id": restaurant_id})
    return party


def _c(party: Party) -> dict:
    return {k: v for k, v in (party.constraints or {}).items() if k in Constraints.model_fields}


def share_links(party: Party) -> dict:
    url = f"{settings.public_web_url.rstrip('/')}/j/{party.share_code}"
    rest = party.candidates and next((c for c in party.candidates if c["restaurant_id"] == party.restaurant_id), None)
    text = f"Join my CampusLoop party{(' at ' + rest['name']) if rest else ''}: {url}"
    from urllib.parse import quote
    return {"share_code": party.share_code, "url": url, "whatsapp": f"https://wa.me/?text={quote(text)}",
            "display": f"swiggy.in/loop/{party.share_code}"}


# ------------------------------------------------------------------ 3. join
async def join(db: Session, party: Party, user: User, consent_history: bool, taste: dict | None = None) -> PartyMember:
    if party.status not in ("inviting", "picking"):
        raise HTTPException(409, f"party is {party.status}")
    c = Constraints(**_c(party))
    if taste:
        for k in ("is_veg", "spice_level", "budget_band"):
            if k in taste:
                setattr(user, k, taste[k])
        user.onboarded = True
    m = next((m for m in party.members if m.user_id == user.id), None)
    if m is None:
        active = [x for x in party.members if not x.dropped]
        if len(active) >= c.size + 4:
            raise HTTPException(409, "party is full")
        m = PartyMember(party=party, user_id=user.id, budget=pick_budget(c), diet=catalog.user_diet(user))
        db.add(m)
    m.consent_history = consent_history
    user.consent_history = consent_history or user.consent_history
    db.commit()
    if consent_history:
        try:
            swiggy = await get_swiggy(db, user)
            await catalog.import_history(db, user, swiggy)
            db.commit()
        except Exception as e:  # noqa: BLE001  (never block a join on history)
            log.warning("history import failed for %s: %s", user.id, e)
            db.rollback()
    if party.status == "inviting" and len([x for x in party.members if not x.dropped]) >= 2:
        party.status = "picking"
    compute_picks(db, party, m)
    publish(f"party:{party.id}", "member_joined", {"user_id": user.id, "name": user.name,
                                                    "joined": len([x for x in party.members if not x.dropped])})
    return m


def live_deals_for(db: Session, restaurant_id: str | None) -> list[FlashDeal]:
    now = clock.now()
    q = select(FlashDeal).where(FlashDeal.status == "live")
    if restaurant_id:
        q = q.where(FlashDeal.restaurant_id == restaurant_id)
    return [d for d in db.execute(q).scalars() if to_ist(d.live_at) <= now < to_ist(d.last_order_at) and d.qty_left > 0]


def compute_picks(db: Session, party: Party, m: PartyMember) -> list[dict]:
    user = m.user or db.get(User, m.user_id)
    menu = catalog.menu_dicts(db, party.restaurant_id)
    deals = []
    for d in live_deals_for(db, party.restaurant_id):  # Party Pack rule: a deal dish can take a slot
        dish = db.get(Dish, d.dish_id)
        deals.append(catalog.dish_dict(dish, d.price, d.id))
    history = catalog.history_ids(db, user.id) if (m.consent_history or m.is_host) else []
    res = ml.picks(history, menu, m.budget / 100, catalog.user_diet(user), deals or None, user.hostel_id,
                   catalog.user_taste(user), clock.now().hour)
    m.picks = res["picks"]
    for pk in res["picks"]:
        db.add(Suggestion(user_id=user.id, context="party", context_id=party.id, dish_id=pk["dish_id"],
                          slot=pk["slot"], score=pk.get("score", 0)))
    db.commit()
    publish(f"party:{party.id}", "picks_ready", {"user_id": user.id})
    return res["picks"]


# ------------------------------------------------------------------ 4. pick
def pick(db: Session, party: Party, user: User, dish_id: str, qty: int = 1, replace: bool = True,
         deal_id: str | None = None) -> dict:
    if party.status not in ("inviting", "picking", "paying"):
        raise HTTPException(409, f"party is {party.status}")
    m = member_of(party, user)
    if m.paid:
        raise HTTPException(409, "you already paid; ask the host to reopen")
    dish = db.get(Dish, dish_id)
    if not dish or dish.restaurant_id != party.restaurant_id:
        raise HTTPException(400, "dish is not on this restaurant's menu")
    if m.diet.get("veg") and not dish.is_veg:
        raise HTTPException(400, "that dish isn't veg")
    price, deal = dish.price, None
    deal_id = deal_id or next((p.get("deal_id") for p in m.picks if p["dish_id"] == dish_id and p.get("deal_id")), None)
    if deal_id:
        deal = db.get(FlashDeal, deal_id)
        if deal and deal.status == "live" and deal.dish_id == dish_id and deal.qty_left >= qty:
            price = deal.price
        else:
            deal = None
    item = {"dish_id": dish.id, "name": dish.name, "price": price, "original_price": dish.price, "qty": max(1, qty),
            "deal_id": deal.id if deal else None, "is_veg": dish.is_veg}
    m.items = [item] if replace else [i for i in m.items if i["dish_id"] != dish_id] + [item]
    m.pick_dish_id = dish.id
    m.auto_picked = False
    for s in db.execute(select(Suggestion).where(Suggestion.user_id == user.id, Suggestion.context_id == party.id)).scalars():
        s.accepted = s.dish_id == dish_id
    db.commit()
    return recalc(db, party)


# ------------------------------------------------------------------- 5. bill
def bill(db: Session, party: Party) -> dict:
    rest = db.get(Restaurant, party.restaurant_id) if party.restaurant_id else None
    active = [m for m in party.members if not m.dropped]
    pack = party.pack or None
    food = [(m.id, sum(i["price"] * i["qty"] for i in m.items)) for m in active]
    pack_share = 0
    if pack and pack.get("reserved"):
        pack_share = pack["price"] // max(1, len(active))
        food = [(k, v + pack_share) for k, v in food]
    food_total = sum(v for _, v in food) + (pack["price"] - pack_share * len(active) if pack and pack.get("reserved") else 0)
    fees = shared_fees(food_total, (rest.delivery_fee * 100) if rest else None)
    host = next((m.id for m in active if m.is_host), None)
    split = split_bill(food, fees["total"], host)
    rows = []
    for m in active:
        s = split.get(m.id, {"food": 0, "shared": 0, "total": 0})
        rows.append({"member_id": m.id, "user_id": m.user_id, "name": m.user.name, "is_host": m.is_host,
                     "items": m.items, "food": s["food"], "shared": s["shared"], "total": s["total"],
                     "paid": m.paid, "picked": bool(m.items), "auto_picked": m.auto_picked})
    without_deal = None
    if any(i.get("deal_id") for m in active for i in m.items) or pack:
        orig = sum(i["original_price"] * i["qty"] for m in active for i in m.items) + (pack["original_price"] if pack and pack.get("reserved") else 0)
        f2 = shared_fees(orig, (rest.delivery_fee * 100) if rest else None)
        without_deal = (orig + f2["total"]) // max(1, len(active))
    return {"party_id": party.id, "restaurant": rest.name if rest else None, "rows": rows, "food_total": food_total,
            "fees": fees, "fees_each": fees["total"] // max(1, len(active)), "group_total": food_total + fees["total"],
            "paid_count": sum(r["paid"] for r in rows), "member_count": len(rows), "pack": pack,
            "each_without_deal": without_deal, "currency": "INR", "unit": "paise",
            "cart_cap_rupees": settings.cart_cap_rupees, "carts_needed": max(1, -(-food_total // (settings.cart_cap_rupees * 100)))}


def recalc(db: Session, party: Party) -> dict:
    b = bill(db, party)
    by_id = {r["member_id"]: r for r in b["rows"]}
    for m in party.members:
        r = by_id.get(m.id)
        if r:
            m.food_amount, m.shared_fee, m.total_due = r["food"], r["shared"], r["total"]
    if party.status in ("inviting", "picking") and b["rows"] and all(r["picked"] for r in b["rows"]) and len(b["rows"]) >= 2:
        party.status = "paying"
    db.commit()
    publish(f"party:{party.id}", "bill", b)
    return b


# -------------------------------------------------------------------- 6. pay
def start_payment(db: Session, party: Party, user: User) -> dict:
    m = member_of(party, user)
    if not m.items and not (party.pack and party.pack.get("reserved")):
        raise HTTPException(400, "pick a dish first")
    if m.paid:
        raise HTTPException(409, "already paid")
    recalc(db, party)
    order = payments.create_order(db, user.id, "party", m.id, m.total_due, {"party_id": party.id})
    m.razorpay_order_id = order["razorpay_order_id"]
    db.commit()
    upi = f"upi://pay?pa=campusloop@razorpay&pn=CampusLoop&am={m.total_due / 100:.2f}&cu=INR&tn=Party%20{party.id[:6]}"
    return {**order, "upi_intent": upi, "share_rupees": m.total_due / 100}


async def confirm_payment(db: Session, razorpay_order_id: str, razorpay_payment_id: str | None) -> dict:
    pay = payments.mark_paid(db, razorpay_order_id, razorpay_payment_id)
    if not pay or pay.kind != "party":
        return {"ok": bool(pay)}
    m = db.get(PartyMember, pay.ref_id)
    m.paid, m.razorpay_payment_id = True, pay.razorpay_payment_id
    db.commit()
    party = m.party
    publish(f"party:{party.id}", "paid", {"user_id": m.user_id, "name": m.user.name})
    active = [x for x in party.members if not x.dropped]
    result = {"ok": True, "all_paid": all(x.paid for x in active)}
    if result["all_paid"] and party.status != "ordered":
        result["order"] = await place_order(db, party)
    return result


# ------------------------------------------------------------------ 7. order
async def place_order(db: Session, party: Party) -> dict:
    """Builds one cart through MCP (two if over the ₹1000 cap) and confirms it.
    Simulated unless ALLOW_REAL_ORDERS is on AND the party opted in (constraints.real_order)."""
    if party.swiggy_order_ids:  # idempotent: never place twice
        return party.order_summary or {"order_ids": party.swiggy_order_ids}
    active = [m for m in party.members if not m.dropped]
    if not all(m.paid for m in active):
        raise HTTPException(409, "everyone must pay first")
    rest = db.get(Restaurant, party.restaurant_id)
    host = db.get(User, party.host_id)
    swiggy = await get_swiggy(db, host)
    aid = party.address_id or await swiggy.address_id(host)
    lines: dict[str, int] = {}
    for m in active:
        for i in m.items:
            dish = db.get(Dish, i["dish_id"])
            lines[dish.swiggy_item_id] = lines.get(dish.swiggy_item_id, 0) + i["qty"]
    if party.pack and party.pack.get("reserved"):
        for it in party.pack["items"]:
            dish = db.get(Dish, it["dish_id"])
            lines[dish.swiggy_item_id] = lines.get(dish.swiggy_item_id, 0) + it["qty"]
    price = {d.swiggy_item_id: d.price for d in db.execute(select(Dish).where(Dish.restaurant_id == rest.id)).scalars()}
    carts, cur, cur_total = [], [], 0
    cap = settings.cart_cap_rupees * 100 * 0.85  # leave room for fees inside the cap
    for sid, qty in lines.items():
        for _ in range(qty):
            if cur_total + price[sid] > cap and cur:
                carts.append(cur)
                cur, cur_total = [], 0
            cur.append(sid)
            cur_total += price[sid]
    if cur:
        carts.append(cur)
    real = bool((party.constraints or {}).get("real_order"))
    orders = []
    for cart in carts:
        items = [{"menu_item_id": sid, "quantity": cart.count(sid)} for sid in dict.fromkeys(cart)]
        await swiggy.flush_food_cart()
        await swiggy.update_food_cart(aid, rest.swiggy_id, rest.name, items)
        coupon = None
        try:
            cps = await swiggy.fetch_food_coupons(rest.swiggy_id, aid)
            ok = [c for s in cps.get("coupon_sections", []) for c in s.get("coupons", []) if c.get("applicable")]
            if ok:
                coupon = ok[0]["id"]
                await swiggy.apply_food_coupon(coupon, aid)
        except Exception as e:  # noqa: BLE001
            log.info("coupon step skipped: %s", e)
        cart_state = await swiggy.get_food_cart(aid, rest.name)
        to_pay = (cart_state.get("data") or {}).get("pricing", {}).get("to_pay")
        if to_pay and float(to_pay) > settings.cart_cap_rupees and real:
            raise HTTPException(409, "cart over the ₹1000 Builders Club cap")
        res = await swiggy.place_food_order(aid, "Cash", real=real)
        orders.append({"order_id": res.get("orderId"), "simulated": res.get("simulated", True), "coupon": coupon,
                       "to_pay": to_pay, "items": items})
    party.swiggy_order_ids = [o["order_id"] for o in orders]
    party.status = "ordered"
    party.order_summary = {"orders": orders, "placed_at": clock.now().isoformat(), "idempotency_key": party.idempotency_key}
    now = clock.now()
    for m in active:  # feed the learning loop
        for i in m.items:
            db.add(OrderHistory(user_id=m.user_id, dish_id=i["dish_id"], restaurant_id=rest.id, price=i["price"],
                                ordered_at=now, source="campusloop"))
            if i.get("deal_id"):
                deal = db.get(FlashDeal, i["deal_id"])
                if deal:
                    deal.qty_left = max(0, deal.qty_left - i["qty"])
    host_h = db.get(Hostel, host.hostel_id) if host.hostel_id else None
    db.add(FeedEvent(zone_id=host_h.zone_id if host_h else None, kind="party_order",
                     payload={"restaurant": rest.name, "people": len(active)}))
    db.commit()
    publish(f"party:{party.id}", "ordered", party.order_summary)
    return party.order_summary


async def track(db: Session, party: Party) -> dict:
    host = db.get(User, party.host_id)
    swiggy = await get_swiggy(db, host)
    out = []
    for oid in party.swiggy_order_ids or []:
        res = await swiggy._call("track_food_order", oid, cache=False)
        out.extend(res.get("orders", []))
    return {"orders": out, "poll_after_seconds": 10}


# ------------------------------------------------------- edge-case enforcement
def enforce_timeouts(db: Session, party: Party) -> dict:
    """Called by the tick job. Non-pickers get their budget pick after the lock; non-payers are
    dropped after the pay window and the shared fee is re-split."""
    now, changed = clock.now(), {"auto_picked": [], "dropped": []}
    if party.lock_at and now >= to_ist(party.lock_at) and party.status in ("inviting", "picking", "paying"):
        for m in party.members:
            if not m.dropped and not m.items and m.picks:
                bp = next((p for p in m.picks if p["slot"] == "budget"), m.picks[0])
                dish = db.get(Dish, bp["dish_id"])
                m.items = [{"dish_id": dish.id, "name": dish.name, "price": dish.price, "original_price": dish.price,
                            "qty": 1, "deal_id": None, "is_veg": dish.is_veg}]
                m.auto_picked = True
                changed["auto_picked"].append(m.user.name)
        if party.status != "paying":
            party.status = "paying"
        pay_deadline = to_ist(party.lock_at) + timedelta(minutes=settings.pay_timeout_min)
        if now >= pay_deadline:
            for m in party.members:
                if not m.paid and not m.is_host and not m.dropped:
                    m.dropped = True
                    changed["dropped"].append(m.user.name)
    if changed["auto_picked"] or changed["dropped"]:
        db.commit()
        recalc(db, party)
        publish(f"party:{party.id}", "timeouts", changed)
    return changed


def state(db: Session, party: Party, viewer: User | None = None) -> dict:
    rest = db.get(Restaurant, party.restaurant_id) if party.restaurant_id else None
    host = db.get(User, party.host_id)
    me = next((m for m in party.members if viewer and m.user_id == viewer.id), None)
    c = Constraints(**_c(party))
    return {
        "id": party.id, "status": party.status, "host": {"id": host.id, "name": host.name},
        "raw_request": party.raw_request, "constraints": party.constraints, "chips": c.chips(),
        "candidates": party.candidates, "restaurant": catalog.restaurant_dict(rest) if rest else None,
        "share": share_links(party) if party.share_code else None,
        "lock_at": to_ist(party.lock_at).isoformat() if party.lock_at else None,
        "seconds_to_lock": max(0, int((to_ist(party.lock_at) - clock.now()).total_seconds())) if party.lock_at else None,
        "members": [{"user_id": m.user_id, "name": m.user.name, "is_host": m.is_host, "dropped": m.dropped,
                     "status": "Ready" if m.items else ("Picking" if m.picks else "Joined"),
                     "items": m.items, "paid": m.paid, "joined_at": to_ist(m.joined_at).isoformat()} for m in party.members],
        "joined_count": len([m for m in party.members if not m.dropped]), "size": c.size,
        "my_picks": me.picks if me else None, "my_items": me.items if me else None,
        "my_budget": me.budget if me else None,
        "pack": party.pack, "order": party.order_summary, "agent_log": party.agent_log[-10:],
        "live_deals": [{"deal_id": d.id, "dish_id": d.dish_id, "price": d.price} for d in live_deals_for(db, party.restaurant_id)],
    }
