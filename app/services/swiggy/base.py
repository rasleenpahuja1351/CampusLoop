"""SwiggyClient interface. Tool names and arguments follow Swiggy's Food MCP
"order food end-to-end" recipe (mcp.swiggy.com/food). Every call in the app goes
through this one interface, with live and mock implementations."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class SwiggyError(Exception):
    pass


class SwiggyAuthRequired(SwiggyError):
    pass


class SwiggyClient(ABC):
    name = "base"

    # --- addresses
    @abstractmethod
    async def get_addresses(self) -> dict: ...

    @abstractmethod
    async def create_address(self, address: dict) -> dict: ...

    # --- discovery
    @abstractmethod
    async def search_restaurants(self, address_id: str, query: str) -> dict: ...

    @abstractmethod
    async def get_restaurant_menu(self, address_id: str, restaurant_id: str, page: int = 1) -> dict: ...

    @abstractmethod
    async def search_menu(self, address_id: str, query: str, restaurant_id: str | None = None) -> dict: ...

    # --- cart
    @abstractmethod
    async def update_food_cart(self, address_id: str, restaurant_id: str, restaurant_name: str,
                               cart_items: list[dict]) -> dict: ...

    @abstractmethod
    async def get_food_cart(self, address_id: str, restaurant_name: str) -> dict: ...

    @abstractmethod
    async def flush_food_cart(self) -> dict: ...

    @abstractmethod
    async def fetch_food_coupons(self, restaurant_id: str, address_id: str) -> dict: ...

    @abstractmethod
    async def apply_food_coupon(self, coupon_code: str, address_id: str) -> dict: ...

    # --- orders
    @abstractmethod
    async def place_food_order(self, address_id: str, payment_method: str = "Cash") -> dict: ...

    @abstractmethod
    async def get_food_orders(self) -> dict: ...

    @abstractmethod
    async def track_food_order(self, order_id: str) -> dict: ...


# ------------------------------------------------------------- normalisers
# MCP responses are JSON; field names can vary a little between versions, so we
# read them defensively and always hand the app the same shape.

def _first(d: dict, *keys, default=None):
    for k in keys:
        if isinstance(d, dict) and d.get(k) is not None:
            return d[k]
    return default


def norm_restaurants(raw: dict) -> list[dict]:
    items = _first(raw, "restaurants", "data", default=[]) or []
    if isinstance(items, dict):
        items = _first(items, "restaurants", "cards", default=[]) or []
    out = []
    for r in items:
        info = r.get("info", r) if isinstance(r, dict) else {}
        out.append({
            "swiggy_id": str(_first(info, "id", "restaurantId")),
            "name": _first(info, "name", default="?"),
            "rating": float(_first(info, "avgRating", "rating", default=4.0) or 4.0),
            "eta_min": int(_first(info, "etaMin", "eta", default=_first(info.get("sla", {}) if isinstance(info.get("sla"), dict) else {}, "deliveryTime", default=30)) or 30),
            "distance_km": float(_first(info, "distanceKm", "distance", default=0) or 0),
            "cuisines": _first(info, "cuisines", default=[]) or [],
            "is_open": str(_first(info, "availabilityStatus", default="OPEN")).upper() == "OPEN" and _first(info, "isOpen", default=True) is not False,
            "lat": _first(info, "lat"), "lng": _first(info, "lng"),
        })
    return out


def norm_menu(raw: dict) -> list[dict]:
    """Flattens categories (flat `items` or nested `subcategories[].items`) into one list."""
    out = []

    def add(items, cat):
        for it in items or []:
            price = _first(it, "price", "finalPrice", "defaultPrice", default=0) or 0
            price = float(price)
            if price > 2000:  # some APIs send paise
                price = price / 100
            out.append({
                "swiggy_item_id": str(_first(it, "id", "itemId")), "name": _first(it, "name", default="?"),
                "price": price, "is_veg": bool(_first(it, "isVeg", "veg", default=False)),
                "in_stock": bool(_first(it, "inStock", default=True)), "category": cat,
                "tags": list(_first(it, "tags", default=[]) or []),
            })

    for cat in _first(raw, "categories", default=[]) or []:
        add(cat.get("items"), cat.get("name", ""))
        for sub in cat.get("subcategories", []) or []:
            add(sub.get("items"), sub.get("name", cat.get("name", "")))
    return out


def norm_orders(raw: dict) -> list[dict]:
    """Past orders -> [{restaurant_id, restaurant_name, ordered_at, items: [{swiggy_item_id, name, price, qty}]}]"""
    orders = _first(raw, "orders", "data", default=[]) or []
    out = []
    for o in orders:
        items = _first(o, "items", "orderItems", default=[]) or []
        out.append({
            "order_id": str(_first(o, "orderId", "id", default="")),
            "restaurant_id": str(_first(o, "restaurantId", default="")),
            "restaurant_name": _first(o, "restaurantName", default=""),
            "ordered_at": _first(o, "orderTime", "orderedAt", "createdAt"),
            "items": [{"swiggy_item_id": str(_first(i, "itemId", "id", "menu_item_id", default="")),
                       "name": _first(i, "name", default=""), "price": float(_first(i, "price", default=0) or 0),
                       "qty": int(_first(i, "quantity", default=1) or 1)} for i in items],
        })
    return out


def unwrap_tool_result(result: Any) -> dict:
    """MCP CallToolResult -> dict (structuredContent, else JSON text content)."""
    import json
    if isinstance(result, dict):
        if "structuredContent" in result and result["structuredContent"]:
            return result["structuredContent"]
        content = result.get("content", [])
    else:
        sc = getattr(result, "structuredContent", None) or getattr(result, "structured_content", None)
        if sc:
            return sc
        if getattr(result, "isError", False) or getattr(result, "is_error", False):
            texts = [getattr(c, "text", "") for c in getattr(result, "content", [])]
            raise SwiggyError(" ".join(texts) or "MCP tool error")
        content = [{"type": getattr(c, "type", "text"), "text": getattr(c, "text", "")} for c in getattr(result, "content", [])]
    for c in content:
        if c.get("type") == "text" and c.get("text"):
            try:
                return json.loads(c["text"])
            except json.JSONDecodeError:
                return {"text": c["text"]}
    return {}
