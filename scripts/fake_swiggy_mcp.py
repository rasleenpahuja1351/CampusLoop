"""A local MCP server with the same tool names and argument shapes as Swiggy's Food MCP,
backed by the recorded/synthetic campus data. Useful to develop and test the LIVE code path
(SWIGGY_MODE=live) before Builders Club access, and in CI.

    python scripts/fake_swiggy_mcp.py            # serves http://127.0.0.1:8765/mcp
    SWIGGY_MODE=live SWIGGY_MCP_URL=http://127.0.0.1:8765/mcp uvicorn app.main:app
(any bearer token is accepted)
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from mcp.server.mcpserver import MCPServer  # noqa: E402

from app.services.swiggy.mock import MockSwiggyClient  # noqa: E402

server = MCPServer("fake-swiggy-food")
_client = MockSwiggyClient("u_rahul")


@server.tool()
async def get_addresses() -> dict:
    """List the user's saved delivery addresses."""
    return await _client.get_addresses()


@server.tool()
async def search_restaurants(addressId: str, query: str) -> dict:  # noqa: N803
    """Search restaurants that deliver to the address."""
    return await _client.search_restaurants(addressId, query)


@server.tool()
async def get_restaurant_menu(addressId: str, restaurantId: str, page: int = 1) -> dict:  # noqa: N803
    """A restaurant's menu, grouped by category."""
    return await _client.get_restaurant_menu(addressId, restaurantId, page)


@server.tool()
async def search_menu(addressId: str, query: str, restaurantId: str | None = None) -> dict:  # noqa: N803
    return await _client.search_menu(addressId, query, restaurantId)


@server.tool()
async def update_food_cart(addressId: str, restaurantId: str, restaurantName: str, cartItems: list[dict]) -> dict:  # noqa: N803
    return await _client.update_food_cart(addressId, restaurantId, restaurantName, cartItems)


@server.tool()
async def get_food_cart(addressId: str, restaurantName: str) -> dict:  # noqa: N803
    return await _client.get_food_cart(addressId, restaurantName)


@server.tool()
async def flush_food_cart() -> dict:
    return await _client.flush_food_cart()


@server.tool()
async def fetch_food_coupons(restaurantId: str, addressId: str) -> dict:  # noqa: N803
    return await _client.fetch_food_coupons(restaurantId, addressId)


@server.tool()
async def apply_food_coupon(couponCode: str, addressId: str) -> dict:  # noqa: N803
    return await _client.apply_food_coupon(couponCode, addressId)


@server.tool()
async def place_food_order(addressId: str, paymentMethod: str = "Cash") -> dict:  # noqa: N803
    return await _client.place_food_order(addressId, paymentMethod)


@server.tool()
async def get_food_orders() -> dict:
    return await _client.get_food_orders()


@server.tool()
async def track_food_order(orderId: str) -> dict:  # noqa: N803
    return await _client.track_food_order(orderId)


app = server.streamable_http_app()

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8765)
