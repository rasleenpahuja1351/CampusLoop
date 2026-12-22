"""Community layer: popular-tonight feed, badges, streaks and the food-saved leaderboard."""
from __future__ import annotations

from collections import Counter
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.clock import clock, evening_of, to_ist
from app.models import (Badge, Dish, FeedEvent, FoodSaved, Hostel, OrderHistory, Restaurant, User, UserBadge,
                        WindowMember, WindowOrder, WindowSuggestion, Window, Zone)
from app.realtime import publish

BADGES = [
    ("saver", "Saver", "Bought your first flash deal", "💰"),
    ("zero_waste", "Zero Waste", "Saved 5 dishes from going to waste", "♻️"),
    ("early_bird", "Early Bird", "Joined a window in its first 5 minutes", "🐦"),
    ("night_owl", "Night Owl", "Joined a window after 11 PM", "🦉"),
    ("streak_3", "3-night streak", "Joined windows 3 nights in a row", "🔥"),
    ("streak_5", "5-night streak", "Joined windows 5 nights in a row", "🔥"),
]


def ensure_badges(db: Session):
    for bid, name, desc, icon in BADGES:
        if not db.get(Badge, bid):
            db.add(Badge(id=bid, name=name, description=desc, icon=icon))
    db.commit()


def award(db: Session, user: User, badge_id: str) -> bool:
    if db.execute(select(UserBadge).where(UserBadge.user_id == user.id, UserBadge.badge_id == badge_id)).scalar_one_or_none():
        return False
    db.add(UserBadge(user_id=user.id, badge_id=badge_id))
    h = db.get(Hostel, user.hostel_id) if user.hostel_id else None
    db.add(FeedEvent(zone_id=h.zone_id if h else None, kind="badge", payload={"name": user.name, "badge": badge_id}))
    db.commit()
    publish(f"user:{user.id}", "badge", {"badge": badge_id})
    return True


def streak(db: Session, user: User) -> int:
    rows = db.execute(select(WindowMember.joined_at).where(WindowMember.user_id == user.id)).scalars().all()
    nights = {evening_of(to_ist(t)) for t in rows}
    d, n = evening_of(clock.now()), 0
    if d not in nights:
        d -= timedelta(days=1)
    while d in nights:
        n += 1
        d -= timedelta(days=1)
    return n


def check_streak(db: Session, user: User):
    s = streak(db, user)
    if s >= 3:
        award(db, user, "streak_3")
    if s >= 5:
        award(db, user, "streak_5")


def leaderboard(db: Session, date: str | None = None) -> list[dict]:
    q = select(FoodSaved.hostel_id, func.sum(FoodSaved.kg), func.sum(FoodSaved.dishes))
    if date:
        q = q.where(FoodSaved.date == date)
    rows = db.execute(q.group_by(FoodSaved.hostel_id)).all()
    out = [{"hostel_id": h, "hostel": db.get(Hostel, h).name, "kg": round(kg or 0, 2), "dishes": int(n or 0)} for h, kg, n in rows]
    return sorted(out, key=lambda r: -r["kg"])


def popular_tonight(db: Session, zone_id: str, limit: int = 3) -> list[dict]:
    """Tonight's window orders in the zone; falls back to the last 7 evenings of zone orders."""
    hostels = [h.id for h in db.execute(select(Hostel).where(Hostel.zone_id == zone_id)).scalars()]
    since = clock.now() - timedelta(hours=12)
    tonight = Counter()
    for o in db.execute(select(WindowOrder).join(Window, Window.id == WindowOrder.window_id)
                        .where(Window.zone_id == zone_id, WindowOrder.created_at >= since)).scalars():
        for it in o.items:
            tonight[(it["dish_id"], o.restaurant_id)] += it["qty"]
    if sum(tonight.values()) < limit:
        week = clock.now() - timedelta(days=7)
        users = select(User.id).where(User.hostel_id.in_(hostels))
        rows = db.execute(select(OrderHistory.dish_id, OrderHistory.restaurant_id, func.count())
                          .where(OrderHistory.user_id.in_(users), OrderHistory.ordered_at >= week)
                          .group_by(OrderHistory.dish_id, OrderHistory.restaurant_id)
                          .order_by(func.count().desc()).limit(limit * 3)).all()
        if not rows:  # synthetic history ends a while ago: use the zone's all-time top dishes
            rows = db.execute(select(OrderHistory.dish_id, OrderHistory.restaurant_id, func.count())
                              .where(OrderHistory.user_id.in_(users))
                              .group_by(OrderHistory.dish_id, OrderHistory.restaurant_id)
                              .order_by(func.count().desc()).limit(limit * 3)).all()
        for d, r, n in rows:
            tonight[(d, r)] += n
    out = []
    for (d, r), n in tonight.most_common(limit):
        dish, rest = db.get(Dish, d), db.get(Restaurant, r)
        out.append({"rank": len(out) + 1, "dish": dish.name, "restaurant": rest.name, "emoji": rest.emoji, "orders": n})
    return out


def feed(db: Session, zone_id: str, user: User | None = None) -> dict:
    z = db.get(Zone, zone_id)
    students = db.execute(select(func.count()).select_from(User).join(Hostel, Hostel.id == User.hostel_id)
                          .where(Hostel.zone_id == zone_id, User.is_bot.is_(False))).scalar()
    events = db.execute(select(FeedEvent).where(FeedEvent.zone_id == zone_id).order_by(FeedEvent.id.desc()).limit(20)).scalars()
    sugg = db.execute(select(WindowSuggestion).where(WindowSuggestion.zone_id == zone_id)
                      .order_by(WindowSuggestion.votes.desc()).limit(5)).scalars().all()
    from app.services.windows import suggestion_view
    out = {"zone": {"id": z.id, "name": z.name}, "students": students,
           "popular_tonight": popular_tonight(db, zone_id),
           "events": [{"kind": e.kind, "payload": e.payload, "at": to_ist(e.created_at).isoformat()} for e in events],
           "leaderboard": leaderboard(db), "window_suggestions": [suggestion_view(s) for s in sugg]}
    if user:
        mine = {b.badge_id for b in db.execute(select(UserBadge).where(UserBadge.user_id == user.id)).scalars()}
        s = streak(db, user)
        out["me"] = {"streak": s, "badges": [{"id": bid, "name": n, "icon": i, "earned": bid in mine} for bid, n, _, i in BADGES[:4]],
                     "next_streak_badge": None if s >= 5 else {"badge": "5-night streak" if s >= 3 else "3-night streak",
                                                               "windows_needed": (5 if s >= 3 else 3) - s}}
    return out
