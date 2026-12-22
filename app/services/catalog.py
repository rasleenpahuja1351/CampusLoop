"""Keeps our tables in step with Swiggy MCP data and converts rows to the plain
dicts the ML engine and solver use (prices in rupees there, paise in the DB)."""
from __future__ import annotations

from dateutil import parser as dtparser
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clock import IST, clock, to_ist
from app.models import Dish, OrderHistory, Restaurant, User

EMOJI = {"north_indian": "🍛", "rolls": "🌯", "momos": "🥟", "chinese": "🍜", "south_indian": "🥞", "pizza": "🍕",
         "burgers": "🍔", "night_canteen": "🍜", "healthy": "🥗", "desserts": "🧇"}


def upsert_restaurant(db: Session, r: dict) -> Restaurant:
    row = db.execute(select(Restaurant).where(Restaurant.swiggy_id == str(r["swiggy_id"]))).scalar_one_or_none()
    if row is None:
        cu = [c.lower().replace(" ", "_") for c in r.get("cuisines", [])]
        row = Restaurant(swiggy_id=str(r["swiggy_id"]), name=r["name"], lat=r.get("lat") or 0, lng=r.get("lng") or 0,
                         cuisine=cu[0] if cu else "", cuisines=cu, rating=r.get("rating", 4.0), eta_min=r.get("eta_min", 30),
                         emoji=EMOJI.get(cu[0] if cu else "", "🍽"))
        db.add(row)
        db.flush()
    else:
        row.rating = r.get("rating", row.rating)
        row.eta_min = r.get("eta_min", row.eta_min)
    return row


def upsert_menu(db: Session, rest: Restaurant, items: list[dict]) -> list[Dish]:
    existing = {d.swiggy_item_id: d for d in db.execute(select(Dish).where(Dish.restaurant_id == rest.id)).scalars()}
    out = []
    for it in items:
        d = existing.get(str(it["swiggy_item_id"]))
        tags = list(it.get("tags") or [])
        if d is None:
            d = Dish(restaurant_id=rest.id, swiggy_item_id=str(it["swiggy_item_id"]), name=it["name"],
                     price=int(round(float(it["price"]) * 100)), is_veg=bool(it.get("is_veg")),
                     is_jain="jain" in tags, category=(it.get("category") or "").lower(), tags=tags)
            db.add(d)
            existing[d.swiggy_item_id] = d
        else:
            d.price = int(round(float(it["price"]) * 100))
            d.in_stock = bool(it.get("in_stock", True))
        out.append(d)
    db.flush()
    return out


def dish_dict(d: Dish, deal_price_paise: int | None = None, deal_id: str | None = None) -> dict:
    return {"id": d.id, "name": d.name, "price": d.price / 100, "is_veg": d.is_veg, "is_jain": d.is_jain,
            "tags": d.tags or [], "restaurant_id": d.restaurant_id, "swiggy_item_id": d.swiggy_item_id,
            "category": d.category, "popularity": d.popularity, "in_stock": d.in_stock,
            "deal_price": (deal_price_paise / 100) if deal_price_paise is not None else None, "deal_id": deal_id}


def restaurant_dict(r: Restaurant) -> dict:
    return {"id": r.id, "swiggy_id": r.swiggy_id, "name": r.name, "rating": r.rating, "eta_min": r.eta_min,
            "cuisines": r.cuisines, "closes_at": r.closes_at, "lat": r.lat, "lng": r.lng, "emoji": r.emoji,
            "partner_flash": r.partner_flash}


def menu_dicts(db: Session, restaurant_id: str) -> list[dict]:
    return [dish_dict(d) for d in db.execute(select(Dish).where(Dish.restaurant_id == restaurant_id)).scalars()]


def history_ids(db: Session, user_id: str, limit: int = 50) -> list[str]:
    rows = db.execute(select(OrderHistory.dish_id).where(OrderHistory.user_id == user_id)
                      .order_by(OrderHistory.ordered_at.desc()).limit(limit)).scalars().all()
    return list(reversed(rows))


def user_diet(u: User) -> dict:
    return {"veg": u.is_veg, "jain": u.is_jain, "no_egg": u.no_egg, "allergens": u.allergens or []}


def user_taste(u: User) -> dict:
    return {"spice_level": u.spice_level, "cuisines": u.fav_cuisines or [], "budget": u.budget_band}


async def import_history(db: Session, user: User, swiggy) -> int:
    """Pull the consenting user's past orders through MCP get_food_orders into orders_history."""
    orders = await swiggy.history()
    added = 0
    seen = {(h.dish_id, to_ist(h.ordered_at).replace(tzinfo=None) if h.ordered_at else None)
            for h in db.execute(select(OrderHistory).where(OrderHistory.user_id == user.id)).scalars()}
    for o in orders:
        rest = db.execute(select(Restaurant).where(Restaurant.swiggy_id == o["restaurant_id"])).scalar_one_or_none()
        if rest is None and o["restaurant_id"]:
            rest = upsert_restaurant(db, {"swiggy_id": o["restaurant_id"], "name": o["restaurant_name"] or "Restaurant"})
        if rest is None:
            continue
        try:
            ts = dtparser.parse(o["ordered_at"]) if o.get("ordered_at") else clock.now()
        except (ValueError, TypeError):
            ts = clock.now()
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=IST)
        for it in o["items"]:
            dish = db.execute(select(Dish).where(Dish.restaurant_id == rest.id,
                                                 Dish.swiggy_item_id == it["swiggy_item_id"])).scalar_one_or_none()
            if dish is None:
                dish = upsert_menu(db, rest, [{"swiggy_item_id": it["swiggy_item_id"], "name": it["name"],
                                               "price": it["price"], "is_veg": False}])[0]
            key = (dish.id, ts.astimezone(IST).replace(tzinfo=None))
            if key in seen:
                continue
            seen.add(key)
            db.add(OrderHistory(user_id=user.id, dish_id=dish.id, restaurant_id=rest.id, price=dish.price,
                                ordered_at=ts, source="mcp" if swiggy.last_source == "live" else "synthetic"))
            added += 1
    db.flush()
    return added


