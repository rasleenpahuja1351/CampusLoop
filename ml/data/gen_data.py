"""Synthetic campus data for CampusLoop.

Generates 90 days of activity for one campus so every model can train and every
screen has data. Seeded, so two runs give identical files.

Outputs (in ml/data/out/):
  hostels.csv, restaurants.csv, dishes.csv, users.csv, orders.csv,
  calendar.csv, sales.csv, today_sales.csv, deal_outcomes.csv, menus.json

Run:  python -m ml.data.gen_data
"""
from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

SEED = 42
OUT = Path(os.environ.get("CAMPUSLOOP_DATA_DIR", Path(__file__).parent / "out"))
START = date(2026, 9, 21)  # 90 days ending on the demo date
DAYS = 90
DEMO_DATE = START + timedelta(days=DAYS)  # "tonight" in the demo
N_STUDENTS = 2000

# --------------------------------------------------------------------------
# Hostels: 12 hostels around IIT Delhi (Hauz Khas). Coordinates picked by hand
# in four clusters so DBSCAN at 400 m finds a few zones plus a lone hostel.
# --------------------------------------------------------------------------
HOSTELS = [
    ("Hostel A", 28.5478, 77.1849), ("Hostel B", 28.5470, 77.1862), ("Hostel C", 28.5459, 77.1871),
    ("Hostel D", 28.5440, 77.1925), ("Hostel E", 28.5431, 77.1940), ("Hostel F", 28.5447, 77.1948),
    ("Hostel G", 28.5395, 77.1990), ("Hostel H", 28.5386, 77.2003), ("Hostel I", 28.5402, 77.2009),
    ("Hostel J", 28.5502, 77.1951), ("Hostel K", 28.5511, 77.1940),
    ("Hostel L", 28.5365, 77.2051),  # lone hostel -> its own zone
]

# --------------------------------------------------------------------------
# Dish templates per cuisine: (name, is_veg, base_price, tags)
# --------------------------------------------------------------------------
T = {
    "north_indian": [
        ("Chicken Biryani", 0, 220, ["biryani", "spicy", "rice"]), ("Mutton Biryani", 0, 280, ["biryani", "spicy", "rice"]),
        ("Veg Biryani", 1, 170, ["biryani", "rice"]), ("Paneer Butter Masala", 1, 190, ["curry", "paneer"]),
        ("Dal Makhani", 1, 160, ["curry", "dal"]), ("Butter Chicken", 0, 240, ["curry"]),
        ("Kadhai Paneer", 1, 200, ["curry", "paneer", "spicy"]), ("Chole Kulche", 1, 150, ["street", "chole"]),
        ("Veg Thali", 1, 180, ["thali"]), ("Chicken Thali", 0, 230, ["thali"]), ("Rajma Chawal", 1, 130, ["rice", "comfort"]),
        ("Aloo Paratha", 1, 90, ["paratha", "comfort"]), ("Paneer Paratha", 1, 120, ["paratha", "paneer"]),
        ("Tandoori Roti", 1, 20, ["bread", "side"]), ("Butter Naan", 1, 45, ["bread", "side"]),
        ("Chicken Tikka", 0, 230, ["tandoor", "spicy"]), ("Paneer Tikka", 1, 210, ["tandoor", "paneer", "spicy"]),
        ("Jeera Rice", 1, 110, ["rice", "jain"]), ("Mix Veg", 1, 150, ["curry", "jain"]), ("Lassi", 1, 70, ["drink"]),
        ("Gulab Jamun", 1, 60, ["dessert"]), ("Egg Curry", 0, 150, ["curry", "egg", "spicy"]),
    ],
    "rolls": [
        ("Paneer Kathi Roll", 1, 140, ["roll", "paneer"]), ("Paneer Tikka Wrap", 1, 160, ["roll", "paneer", "spicy"]),
        ("Chicken Kathi Roll", 0, 150, ["roll"]), ("Egg Roll", 0, 90, ["roll", "egg"]), ("Double Egg Chicken Roll", 0, 180, ["roll", "egg"]),
        ("Aloo Tikki Roll", 1, 90, ["roll", "jain"]), ("Mushroom Roll", 1, 130, ["roll"]), ("Mutton Seekh Roll", 0, 200, ["roll", "spicy"]),
        ("Veg Seekh Roll", 1, 120, ["roll"]), ("Chilli Paneer Roll", 1, 150, ["roll", "paneer", "spicy", "chinese"]),
        ("Masala Fries", 1, 80, ["side", "snack"]), ("Cold Coffee", 1, 90, ["drink", "coffee"]), ("Coke", 1, 40, ["drink"]),
    ],
    "momos": [
        ("Veg Momos (8 pcs)", 1, 110, ["momos", "steamed"]), ("Chicken Momos (8 pcs)", 0, 140, ["momos", "steamed"]),
        ("Paneer Momos (8 pcs)", 1, 130, ["momos", "paneer"]), ("Fried Veg Momos", 1, 120, ["momos", "fried"]),
        ("Tandoori Momos", 0, 170, ["momos", "tandoor", "spicy"]), ("Kurkure Momos", 1, 140, ["momos", "fried"]),
        ("Veg Thukpa", 1, 130, ["soup", "noodles"]), ("Chicken Thukpa", 0, 160, ["soup", "noodles"]),
        ("Chilli Momos", 1, 150, ["momos", "spicy", "chinese"]), ("Hot Lemon Tea", 1, 40, ["drink"]),
    ],
    "chinese": [
        ("Veg Hakka Noodles", 1, 130, ["noodles", "chinese"]), ("Chicken Hakka Noodles", 0, 160, ["noodles", "chinese"]),
        ("Veg Fried Rice", 1, 130, ["rice", "chinese"]), ("Chicken Fried Rice", 0, 160, ["rice", "chinese"]),
        ("Chilli Paneer", 1, 190, ["paneer", "spicy", "chinese"]), ("Chilli Chicken", 0, 210, ["spicy", "chinese"]),
        ("Veg Manchurian", 1, 160, ["chinese"]), ("Schezwan Noodles", 1, 150, ["noodles", "spicy", "chinese"]),
        ("Spring Rolls", 1, 120, ["snack", "chinese"]), ("Honey Chilli Potato", 1, 150, ["snack", "chinese"]),
        ("Hot and Sour Soup", 1, 100, ["soup", "chinese", "spicy"]),
    ],
    "south_indian": [
        ("Masala Dosa", 1, 110, ["dosa", "jain"]), ("Plain Dosa", 1, 80, ["dosa", "jain"]), ("Mysore Masala Dosa", 1, 130, ["dosa", "spicy"]),
        ("Idli Sambar", 1, 70, ["idli", "comfort"]), ("Medu Vada", 1, 70, ["vada"]), ("Uttapam", 1, 110, ["dosa"]),
        ("Paneer Dosa", 1, 150, ["dosa", "paneer"]), ("Filter Coffee", 1, 50, ["drink", "coffee"]), ("Curd Rice", 1, 100, ["rice", "comfort", "jain"]),
        ("Chicken Chettinad", 0, 230, ["curry", "spicy"]), ("Egg Dosa", 0, 120, ["dosa", "egg"]),
    ],
    "pizza": [
        ("Margherita Pizza", 1, 199, ["pizza", "cheese"]), ("Farmhouse Pizza", 1, 279, ["pizza", "cheese"]),
        ("Paneer Tikka Pizza", 1, 299, ["pizza", "paneer", "spicy"]), ("Chicken Pepperoni Pizza", 0, 329, ["pizza"]),
        ("Garlic Bread", 1, 119, ["bread", "cheese", "snack"]), ("Cheese Burst Pizza", 1, 349, ["pizza", "cheese"]),
        ("Pasta Arrabbiata", 1, 199, ["pasta", "spicy"]), ("White Sauce Pasta", 1, 209, ["pasta", "cheese"]),
        ("Choco Lava Cake", 1, 99, ["dessert"]), ("Peri Peri Fries", 1, 99, ["side", "spicy"]),
    ],
    "burgers": [
        ("Aloo Tikki Burger", 1, 79, ["burger"]), ("Veg Cheese Burger", 1, 129, ["burger", "cheese"]),
        ("Chicken Burger", 0, 159, ["burger"]), ("Crispy Chicken Burger", 0, 179, ["burger", "fried"]),
        ("Paneer Burger", 1, 149, ["burger", "paneer"]), ("French Fries", 1, 89, ["side"]),
        ("Chicken Nuggets", 0, 139, ["snack", "fried"]), ("Oreo Shake", 1, 129, ["drink", "dessert"]),
        ("Cold Coffee Brew", 1, 119, ["drink", "coffee"]), ("Choco Brownie", 1, 120, ["dessert"]),
    ],
    "night_canteen": [
        ("Masala Maggi Bowl", 1, 70, ["maggi", "comfort", "late_night"]), ("Cheese Maggi", 1, 90, ["maggi", "cheese", "late_night"]),
        ("Egg Maggi", 0, 90, ["maggi", "egg", "late_night"]), ("Bread Omelette", 0, 60, ["egg", "late_night"]),
        ("Veg Sandwich", 1, 70, ["sandwich", "jain"]), ("Grilled Cheese Sandwich", 1, 100, ["sandwich", "cheese"]),
        ("Paneer Sandwich", 1, 110, ["sandwich", "paneer"]), ("Chai", 1, 20, ["drink"]), ("Cold Coffee", 1, 70, ["drink", "coffee"]),
        ("Samosa (2 pcs)", 1, 40, ["snack"]), ("Pav Bhaji", 1, 110, ["street", "spicy"]),
    ],
    "healthy": [
        ("Quinoa Salad Bowl", 1, 220, ["salad", "healthy", "jain"]), ("Grilled Chicken Bowl", 0, 260, ["healthy"]),
        ("Paneer Protein Bowl", 1, 240, ["healthy", "paneer"]), ("Fruit Bowl", 1, 130, ["healthy", "dessert", "jain"]),
        ("Smoothie", 1, 140, ["drink", "healthy"]), ("Sprouts Chaat", 1, 110, ["healthy", "street"]),
        ("Egg White Wrap", 0, 180, ["healthy", "egg", "roll"]), ("Hummus Platter", 1, 200, ["healthy"]),
    ],
}

# 30 restaurants: (name, cuisine mix, closes_at "HH:MM", rating, partner_flash)
RESTAURANTS = [
    ("Punjabi Dhaba", ["north_indian", "rolls"], "23:00", 4.4, True),
    ("Momo Nation", ["momos", "chinese"], "23:00", 4.2, True),
    ("Roll Junction", ["rolls", "chinese"], "23:30", 4.3, True),
    ("Night Canteen", ["night_canteen"], "02:00", 4.1, False),
    ("Brew Bros", ["burgers", "night_canteen"], "00:00", 4.0, True),
    ("Biryani House", ["north_indian"], "23:30", 4.3, True),
    ("Dosa Corner", ["south_indian"], "22:30", 4.2, True),
    ("Pizza Point", ["pizza"], "00:30", 4.0, True),
    ("Burger Bay", ["burgers"], "00:00", 3.9, False),
    ("Wok Express", ["chinese"], "23:00", 4.1, True),
    ("Green Bowl", ["healthy"], "22:30", 4.4, True),
    ("Sharma Ji Ki Rasoi", ["north_indian", "south_indian"], "23:00", 4.0, True),
    ("Tibetan Kitchen", ["momos"], "22:30", 4.5, True),
    ("Kathi Club", ["rolls"], "00:00", 4.1, True),
    ("Hauz Khas Cafe", ["pizza", "burgers"], "01:00", 4.2, False),
    ("Chaat Street", ["night_canteen", "north_indian"], "22:30", 4.0, True),
    ("Madras Cafe", ["south_indian"], "22:30", 4.3, True),
    ("Dragon Bowl", ["chinese", "momos"], "23:30", 3.9, True),
    ("Tandoor Tales", ["north_indian"], "23:00", 4.2, True),
    ("Slice of Italy", ["pizza"], "23:30", 4.1, True),
    ("Campus Bites", ["night_canteen", "burgers"], "01:30", 3.8, False),
    ("Paratha Junction", ["north_indian"], "23:00", 4.0, True),
    ("Fit Fuel", ["healthy"], "22:00", 4.3, True),
    ("Spice Route", ["north_indian", "chinese"], "23:30", 4.1, True),
    ("Maggi Point", ["night_canteen"], "03:00", 4.0, False),
    ("Wrap It Up", ["rolls", "healthy"], "23:00", 4.2, True),
    ("Udupi Express", ["south_indian"], "22:30", 4.1, True),
    ("Burger Singh", ["burgers"], "00:30", 4.0, True),
    ("Chowman", ["chinese"], "23:00", 4.2, True),
    ("Amritsari Kulcha Co", ["north_indian"], "23:00", 4.4, True),
]

# A dessert cafe added after everything else is generated, so the random history above stays identical.
# (name, base_price, tags); everything is eggless, so vegetarians can order it too.
DESSERT_CAFE = ("The Eggless Oven", "00:30", 4.3)
DESSERTS = [
    ("Belgian Waffle", 129, ["waffle", "dessert"]), ("Chocolate Waffle", 159, ["waffle", "dessert"]),
    ("Strawberry Cream Waffle", 169, ["waffle", "dessert"]), ("Tiramisu Jar", 169, ["tiramisu", "dessert", "coffee"]),
    ("Chocolate Truffle Cake", 139, ["cake", "dessert"]), ("Red Velvet Cake", 149, ["cake", "dessert"]),
    ("Blueberry Cheesecake", 179, ["cheesecake", "dessert"]), ("Chocolate Mousse", 119, ["mousse", "dessert"]),
    ("Banana Pancakes", 139, ["pancake", "dessert"]), ("Greek Yogurt Parfait", 129, ["parfait", "dessert", "healthy"]),
]

GOLDEN_USERS = {
    # name: (is_veg, hostel, budget, spice, favourite dish names in order of habit)
    "Rahul": (0, "Hostel B", 240, 2, ["Chicken Biryani", "Chicken Kathi Roll", "Chicken Tikka", "Chicken Biryani", "Butter Chicken"]),
    "Priya": (1, "Hostel B", 200, 1, ["Paneer Kathi Roll", "Paneer Kathi Roll", "Veg Momos (8 pcs)", "Paneer Kathi Roll", "Paneer Tikka Wrap"]),
    "Aman": (1, "Hostel C", 200, 2, ["Veg Thali", "Dal Makhani", "Veg Thali", "Kadhai Paneer", "Masala Dosa"]),
    "Sneha": (1, "Hostel A", 160, 0, ["Veg Momos (8 pcs)", "Veg Momos (8 pcs)", "Veg Thukpa", "Masala Maggi Bowl", "Veg Momos (8 pcs)"]),
}


def _haversine_km(a, b):
    lat1, lng1, lat2, lng2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    d = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(d))


@dataclass
class World:
    hostels: pd.DataFrame
    restaurants: pd.DataFrame
    dishes: pd.DataFrame
    users: pd.DataFrame
    orders: pd.DataFrame
    calendar: pd.DataFrame
    sales: pd.DataFrame
    today_sales: pd.DataFrame
    deal_outcomes: pd.DataFrame


def build_calendar(rng) -> pd.DataFrame:
    rows = []
    exam_weeks = [(START + timedelta(days=30), 7), (START + timedelta(days=75), 10)]
    fests = [START + timedelta(days=d) for d in (12, 47, 68)]
    holidays = [START + timedelta(days=d) for d in (18, 39, 40, 61)]
    for i in range(DAYS + 1):
        d = START + timedelta(days=i)
        exam = any(s <= d < s + timedelta(days=n) for s, n in exam_weeks)
        rows.append({
            "date": d.isoformat(), "dow": d.weekday(),
            "exam": int(exam), "event": int(d in fests), "holiday": int(d in holidays),
            "rain": int(rng.random() < 0.15), "temp_c": round(float(28 - i * 0.12 + rng.normal(0, 2)), 1),
        })
    cal = pd.DataFrame(rows)
    # Demo night: a normal weeknight, no rain, so the golden forecast looks sane.
    cal.loc[cal.date == DEMO_DATE.isoformat(), ["exam", "event", "holiday", "rain"]] = 0
    return cal


def build_restaurants_and_dishes(rng):
    center = (28.5450, 77.1920)
    rest_rows, dish_rows = [], []
    for r_idx, (name, cuisines, closes, rating, partner) in enumerate(RESTAURANTS):
        # place within ~3 km of campus centre
        ang, dist = rng.uniform(0, 2 * math.pi), rng.uniform(0.4, 2.8)
        lat = center[0] + (dist / 111.0) * math.cos(ang)
        lng = center[1] + (dist / (111.0 * math.cos(math.radians(center[0])))) * math.sin(ang)
        rid = f"r{r_idx + 1:03d}"
        if name == "Punjabi Dhaba":
            lat, lng = 28.5528, 77.1985  # ~1.2 km from Hostel B, matches the UI
        if name == "Momo Nation":
            lat, lng = 28.5512, 77.1880
        rest_rows.append({
            "id": rid, "swiggy_id": str(400000 + r_idx * 137), "name": name, "lat": round(lat, 6), "lng": round(lng, 6),
            "cuisine": cuisines[0], "cuisines": "|".join(cuisines), "rating": rating,
            "opens_at": "11:00", "closes_at": closes, "partner_flash": partner,
            "delivery_fee": 40, "packaging_fee": 20, "eta_min": int(rng.integers(18, 38)),
        })
        templates = [t + (c,) for c in cuisines for t in T[c]]
        # ~30 dishes per restaurant: all templates, plus house variants to fill up
        chosen = list(templates)
        k = 0
        mains = [t for t in templates if not set(t[3]) & {"drink", "side", "bread", "dessert"}]
        while len(chosen) < 30 and k < 2 * len(mains):  # fill with realistic variants: combos and minis
            base = mains[k % len(mains)]
            if k < len(mains):
                chosen.append((f"{base[0]} Combo", base[1], base[2] + 40, base[3], base[4]))
            else:
                chosen.append((f"Mini {base[0]}", base[1], int(base[2] * 0.7), base[3], base[4]))
            k += 1
        seen = set()
        for j, (dname, veg, price, tags, cuisine) in enumerate(chosen[:30]):
            if dname in seen:
                continue
            seen.add(dname)
            p = int(round(price * rng.uniform(0.9, 1.15) / 5) * 5)
            if name == "Punjabi Dhaba" and dname in ("Paneer Kathi Roll", "Chicken Biryani", "Veg Thali"):
                p = {"Paneer Kathi Roll": 140, "Chicken Biryani": 220, "Veg Thali": 180}[dname]
            if name in ("Momo Nation",) and dname == "Veg Momos (8 pcs)":
                p = 110
            jain = int("jain" in tags)
            dish_rows.append({
                "id": f"{rid}_d{j:02d}", "restaurant_id": rid, "swiggy_item_id": str(9000000 + r_idx * 100 + j),
                "name": dname, "price": p, "is_veg": veg, "is_jain": jain, "cuisine": cuisine,
                "category": tags[0], "tags": "|".join(sorted(set(tags + [cuisine]))),
                "spicy": int("spicy" in tags), "popularity": float(rng.lognormal(0, 0.6)),
            })
    return pd.DataFrame(rest_rows), pd.DataFrame(dish_rows)


def add_dessert_cafe(restaurants: pd.DataFrame, dishes: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    name, closes, rating = DESSERT_CAFE
    n = len(restaurants)
    rid = f"r{n + 1:03d}"
    rest = {"id": rid, "swiggy_id": str(400000 + n * 137), "name": name, "lat": 28.5462, "lng": 77.1935,
            "cuisine": "desserts", "cuisines": "desserts", "rating": rating, "opens_at": "11:00", "closes_at": closes,
            "partner_flash": False, "delivery_fee": 40, "packaging_fee": 20, "eta_min": 22}
    rows = [{"id": f"{rid}_d{j:02d}", "restaurant_id": rid, "swiggy_item_id": str(9000000 + n * 100 + j), "name": d,
             "price": p, "is_veg": 1, "is_jain": 0, "cuisine": "desserts", "category": tags[0],
             "tags": "|".join(sorted(set(tags + ["desserts"]))), "spicy": 0, "popularity": 1.0}
            for j, (d, p, tags) in enumerate(DESSERTS)]
    return (pd.concat([restaurants, pd.DataFrame([rest])], ignore_index=True),
            pd.concat([dishes, pd.DataFrame(rows)], ignore_index=True))


def build_menus(restaurants: pd.DataFrame, dishes: pd.DataFrame) -> dict:
    """Swiggy-MCP-shaped menus for the mock client (same shape as get_restaurant_menu)."""
    menus = {}
    for r in restaurants.itertuples():
        items = dishes[dishes.restaurant_id == r.id]
        cats = []
        for cat, g in items.groupby("category"):
            cats.append({"name": cat.replace("_", " ").title(), "items": [
                {"id": it.swiggy_item_id, "name": it.name, "price": int(it.price), "isVeg": bool(it.is_veg),
                 "inStock": True, "tags": it.tags.split("|"), "variants": [], "addons": []}
                for it in g.itertuples()]})
        menus[r.swiggy_id] = {"restaurantId": r.swiggy_id, "name": r.name, "categories": cats, "hasMore": False, "page": 1}
    return menus


def build_users(rng, hostels: pd.DataFrame) -> pd.DataFrame:
    cuisines = list(T.keys())
    rows = []
    for name, (veg, hostel, budget, spice, _) in GOLDEN_USERS.items():
        rows.append({"id": f"u_{name.lower()}", "name": name, "hostel_id": hostels.set_index("name").loc[hostel, "id"],
                     "is_veg": veg, "budget": budget, "spice_level": spice, "fav_cuisines": "", "freq": 1.0, "golden": 1})
    for i in range(N_STUDENTS - len(GOLDEN_USERS)):
        veg = int(rng.random() < 0.4)
        band = rng.choice([150, 220, 320], p=[0.4, 0.45, 0.15])
        favs = rng.choice(cuisines, size=int(rng.integers(2, 4)), replace=False)
        rows.append({
            "id": f"u{i:05d}", "name": f"Student {i}", "hostel_id": hostels.id.iloc[int(rng.integers(0, len(hostels)))],
            "is_veg": veg, "budget": int(band), "spice_level": int(rng.integers(0, 3)),
            "fav_cuisines": "|".join(favs), "freq": float(rng.gamma(2.0, 0.5)), "golden": 0,
        })
    return pd.DataFrame(rows)


def build_orders(rng, users, dishes, restaurants, cal) -> pd.DataFrame:
    """Orders with real sequence signal: habit (repeat), cuisine affinity, exploration."""
    dishes = dishes.copy()
    by_cuisine = {c: g for c, g in dishes.groupby("cuisine")}
    rows = []
    dates = pd.to_datetime(cal.date[:-1]).dt.date.tolist()  # history excludes demo day
    # hour distribution: lunch, dinner and a late-night bump
    hours = np.array([12, 13, 14, 19, 20, 21, 22, 23, 0, 1])
    hp = np.array([0.08, 0.08, 0.04, 0.10, 0.17, 0.2, 0.17, 0.1, 0.04, 0.02])
    hp = hp / hp.sum()
    for u in users.itertuples():
        pool = dishes if not u.is_veg else dishes[dishes.is_veg == 1]
        pool = pool[pool.price <= u.budget * 1.25]
        if u.golden:
            favs_names = GOLDEN_USERS[u.name][4]
            seq = []
            for n in range(23 if u.name == "Priya" else 18):
                nm = favs_names[n % len(favs_names)] if rng.random() < 0.8 else None
                cand = pool[pool.name == nm] if nm else pool.sample(1, random_state=int(rng.integers(1e9)))
                if cand.empty:
                    cand = pool.sample(1, random_state=int(rng.integers(1e9)))
                # prefer the golden restaurants for the golden users
                pref = cand[cand.restaurant_id.isin(["r001", "r002", "r003"])]
                seq.append((pref if not pref.empty else cand).iloc[0])
        else:
            favs = u.fav_cuisines.split("|")
            fav_pool = pool[pool.cuisine.isin(favs)]
            if fav_pool.empty:
                fav_pool = pool
            n_orders = max(3, int(rng.poisson(30 * u.freq)))
            seq, habits = [], []
            for _ in range(n_orders):
                r = rng.random()
                if habits and r < 0.6:
                    w = np.array([h[1] for h in habits], dtype=float)
                    d = habits[int(rng.choice(len(habits), p=w / w.sum()))][0]
                elif r < 0.8:
                    w = fav_pool.popularity.to_numpy()
                    # spice preference shapes the choice
                    w = w * np.where(fav_pool.spicy.to_numpy() == 1, 0.5 + 0.5 * u.spice_level, 1.0)
                    d = fav_pool.iloc[int(rng.choice(len(fav_pool), p=w / w.sum()))]
                else:
                    d = pool.iloc[int(rng.integers(0, len(pool)))]
                seq.append(d)
                for h in habits:
                    if h[0].id == d.id:
                        h[1] += 1
                        break
                else:
                    habits.append([d, 1.0])
        ds = sorted(rng.choice(len(dates), size=len(seq), replace=True))
        for d, di in zip(seq, ds):
            hr = int(rng.choice(hours, p=hp))
            ts = datetime.combine(dates[di], datetime.min.time()) + timedelta(hours=hr, minutes=int(rng.integers(0, 60)))
            rows.append({"user_id": u.id, "dish_id": d.id, "restaurant_id": d.restaurant_id,
                         "hostel_id": u.hostel_id, "price": int(d.price), "ordered_at": ts.isoformat(), "source": "synthetic"})
    o = pd.DataFrame(rows).sort_values(["user_id", "ordered_at"]).reset_index(drop=True)
    return o


def build_sales(rng, dishes, restaurants, cal):
    """Prepared vs demand per dish per day. Leftover = prepared - sold."""
    cal = cal.set_index("date")
    dow_f = np.array([0.95, 0.95, 1.0, 1.0, 1.1, 1.25, 1.2])
    rows = []
    today_rows = []
    d_base = (dishes.popularity * 6 + 2).to_numpy()
    for i in range(DAYS + 1):
        d = (START + timedelta(days=i)).isoformat()
        c = cal.loc[d]
        f = dow_f[int(c.dow)] * (1 + 0.25 * c.rain) * (1 + 0.15 * c.exam) * (1 + 0.4 * c.event) * (1 - 0.35 * c.holiday)
        demand = rng.poisson(d_base * f * rng.lognormal(0, 0.15, size=len(d_base)))
        # kitchens prepare from habit: weekday average with a safety margin, blind to rain/holiday
        prepared = np.round(d_base * dow_f[int(c.dow)] * rng.uniform(1.15, 1.45, size=len(d_base))).astype(int)
        frac8 = np.clip(rng.normal(0.62, 0.06, size=len(d_base)), 0.4, 0.85)
        if d == DEMO_DATE.isoformat():
            # Golden demo: Punjabi Dhaba over-prepared paneer rolls tonight (~15 left)
            pdh = dishes.index[(dishes.restaurant_id == "r001") & (dishes.name == "Paneer Kathi Roll")]
            for ix in pdh:
                prepared[ix], demand[ix] = 40, 25
            mm = dishes.index[(dishes.restaurant_id == "r002") & (dishes.name == "Veg Momos (8 pcs)")]
            for ix in mm:
                prepared[ix], demand[ix] = 50, 28
        sold = np.minimum(prepared, demand)
        sold8 = np.floor(sold * frac8).astype(int)
        block = pd.DataFrame({
            "date": d, "dish_id": dishes.id, "restaurant_id": dishes.restaurant_id,
            "prepared": prepared, "sold_by_8pm": sold8, "sold": sold, "leftover": prepared - sold,
            "made_today": 1,
        })
        if d == DEMO_DATE.isoformat():
            today_rows.append(block.drop(columns=["sold", "leftover"]))
        else:
            rows.append(block)
    return pd.concat(rows, ignore_index=True), pd.concat(today_rows, ignore_index=True)


def build_deal_outcomes(rng, n=400):
    disc = rng.uniform(0.2, 0.6, n)
    tl = rng.uniform(30, 90, n)
    qty = rng.integers(8, 40, n)
    logit = -2.2 + 7.5 * disc + 0.018 * tl - 0.03 * qty
    st = 1 / (1 + np.exp(-logit))
    sold = np.minimum(qty, rng.binomial(qty, np.clip(st, 0, 1)))
    return pd.DataFrame({"discount": disc.round(3), "time_left_min": tl.round(1), "qty": qty,
                         "sold": sold, "sell_through": (sold / qty).round(3)})


def generate(out: Path = OUT) -> World:
    rng = np.random.default_rng(SEED)
    out.mkdir(parents=True, exist_ok=True)
    hostels = pd.DataFrame([{"id": f"h{i + 1:02d}", "name": n, "campus": "IIT Delhi", "lat": la, "lng": ln}
                            for i, (n, la, ln) in enumerate(HOSTELS)])
    cal = build_calendar(rng)
    restaurants, dishes = build_restaurants_and_dishes(rng)
    users = build_users(rng, hostels)
    orders = build_orders(rng, users, dishes, restaurants, cal)
    sales, today = build_sales(rng, dishes, restaurants, cal)
    deals = build_deal_outcomes(rng)
    restaurants, dishes = add_dessert_cafe(restaurants, dishes)

    for name, df in [("hostels", hostels), ("restaurants", restaurants), ("dishes", dishes), ("users", users),
                     ("orders", orders), ("calendar", cal), ("sales", sales), ("today_sales", today),
                     ("deal_outcomes", deals)]:
        df.to_csv(out / f"{name}.csv", index=False)

    (out / "menus.json").write_text(json.dumps(build_menus(restaurants, dishes)))
    meta = {"start": START.isoformat(), "demo_date": DEMO_DATE.isoformat(), "seed": SEED,
            "counts": {"hostels": len(hostels), "restaurants": len(restaurants), "dishes": len(dishes),
                       "users": len(users), "orders": len(orders), "sales_rows": len(sales), "deal_outcomes": len(deals)}}
    (out / "meta.json").write_text(json.dumps(meta, indent=2))
    print(json.dumps(meta, indent=2))
    return World(hostels, restaurants, dishes, users, orders, cal, sales, today, deals)


if __name__ == "__main__":
    generate()
