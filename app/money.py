"""Money helpers and the bill split. All amounts are paise (int)."""
from __future__ import annotations

from app.config import settings


def rs(paise: int | float) -> int:
    """paise -> whole rupees for display."""
    return int(round(paise / 100))


def p(rupees: int | float) -> int:
    """rupees -> paise"""
    return int(round(rupees * 100))


def shared_fees(food_total_paise: int, delivery_fee_paise: int | None = None) -> dict:
    """Delivery, platform fee and GST on food, split equally. With the defaults, ₹660 of
    food gives ₹40 delivery + ₹40 taxes & charges = ₹80, i.e. ₹20 each for 4 (UI screen 05)."""
    delivery = settings.delivery_fee * 100 if delivery_fee_paise is None else delivery_fee_paise
    taxes = int(round(food_total_paise * settings.gst_rate)) + settings.platform_fee * 100
    return {"delivery": delivery, "taxes_and_charges": taxes, "total": delivery + taxes}


def split_bill(member_food: list[tuple[str, int]], fees_total: int, host_key: str | None = None) -> dict[str, dict]:
    """total = own_food + shared / n. Leftover paise from rounding go to the host."""
    n = len(member_food)
    if n == 0:
        return {}
    each = fees_total // n
    remainder = fees_total - each * n
    out = {}
    for key, food in member_food:
        share = each + (remainder if key == host_key else 0)
        out[key] = {"food": food, "shared": share, "total": food + share}
    if host_key is None and remainder:
        first = member_food[0][0]
        out[first]["shared"] += remainder
        out[first]["total"] += remainder
    return out


def window_fee(joined: int) -> int:
    """Fee per person by tier (UI screen 06): 1–3 ₹40, 4–7 ₹20, 8–11 ₹10, 12+ ₹8."""
    fee = settings.fee_tiers[0][1]
    for n, f in settings.fee_tiers:
        if joined >= n:
            fee = f
    return fee * 100


def deal_window_discount(joined: int, restaurant_max: float) -> float:
    """Flat surplus discount (50%), never above the restaurant's confirmed maximum."""
    return min(settings.surplus_discount, restaurant_max, settings.deal_max_discount)
