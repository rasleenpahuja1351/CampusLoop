"""All settings come from environment variables (see .env.example). Every
external service has a free tier or a local fallback, so the app runs with no keys."""
from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "CampusLoop API"
    env: Literal["dev", "demo", "prod"] = "dev"
    public_web_url: str = "http://localhost:3000"   # Netlify URL of the Next.js app
    public_api_url: str = "http://localhost:8000"   # Render URL of this API
    cors_origins: str = "*"

    # Database: SQLite locally, Supabase Postgres in deployment
    database_url: str = "sqlite:///./campusloop.db"
    seed_on_startup: bool = True

    # Supabase (auth + realtime broadcast). All optional.
    supabase_url: str = ""
    supabase_service_role_key: str = ""
    supabase_jwt_secret: str = ""  # legacy HS256 secret; JWKS is used when empty

    # Demo mode: X-Demo-User header, demo clock, "mark as paid" button
    demo_mode: bool = True
    demo_clock_start: str = "21:10"  # demo clock starts here when DEMO_CLOCK_AUTOSTART is on
    timezone: str = "Asia/Kolkata"

    # Swiggy MCP
    swiggy_mode: Literal["live", "mock", "live_with_fallback"] = "live_with_fallback"
    swiggy_mcp_url: str = "https://mcp.swiggy.com/food"
    swiggy_timeout_s: float = 4.0
    swiggy_cache_ttl_s: int = 600
    swiggy_oauth_redirect_uri: str = "http://localhost:8000/api/v1/auth/swiggy/callback"
    swiggy_client_id: str = ""  # optional; dynamic client registration is used when empty
    allow_real_orders: bool = False  # place_food_order stays OFF unless explicitly enabled
    cart_cap_rupees: int = 1000

    # LLM (free tiers only): groq | gemini | none (regex + templates)
    llm_provider: Literal["groq", "gemini", "none"] = "groq"
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    llm_timeout_s: float = 20.0

    # ML: local (in-process) or remote (Hugging Face Space running ml/service.py)
    ml_mode: Literal["local", "remote"] = "local"
    ml_service_url: str = ""
    ml_service_token: str = ""

    # Payments: Razorpay test mode. Without keys, payments are simulated.
    razorpay_key_id: str = ""
    razorpay_key_secret: str = ""
    razorpay_webhook_secret: str = ""

    # Security
    job_token: str = "dev-job-token"  # GitHub Actions cron sends this as X-Job-Token
    token_enc_key: str = ""  # Fernet key for Swiggy tokens; generated per process when empty
    admin_user_ids: str = "u_rahul"  # comma separated, plus anyone in demo mode

    # Business rules
    delivery_fee: int = 40
    platform_fee: int = 7
    gst_rate: float = 0.05
    window_minutes: int = 180  # safety cap only: a pool locks when the group reaches pool_target_rupees
    window_fee_tiers: str = "1:13"  # flat ₹13 handling fee per person, any group size
    pool_target_rupees: int = 249  # group food total at which delivery is free and the group order can be placed
    pool_dessert_rupees: int = 499  # free dessert (restaurant-funded) for the member with the highest order
    pool_discount_rupees: int = 599  # 10% off for everyone; the pool locks automatically here
    pool_discount_pct: int = 10
    pool_cooldown_minutes: int = 5  # a new pool opens this long after the last one locked
    surplus_discount: float = 0.50  # post-9 PM surplus drops: flat 50% off
    surplus_live_hhmm: str = "21:00"  # surplus drops never go live before this
    deal_max_discount: float = 0.60
    deal_min_units: int = 8
    deal_alert_cap_per_night: int = 2
    food_kg_per_deal_dish: float = 0.25
    pick_timeout_min: int = 10
    pick_budget_stretch: float = 1.1
    pay_timeout_min: int = 10

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    @property
    def fee_tiers(self) -> list[tuple[int, int]]:
        out = []
        for part in self.window_fee_tiers.split(","):
            n, fee = part.split(":")
            out.append((int(n), int(fee)))
        return sorted(out)


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
