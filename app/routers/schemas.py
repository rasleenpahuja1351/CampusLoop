from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class GuestIn(BaseModel):
    name: str = Field(..., max_length=40)
    hostel_id: str | None = None
    is_veg: bool = False


class PlanIn(BaseModel):
    text: str = Field(..., examples=["Dinner for 4, ₹200 each, one veg person"], max_length=500)
    address_id: str | None = None


class ConstraintsPatch(BaseModel):
    size: int | None = None
    budget_per_head: int | None = None
    budget_total: int | None = None
    veg_count: int | None = None
    jain_count: int | None = None
    no_egg: bool | None = None
    cuisines: list[str] | None = None
    spicy: bool | None = None
    real_order: bool | None = Field(None, description="Opt this party into a real Swiggy order (also needs ALLOW_REAL_ORDERS)")


class ChooseIn(BaseModel):
    restaurant_id: str


class JoinIn(BaseModel):
    consent_history: bool = Field(..., description="Use my past Swiggy orders for suggestions")
    taste: dict[str, Any] | None = Field(None, description="Onboarding answers for new users: is_veg, spice_level, budget_band")


class PickIn(BaseModel):
    dish_id: str
    qty: int = 1
    replace: bool = True
    deal_id: str | None = None


class ChatIn(BaseModel):
    message: str = Field(..., max_length=500, examples=["swap Aman to something spicy"])


class VerifyIn(BaseModel):
    razorpay_order_id: str
    razorpay_payment_id: str | None = None
    razorpay_signature: str | None = None


class OnboardingIn(BaseModel):
    is_veg: bool
    spice_level: int = Field(1, ge=0, le=2)
    budget_band: int = Field(200, ge=50, le=2000)
    hostel_id: str | None = None
    is_jain: bool = False
    no_egg: bool = False
    allergens: list[str] = Field(default_factory=list)
    fav_cuisines: list[str] = Field(default_factory=list)


class WindowOrderIn(BaseModel):
    restaurant_id: str
    payment_method: Literal["upi", "cod"] = "upi"
    items: list[dict[str, Any]] = Field(..., examples=[[{"dish_id": "r001_d22", "qty": 1}]])


class SuggestWindowIn(BaseModel):
    time: str = Field(..., pattern=r"^\d{1,2}:\d{2}$", examples=["23:30"])


class ClaimIn(BaseModel):
    qty: int = 1
    party_id: str | None = None
    window_id: str | None = None


class ConfirmDealIn(BaseModel):
    qty: int = Field(..., ge=1, description="Real quantity confirmed by the restaurant")
    max_discount: float | None = Field(None, ge=0.05, le=0.6)
    made_today: bool = True
    confirmed_by: str = "ops"


class ClockIn(BaseModel):
    time: str | None = Field(None, pattern=r"^\d{1,2}:\d{2}$", examples=["21:00"])
    advance_minutes: float | None = None
    freeze: bool = False
    reset: bool = False
    run_jobs: bool = True
