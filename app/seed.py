"""Load the synthetic campus (ml/data/out) into the database.

Runs on startup when the database is empty (SEED_ON_STARTUP=true), or by hand:
    python -m app.seed            # seed if empty
    python -m app.seed --reset    # drop everything and reseed (demo reset)
"""
from __future__ import annotations

import argparse
import logging
import random
from datetime import datetime, timedelta

import pandas as pd
from sqlalchemy import func, insert, select
from sqlalchemy.orm import Session

from app.clock import IST, clock
from app.db import Base, SessionLocal, engine, init_db
from app.models import (Dish, FoodSaved, Hostel, OrderHistory, Restaurant, User, WindowSuggestion, Zone)
from app.services import community
from app.services.catalog import EMOJI
from ml.paths import DATA

log = logging.getLogger("campusloop.seed")


def ensure_data():
    if not (DATA / "orders.csv").exists():
        from ml.data.gen_data import generate
        generate(DATA)


def add_missing_catalog(db: Session) -> int:
    """Insert restaurants (and their dishes) that are in the data files but not in the database yet."""
    have = set(db.execute(select(Restaurant.swiggy_id)).scalars())
    rest = pd.read_csv(DATA / "restaurants.csv")
    rest = rest[~rest.swiggy_id.astype(str).isin(have)]
    if rest.empty:
        return 0
    dishes = pd.read_csv(DATA / "dishes.csv")
    dishes = dishes[dishes.restaurant_id.isin(rest.id)]
    for r in rest.itertuples():
        cu = r.cuisines.split("|")
        db.add(Restaurant(id=r.id, swiggy_id=str(r.swiggy_id), name=r.name, lat=r.lat, lng=r.lng, cuisine=r.cuisine,
                          cuisines=cu, rating=r.rating, eta_min=int(r.eta_min), opens_at=r.opens_at, closes_at=r.closes_at,
                          partner_flash=bool(r.partner_flash), delivery_fee=int(r.delivery_fee), emoji=EMOJI.get(cu[0], "🍽")))
    db.flush()
    db.execute(insert(Dish), [{
        "id": d.id, "restaurant_id": d.restaurant_id, "swiggy_item_id": str(d.swiggy_item_id), "name": d.name,
        "price": int(d.price) * 100, "is_veg": bool(d.is_veg), "is_jain": bool(d.is_jain), "category": d.category,
        "tags": d.tags.split("|"), "popularity": float(d.popularity), "in_stock": True} for d in dishes.itertuples()])
    return len(rest)


def seed(db: Session, max_students: int | None = None) -> dict:
    ensure_data()
    hostels = pd.read_csv(DATA / "hostels.csv")
    rest = pd.read_csv(DATA / "restaurants.csv")
    dishes = pd.read_csv(DATA / "dishes.csv")
    users = pd.read_csv(DATA / "users.csv")
    orders = pd.read_csv(DATA / "orders.csv")
    if max_students:
        keep = set(users[users.golden == 1].id) | set(users[users.golden == 0].id[:max_students])
        users = users[users.id.isin(keep)]
        orders = orders[orders.user_id.isin(keep)]

    from ml.zones.dbscan import build_zones
    z = build_zones(hostels.to_dict("records"))
    for zone in z["zones"]:
        pp = zone["pickup_point"]
        db.add(Zone(id=zone["id"], name=zone["name"], polygon=zone["polygon"], pickup_label=pp["label"],
                    pickup_point_lat=pp["lat"], pickup_point_lng=pp["lng"]))
    db.flush()
    counts = users.hostel_id.value_counts().to_dict()
    for h in hostels.itertuples():
        db.add(Hostel(id=h.id, name=h.name, campus=h.campus, lat=h.lat, lng=h.lng, zone_id=z["hostel_zone"][h.id],
                      students=int(counts.get(h.id, 0))))
    add_missing_catalog(db)
    db.execute(insert(User), [{
        "id": u.id, "name": u.name, "hostel_id": u.hostel_id, "is_veg": bool(u.is_veg), "spice_level": int(u.spice_level),
        "budget_band": int(u.budget), "fav_cuisines": [c for c in str(u.fav_cuisines).split("|") if c and c != "nan"],
        "allergens": [], "onboarded": True, "consent_history": True, "is_guest": False, "is_bot": False,
        "is_jain": False, "no_egg": False, "deal_alerts_opt_in": True, "skipped_deal_alerts": 0,
        "created_at": clock.now()} for u in users.itertuples()])
    rows = [{"user_id": o.user_id, "dish_id": o.dish_id, "restaurant_id": o.restaurant_id, "price": int(o.price) * 100,
             "ordered_at": datetime.fromisoformat(o.ordered_at).replace(tzinfo=IST), "source": "synthetic"}
            for o in orders.itertuples()]
    for i in range(0, len(rows), 5000):
        db.execute(insert(OrderHistory), rows[i:i + 5000])
    db.commit()
    community.ensure_badges(db)

    # community seed: past week's food saved and a couple of popular window-time suggestions
    rng = random.Random(7)
    today = clock.today()
    for d in range(1, 8):
        date = (today - timedelta(days=d)).isoformat()
        for h in hostels.itertuples():
            n = rng.randint(0, 10)
            if n:
                db.add(FoodSaved(hostel_id=h.id, date=date, dishes=n, kg=n * 0.25))
    students = users[users.golden == 0].id.tolist()
    for zid, hhmm, votes in (("z1", "23:30", 42), ("z1", "01:00", 17), ("z2", "23:00", 12)):
        voters = rng.sample(students, min(votes, len(students)))
        db.add(WindowSuggestion(zone_id=zid, time_hhmm=hhmm, created_by=voters[0], votes=len(voters), voter_ids=voters,
                                trial_window_id="seeded"))
    # sponsored spots: two restaurants pay to be featured in each hostel zone's Community Order
    from app.models import Sponsorship
    offers = ["Extra 15% off for this hostel tonight", "Flat ₹40 off your first Community Order"]
    rids = rest.id.tolist()
    for i, zone in enumerate(z["zones"]):
        for j, off in enumerate(offers):
            db.add(Sponsorship(restaurant_id=rids[(i * 2 + j * 7) % len(rids)], zone_id=zone["id"], offer=off))
    db.commit()
    return {"hostels": len(hostels), "zones": len(z["zones"]), "restaurants": len(rest), "dishes": len(dishes),
            "users": len(users), "orders": len(rows)}


def seed_if_empty() -> dict | None:
    init_db()
    with SessionLocal() as db:
        if db.execute(select(func.count()).select_from(Restaurant)).scalar():
            added = add_missing_catalog(db)
            db.commit()
            return {"restaurants_added": added} if added else None
        return seed(db)


def reset() -> dict:
    from app.services.swiggy import mock
    mock._CARTS.clear()
    mock._ORDERS.clear()
    Base.metadata.drop_all(engine)
    init_db()
    with SessionLocal() as db:
        return seed(db)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--reset", action="store_true")
    a = ap.parse_args()
    print(reset() if a.reset else (seed_if_empty() or "already seeded"))
