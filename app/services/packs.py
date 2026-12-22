"""Party Pack (Party Split + Flash Deals).

Only while deals are live: leftover deal dishes become a combo sized to the group,
e.g. "Party Pack for 6, ₹450 (was ₹840)". Groups reserve stock first (live .. +15 min),
and the bill splits on the discounted prices with the same rules.
"""
from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.clock import clock, to_ist
from app.models import Dish, FlashDeal, Party, Restaurant
from app.realtime import publish
from app.services import catalog, deals as deal_svc
from app.services import party as party_svc
from app.services.agent.parser import Constraints
from app.services.ml_client import ml
from app.services.swiggy.mock import _km

NEARBY_KM = 2.0


def _deals_for_party(db: Session, party: Party) -> list[FlashDeal]:
    rest = db.get(Restaurant, party.restaurant_id)
    out = []
    for d in party_svc.live_deals_for(db, None):
        r = db.get(Restaurant, d.restaurant_id)
        if d.restaurant_id == party.restaurant_id or (rest and _km((rest.lat, rest.lng), (r.lat, r.lng)) <= NEARBY_KM):
            out.append(d)
    return out


def suggest(db: Session, party: Party) -> list[dict]:
    """Agent rule: deal live + right time + matches the group's taste -> suggest a pack."""
    if not party.restaurant_id:
        return []
    c = Constraints(**party_svc._c(party))
    members = [m for m in party.members if not m.dropped]
    n = max(c.size, len(members))
    veg_needed = max(c.veg_count, sum(1 for m in members if m.diet.get("veg")))
    deals = _deals_for_party(db, party)
    if not deals:
        return []
    # taste: each member's score for each deal dish; keep dishes in someone's top 20%
    scored = []
    for d in deals:
        dish = db.get(Dish, d.dish_id)
        dd = catalog.dish_dict(dish, d.price, d.id)
        fans = 0
        for m in members:
            menu = catalog.menu_dicts(db, dish.restaurant_id)
            res = ml.picks(catalog.history_ids(db, m.user_id), menu, 10_000, m.diet, [dd], m.user.hostel_id)
            fans += any(p["slot"] == "deal" for p in res["picks"])
        scored.append((fans, d, dish))
    scored.sort(key=lambda x: (-x[0], -x[1].qty_left))
    by_rest: dict[str, list] = {}
    for fans, d, dish in scored:
        by_rest.setdefault(d.restaurant_id, []).append((fans, d, dish))
    packs = []
    for rid, items in by_rest.items():  # one cart = one restaurant
        rest = db.get(Restaurant, rid)
        veg_items = [x for x in items if x[2].is_veg]
        lines, left = [], n
        if veg_needed and veg_items:
            take = min(veg_needed, veg_items[0][1].qty_left)
            lines.append((veg_items[0][1], veg_items[0][2], take))
            left -= take
        for fans, d, dish in items:
            if left <= 0:
                break
            already = sum(q for dd, _, q in lines if dd.id == d.id)
            take = min(left, d.qty_left - already)
            if take > 0:
                lines.append((d, dish, take))
                left -= take
        if left > 0:
            continue  # not enough stock to feed everyone
        merged: dict[str, list] = {}
        for d, dish, q in lines:
            merged.setdefault(d.id, [d, dish, 0])[2] += q
        price = sum(d.price * q for d, _, q in merged.values())
        orig = sum(d.original_price * q for d, _, q in merged.values())
        packs.append({
            "restaurant_id": rid, "restaurant": rest.name, "size": n, "price": price, "original_price": orig,
            "discount_pct": int(round((1 - price / orig) * 100)),
            "title": f"Party Pack for {n}", "made_fresh_today": True,
            "items": [{"deal_id": d.id, "dish_id": dish.id, "name": dish.name, "qty": q, "unit_price": d.price,
                       "is_veg": dish.is_veg} for d, dish, q in merged.values()],
            "summary": " · ".join(f"{q} {dish.name}" for _, dish, q in merged.values()),
            "group_first_until": to_ist(min(d.group_first_until for d, _, _ in merged.values())).isoformat(),
            "each": price // n,
        })
    return packs


def reserve(db: Session, party: Party, pack_index: int = 0) -> dict:
    packs = suggest(db, party)
    if not packs:
        raise HTTPException(409, "no Party Pack available right now")
    pack = packs[min(pack_index, len(packs) - 1)]
    if pack["restaurant_id"] != party.restaurant_id:
        if party.status not in ("planning", "inviting", "picking"):
            raise HTTPException(409, "the pack is from another restaurant; switch before anyone pays")
        party.restaurant_id = pack["restaurant_id"]
        for m in party.members:
            m.items = []
    host = party.members[0].user if party.members else None
    claims = []
    for it in pack["items"]:
        deal = db.get(FlashDeal, it["deal_id"])
        c = deal_svc.claim(db, deal, host, it["qty"], party_id=party.id, hold_minutes=15)
        claims.append(c.id)
    party.pack = {**pack, "reserved": True, "claim_ids": claims, "reserved_at": clock.now().isoformat()}
    party.deal_id = pack["items"][0]["deal_id"]
    db.commit()
    b = party_svc.recalc(db, party)
    publish(f"party:{party.id}", "pack_reserved", party.pack)
    return {"pack": party.pack, "bill": b}
