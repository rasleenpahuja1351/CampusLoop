"""LiveSwiggyClient: talks to Swiggy's Food MCP server with the user's OAuth token.

Uses the official MCP Python SDK (streamable HTTP transport). If the SDK is not
installed or its API differs, it falls back to plain JSON-RPC over HTTP, which is
what the streamable HTTP transport sends on the wire.
"""
from __future__ import annotations

import itertools
import json
import logging
from typing import Any

import httpx

from app.config import settings
from app.services.swiggy.base import SwiggyAuthRequired, SwiggyClient, SwiggyError, unwrap_tool_result

log = logging.getLogger("campusloop.swiggy.live")
PROTOCOL_VERSION = "2025-06-18"


class LiveSwiggyClient(SwiggyClient):
    name = "live"

    def __init__(self, access_token: str | None, url: str | None = None, timeout: float | None = None):
        if not access_token:
            raise SwiggyAuthRequired("Swiggy login needed: call POST /api/v1/auth/swiggy/start")
        self.token = access_token
        self.url = url or settings.swiggy_mcp_url
        self.timeout = timeout or settings.swiggy_timeout_s

    # ------------------------------------------------------------ transport
    async def call(self, tool: str, arguments: dict[str, Any]) -> dict:
        try:
            return await self._call_sdk(tool, arguments)
        except (ImportError, AttributeError, TypeError) as e:
            log.info("MCP SDK path unavailable (%s); using raw JSON-RPC", e)
            return await self._call_raw(tool, arguments)

    async def _call_sdk(self, tool, arguments) -> dict:
        from mcp import ClientSession
        from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client

        http = create_mcp_http_client(headers={"Authorization": f"Bearer {self.token}"})
        async with http:
            async with streamable_http_client(self.url, http_client=http) as streams:
                read, write = streams[0], streams[1]
                async with ClientSession(read, write, read_timeout_seconds=self.timeout) as session:
                    await session.initialize()
                    result = await session.call_tool(tool, arguments)
        return unwrap_tool_result(result)

    async def _call_raw(self, tool, arguments) -> dict:
        ids = itertools.count(1)
        headers = {"Authorization": f"Bearer {self.token}", "Accept": "application/json, text/event-stream",
                   "Content-Type": "application/json", "MCP-Protocol-Version": PROTOCOL_VERSION}
        async with httpx.AsyncClient(timeout=self.timeout) as c:
            init = {"jsonrpc": "2.0", "id": next(ids), "method": "initialize", "params": {
                "protocolVersion": PROTOCOL_VERSION, "capabilities": {},
                "clientInfo": {"name": "campusloop", "version": "1.0"}}}
            r = await c.post(self.url, json=init, headers=headers)
            if r.status_code == 401:
                raise SwiggyAuthRequired("Swiggy token expired")
            r.raise_for_status()
            sid = r.headers.get("mcp-session-id")
            if sid:
                headers["mcp-session-id"] = sid
            await c.post(self.url, json={"jsonrpc": "2.0", "method": "notifications/initialized"}, headers=headers)
            r = await c.post(self.url, headers=headers, json={"jsonrpc": "2.0", "id": next(ids), "method": "tools/call",
                                                              "params": {"name": tool, "arguments": arguments}})
            if r.status_code == 401:
                raise SwiggyAuthRequired("Swiggy token expired")
            if r.status_code >= 500:
                raise SwiggyError(f"Swiggy MCP {r.status_code}")
            msg = _parse_rpc(r)
        if "error" in msg:
            raise SwiggyError(msg["error"].get("message", "MCP error"))
        return unwrap_tool_result(msg.get("result", {}))

    # ------------------------------------------------------------------ tools
    async def get_addresses(self):
        return await self.call("get_addresses", {})

    async def create_address(self, address):
        return await self.call("create_address", address)

    async def search_restaurants(self, address_id, query):
        return await self.call("search_restaurants", {"addressId": address_id, "query": query})

    async def get_restaurant_menu(self, address_id, restaurant_id, page=1):
        args = {"addressId": address_id, "restaurantId": str(restaurant_id)}
        if page > 1:
            args["page"] = page
        return await self.call("get_restaurant_menu", args)

    async def search_menu(self, address_id, query, restaurant_id=None):
        args = {"addressId": address_id, "query": query}
        if restaurant_id:
            args["restaurantId"] = str(restaurant_id)
        return await self.call("search_menu", args)

    async def update_food_cart(self, address_id, restaurant_id, restaurant_name, cart_items):
        return await self.call("update_food_cart", {"addressId": address_id, "restaurantId": str(restaurant_id),
                                                    "restaurantName": restaurant_name, "cartItems": cart_items})

    async def get_food_cart(self, address_id, restaurant_name):
        return await self.call("get_food_cart", {"addressId": address_id, "restaurantName": restaurant_name})

    async def flush_food_cart(self):
        return await self.call("flush_food_cart", {})

    async def fetch_food_coupons(self, restaurant_id, address_id):
        return await self.call("fetch_food_coupons", {"restaurantId": str(restaurant_id), "addressId": address_id})

    async def apply_food_coupon(self, coupon_code, address_id):
        return await self.call("apply_food_coupon", {"couponCode": coupon_code, "addressId": address_id})

    async def place_food_order(self, address_id, payment_method="Cash"):
        # Only reached when ALLOW_REAL_ORDERS is on; see factory.SafeSwiggy.place_food_order.
        return await self.call("place_food_order", {"addressId": address_id, "paymentMethod": payment_method})

    async def get_food_orders(self):
        return await self.call("get_food_orders", {})

    async def track_food_order(self, order_id):
        return await self.call("track_food_order", {"orderId": order_id})


def _parse_rpc(r: httpx.Response) -> dict:
    ctype = r.headers.get("content-type", "")
    if "text/event-stream" in ctype:
        last = {}
        for line in r.text.splitlines():
            if line.startswith("data:"):
                try:
                    last = json.loads(line[5:].strip())
                except json.JSONDecodeError:
                    continue
                if "result" in last or "error" in last:
                    return last
        return last
    return r.json()
