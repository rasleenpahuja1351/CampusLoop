"""Database tables. Mirrors the plan's data model: the 14 core tables plus the
community layer and a few support tables. Money is stored in paise (integers).
Ids are UUID strings (seed rows keep readable ids like 'u_priya' for the demo)."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (JSON, Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text,
                        UniqueConstraint)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.clock import clock
from app.db import Base


def uid() -> str:
    return str(uuid.uuid4())


def now():
    return clock.now()


TS = DateTime(timezone=True)


class Hostel(Base):
    __tablename__ = "hostels"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=uid)
    name: Mapped[str] = mapped_column(String(80))
    campus: Mapped[str] = mapped_column(String(80), default="")
    lat: Mapped[float] = mapped_column(Float)
    lng: Mapped[float] = mapped_column(Float)
    zone_id: Mapped[str | None] = mapped_column(ForeignKey("zones.id"), nullable=True)
    students: Mapped[int] = mapped_column(Integer, default=0)


class Zone(Base):
    __tablename__ = "zones"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=uid)
    name: Mapped[str] = mapped_column(String(80))
    polygon: Mapped[dict] = mapped_column(JSON, default=dict)  # GeoJSON
    pickup_label: Mapped[str] = mapped_column(String(80), default="")
    pickup_point_lat: Mapped[float] = mapped_column(Float, default=0)
    pickup_point_lng: Mapped[float] = mapped_column(Float, default=0)
    updated_at: Mapped[datetime] = mapped_column(TS, default=now)


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=uid)
    auth_user_id: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)  # Supabase auth.uid()
    name: Mapped[str] = mapped_column(String(80))
    phone_hash: Mapped[str | None] = mapped_column(String(128), nullable=True)
    hostel_id: Mapped[str | None] = mapped_column(ForeignKey("hostels.id"), nullable=True)
    is_veg: Mapped[bool] = mapped_column(Boolean, default=False)
    is_jain: Mapped[bool] = mapped_column(Boolean, default=False)
    no_egg: Mapped[bool] = mapped_column(Boolean, default=False)
    spice_level: Mapped[int] = mapped_column(Integer, default=1)  # 0 mild, 1 medium, 2 hot
    budget_band: Mapped[int] = mapped_column(Integer, default=200)  # rupees per meal
    fav_cuisines: Mapped[list] = mapped_column(JSON, default=list)
    allergens: Mapped[list] = mapped_column(JSON, default=list)
    onboarded: Mapped[bool] = mapped_column(Boolean, default=False)
    consent_history: Mapped[bool] = mapped_column(Boolean, default=False)
    swiggy_token_enc: Mapped[str | None] = mapped_column(Text, nullable=True)
    swiggy_address_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    is_guest: Mapped[bool] = mapped_column(Boolean, default=False)
    is_bot: Mapped[bool] = mapped_column(Boolean, default=False)
    deal_alerts_opt_in: Mapped[bool] = mapped_column(Boolean, default=True)
    skipped_deal_alerts: Mapped[int] = mapped_column(Integer, default=0)
    dues: Mapped[int] = mapped_column(Integer, default=0)  # paise locked from cancelled COD orders; blocks new orders
    created_at: Mapped[datetime] = mapped_column(TS, default=now)


class Restaurant(Base):
    __tablename__ = "restaurants"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=uid)
    swiggy_id: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(120))
    lat: Mapped[float] = mapped_column(Float, default=0)
    lng: Mapped[float] = mapped_column(Float, default=0)
    cuisine: Mapped[str] = mapped_column(String(60), default="")
    cuisines: Mapped[list] = mapped_column(JSON, default=list)
    rating: Mapped[float] = mapped_column(Float, default=4.0)
    eta_min: Mapped[int] = mapped_column(Integer, default=30)
    opens_at: Mapped[str] = mapped_column(String(5), default="11:00")
    closes_at: Mapped[str] = mapped_column(String(5), default="23:00")
    partner_flash: Mapped[bool] = mapped_column(Boolean, default=False)
    delivery_fee: Mapped[int] = mapped_column(Integer, default=40)  # rupees
    emoji: Mapped[str] = mapped_column(String(8), default="🍽")


class Dish(Base):
    __tablename__ = "dishes"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=uid)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"), index=True)
    swiggy_item_id: Mapped[str] = mapped_column(String(40), index=True)
    name: Mapped[str] = mapped_column(String(160))
    price: Mapped[int] = mapped_column(Integer)  # paise
    is_veg: Mapped[bool] = mapped_column(Boolean, default=False)
    is_jain: Mapped[bool] = mapped_column(Boolean, default=False)
    category: Mapped[str] = mapped_column(String(60), default="")
    tags: Mapped[list] = mapped_column(JSON, default=list)
    popularity: Mapped[float] = mapped_column(Float, default=1.0)
    embedding: Mapped[list | None] = mapped_column(JSON, nullable=True)  # pgvector column in Supabase SQL
    in_stock: Mapped[bool] = mapped_column(Boolean, default=True)
    __table_args__ = (UniqueConstraint("restaurant_id", "swiggy_item_id"),)


class OrderHistory(Base):
    __tablename__ = "orders_history"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    dish_id: Mapped[str] = mapped_column(ForeignKey("dishes.id"))
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"))
    price: Mapped[int] = mapped_column(Integer, default=0)  # paise
    ordered_at: Mapped[datetime] = mapped_column(TS)
    source: Mapped[str] = mapped_column(String(16), default="synthetic")  # mcp | synthetic | campusloop
    __table_args__ = (Index("ix_hist_user_time", "user_id", "ordered_at"),)


class BudieeeChat(Base):
    """One running chat with Budieee per user: what it remembers (prefs) and the recent messages (log)."""
    __tablename__ = "budieee_chats"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True)
    prefs: Mapped[dict] = mapped_column(JSON, default=dict)
    log: Mapped[list] = mapped_column(JSON, default=list)
    updated_at: Mapped[datetime] = mapped_column(TS, default=now, onupdate=now)


class Party(Base):
    __tablename__ = "parties"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=uid)
    host_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    raw_request: Mapped[str] = mapped_column(Text, default="")
    constraints: Mapped[dict] = mapped_column(JSON, default=dict)
    candidates: Mapped[list] = mapped_column(JSON, default=list)  # the 3 restaurant cards
    restaurant_id: Mapped[str | None] = mapped_column(ForeignKey("restaurants.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="planning")  # planning inviting picking paying ordered cancelled
    share_code: Mapped[str | None] = mapped_column(String(12), unique=True, nullable=True)
    deal_id: Mapped[str | None] = mapped_column(ForeignKey("flash_deals.id"), nullable=True)
    pack: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    idempotency_key: Mapped[str] = mapped_column(String(64), default=uid)
    address_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    lock_at: Mapped[datetime | None] = mapped_column(TS, nullable=True)
    swiggy_order_ids: Mapped[list] = mapped_column(JSON, default=list)
    order_summary: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    agent_log: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(TS, default=now)
    members: Mapped[list["PartyMember"]] = relationship(back_populates="party", order_by="PartyMember.joined_at",
                                                        cascade="all, delete-orphan")


class PartyMember(Base):
    __tablename__ = "party_members"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=uid)
    party_id: Mapped[str] = mapped_column(ForeignKey("parties.id"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    is_host: Mapped[bool] = mapped_column(Boolean, default=False)
    items: Mapped[list] = mapped_column(JSON, default=list)  # [{dish_id, name, price, qty, deal_id}]
    pick_dish_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    food_amount: Mapped[int] = mapped_column(Integer, default=0)
    shared_fee: Mapped[int] = mapped_column(Integer, default=0)
    total_due: Mapped[int] = mapped_column(Integer, default=0)
    paid: Mapped[bool] = mapped_column(Boolean, default=False)
    dropped: Mapped[bool] = mapped_column(Boolean, default=False)
    auto_picked: Mapped[bool] = mapped_column(Boolean, default=False)
    razorpay_order_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    razorpay_payment_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    consent_history: Mapped[bool] = mapped_column(Boolean, default=False)
    budget: Mapped[int] = mapped_column(Integer, default=0)  # paise
    diet: Mapped[dict] = mapped_column(JSON, default=dict)
    picks: Mapped[list] = mapped_column(JSON, default=list)
    joined_at: Mapped[datetime] = mapped_column(TS, default=now)
    party: Mapped[Party] = relationship(back_populates="members")
    user: Mapped[User] = relationship()
    __table_args__ = (UniqueConstraint("party_id", "user_id"),)


class Suggestion(Base):
    __tablename__ = "suggestions"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    context: Mapped[str] = mapped_column(String(16))  # party | deal | window
    context_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    dish_id: Mapped[str] = mapped_column(String(40))
    slot: Mapped[str] = mapped_column(String(16))  # favourite similar budget new deal
    score: Mapped[float] = mapped_column(Float, default=0)
    accepted: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    created_at: Mapped[datetime] = mapped_column(TS, default=now)


class Window(Base):
    __tablename__ = "windows"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=uid)
    zone_id: Mapped[str] = mapped_column(ForeignKey("zones.id"), index=True)
    opens_at: Mapped[datetime] = mapped_column(TS)
    closes_at: Mapped[datetime] = mapped_column(TS)
    status: Mapped[str] = mapped_column(String(16), default="scheduled")  # scheduled open closed delivered
    joined_count: Mapped[int] = mapped_column(Integer, default=0)
    fee_per_person: Mapped[int] = mapped_column(Integer, default=500)  # paise
    base_fee: Mapped[int] = mapped_column(Integer, default=4000)
    expected_joiners: Mapped[float] = mapped_column(Float, default=0)
    deal_id: Mapped[str | None] = mapped_column(ForeignKey("flash_deals.id"), nullable=True)
    source: Mapped[str] = mapped_column(String(16), default="forecast")  # forecast | votes | deal | manual
    route: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    rewards: Mapped[dict | None] = mapped_column(JSON, nullable=True)  # reward tiers unlocked when the pool locked
    created_at: Mapped[datetime] = mapped_column(TS, default=now)


class Sponsorship(Base):
    """A restaurant pays to be featured in one hostel zone's Community Order (rides along, no extra trips)."""
    __tablename__ = "sponsorships"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"), index=True)
    zone_id: Mapped[str] = mapped_column(ForeignKey("zones.id"), index=True)
    offer: Mapped[str] = mapped_column(String(120), default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(TS, default=now)


class WindowMember(Base):
    __tablename__ = "window_members"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    window_id: Mapped[str] = mapped_column(ForeignKey("windows.id"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    joined_at: Mapped[datetime] = mapped_column(TS, default=now)
    fee_at_join: Mapped[int] = mapped_column(Integer, default=0)
    credit: Mapped[int] = mapped_column(Integer, default=0)  # refunded difference after close
    __table_args__ = (UniqueConstraint("window_id", "user_id"),)


class WindowOrder(Base):
    __tablename__ = "window_orders"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=uid)
    window_id: Mapped[str] = mapped_column(ForeignKey("windows.id"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"))
    items: Mapped[list] = mapped_column(JSON, default=list)
    amount: Mapped[int] = mapped_column(Integer, default=0)
    delivery_fee: Mapped[int] = mapped_column(Integer, default=0)
    paid: Mapped[bool] = mapped_column(Boolean, default=False)  # True once placed (prepaid, or COD confirmed)
    cod: Mapped[bool] = mapped_column(Boolean, default=False)
    cancelled: Mapped[bool] = mapped_column(Boolean, default=False)
    razorpay_order_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    swiggy_order_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    deal_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    created_at: Mapped[datetime] = mapped_column(TS, default=now)


class LeftoverForecast(Base):
    __tablename__ = "leftover_forecasts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"), index=True)
    dish_id: Mapped[str] = mapped_column(ForeignKey("dishes.id"))
    date: Mapped[str] = mapped_column(String(10), index=True)
    predicted_qty: Mapped[int] = mapped_column(Integer)
    p10: Mapped[int] = mapped_column(Integer)
    p90: Mapped[int] = mapped_column(Integer)
    suggested_discount: Mapped[float] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(TS, default=now)
    __table_args__ = (UniqueConstraint("dish_id", "date"),)


class FlashDeal(Base):
    __tablename__ = "flash_deals"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=uid)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"), index=True)
    dish_id: Mapped[str] = mapped_column(ForeignKey("dishes.id"))
    date: Mapped[str] = mapped_column(String(10), index=True)
    qty_total: Mapped[int] = mapped_column(Integer)
    qty_left: Mapped[int] = mapped_column(Integer)
    price: Mapped[int] = mapped_column(Integer)  # paise, discounted
    original_price: Mapped[int] = mapped_column(Integer)
    discount: Mapped[float] = mapped_column(Float)
    max_discount: Mapped[float] = mapped_column(Float, default=0.6)
    predicted_qty: Mapped[int] = mapped_column(Integer, default=0)
    p10: Mapped[int] = mapped_column(Integer, default=0)
    p90: Mapped[int] = mapped_column(Integer, default=0)
    alert_at: Mapped[datetime] = mapped_column(TS)
    confirm_by: Mapped[datetime] = mapped_column(TS)
    live_at: Mapped[datetime] = mapped_column(TS)
    group_first_until: Mapped[datetime] = mapped_column(TS)
    last_order_at: Mapped[datetime] = mapped_column(TS)
    pickup_at: Mapped[datetime] = mapped_column(TS)
    status: Mapped[str] = mapped_column(String(16), default="suggested")  # suggested confirmed live closed cancelled
    confirmed_by: Mapped[str | None] = mapped_column(String(80), nullable=True)
    made_today: Mapped[bool] = mapped_column(Boolean, default=True)
    alert_text: Mapped[str] = mapped_column(Text, default="")
    matched_user_ids: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(TS, default=now)


class DealClaim(Base):
    __tablename__ = "deal_claims"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=uid)
    deal_id: Mapped[str] = mapped_column(ForeignKey("flash_deals.id"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    party_id: Mapped[str | None] = mapped_column(ForeignKey("parties.id"), nullable=True)
    window_id: Mapped[str | None] = mapped_column(ForeignKey("windows.id"), nullable=True)
    qty: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(16), default="reserved")  # reserved paid released
    reserved_until: Mapped[datetime] = mapped_column(TS)
    amount: Mapped[int] = mapped_column(Integer, default=0)
    delivery_fee: Mapped[int] = mapped_column(Integer, default=0)
    razorpay_order_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    swiggy_order_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(TS, default=now)


class DealAlert(Base):
    __tablename__ = "deal_alerts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    deal_id: Mapped[str] = mapped_column(ForeignKey("flash_deals.id"))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    date: Mapped[str] = mapped_column(String(10), index=True)
    score: Mapped[float] = mapped_column(Float, default=0)
    opened: Mapped[bool] = mapped_column(Boolean, default=False)
    acted: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(TS, default=now)


# ----------------------------------------------------------- community layer
class FeedEvent(Base):
    __tablename__ = "feed_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    zone_id: Mapped[str | None] = mapped_column(String(40), index=True)
    kind: Mapped[str] = mapped_column(String(32))  # window_join order deal_live badge saved_food
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(TS, default=now)


class Badge(Base):
    __tablename__ = "badges"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(60))
    description: Mapped[str] = mapped_column(String(200))
    icon: Mapped[str] = mapped_column(String(8), default="🏅")


class UserBadge(Base):
    __tablename__ = "user_badges"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    badge_id: Mapped[str] = mapped_column(ForeignKey("badges.id"))
    earned_at: Mapped[datetime] = mapped_column(TS, default=now)
    __table_args__ = (UniqueConstraint("user_id", "badge_id"),)


class WindowSuggestion(Base):
    __tablename__ = "window_suggestions"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=uid)
    zone_id: Mapped[str] = mapped_column(ForeignKey("zones.id"), index=True)
    time_hhmm: Mapped[str] = mapped_column(String(5))
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    votes: Mapped[int] = mapped_column(Integer, default=1)
    voter_ids: Mapped[list] = mapped_column(JSON, default=list)
    trial_window_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    created_at: Mapped[datetime] = mapped_column(TS, default=now)


class FoodSaved(Base):
    __tablename__ = "food_saved"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    hostel_id: Mapped[str] = mapped_column(ForeignKey("hostels.id"), index=True)
    date: Mapped[str] = mapped_column(String(10), index=True)
    kg: Mapped[float] = mapped_column(Float, default=0)
    dishes: Mapped[int] = mapped_column(Integer, default=0)
    __table_args__ = (UniqueConstraint("hostel_id", "date"),)


# ------------------------------------------------------------- support tables
class Payment(Base):
    __tablename__ = "payments"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    kind: Mapped[str] = mapped_column(String(16))  # party window deal
    ref_id: Mapped[str] = mapped_column(String(40), index=True)  # party_member / window_order / deal_claim id
    amount: Mapped[int] = mapped_column(Integer)
    razorpay_order_id: Mapped[str] = mapped_column(String(64), unique=True)
    razorpay_payment_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="created")  # created paid failed
    simulated: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(TS, default=now)


class McpCache(Base):
    __tablename__ = "mcp_cache"
    key: Mapped[str] = mapped_column(String(200), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(TS, default=now)


class OAuthState(Base):
    __tablename__ = "oauth_states"
    state: Mapped[str] = mapped_column(String(80), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    code_verifier: Mapped[str] = mapped_column(String(200))
    token_endpoint: Mapped[str] = mapped_column(String(300))
    client_id: Mapped[str] = mapped_column(String(200))
    redirect_after: Mapped[str] = mapped_column(String(300), default="/")
    created_at: Mapped[datetime] = mapped_column(TS, default=now)


class KV(Base):
    """Small key-value store (OAuth client registration, job last-run markers)."""
    __tablename__ = "kv"
    key: Mapped[str] = mapped_column(String(120), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON)


class ModelRun(Base):
    __tablename__ = "model_runs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    model: Mapped[str] = mapped_column(String(40))
    metric: Mapped[float | None] = mapped_column(Float, nullable=True)
    promoted: Mapped[bool] = mapped_column(Boolean, default=False)
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(TS, default=now)


class UserSettings(Base):
    """Account page: SMS preference and saved delivery addresses (a new table, so create_all adds it to old databases)."""
    __tablename__ = "user_settings"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True)
    sms_reminders: Mapped[bool] = mapped_column(Boolean, default=True)
    addresses: Mapped[list | None] = mapped_column(JSON, nullable=True)  # None until first read -> campus defaults
