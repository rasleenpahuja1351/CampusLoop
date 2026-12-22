"""The live MCP code path (SDK and raw JSON-RPC) against a local fake Swiggy MCP server,
and the LLM tool-calling loop with a scripted model."""
from __future__ import annotations

import asyncio
import os
import socket
import tempfile
import threading
import time

os.environ.setdefault("DATABASE_URL", f"sqlite:///{tempfile.mkdtemp()}/test.db")
os.environ.setdefault("SWIGGY_MODE", "mock")
os.environ.setdefault("LLM_PROVIDER", "none")

import pytest  # noqa: E402
import uvicorn  # noqa: E402

from app.services.swiggy.base import norm_menu, norm_restaurants  # noqa: E402
from app.services.swiggy.live import LiveSwiggyClient  # noqa: E402


def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


@pytest.fixture(scope="module")
def mcp_url():
    import importlib.util
    spec = importlib.util.spec_from_file_location("fake", os.path.join(os.path.dirname(__file__), "..", "scripts", "fake_swiggy_mcp.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    port = _free_port()
    srv = uvicorn.Server(uvicorn.Config(mod.app, host="127.0.0.1", port=port, log_level="warning"))
    t = threading.Thread(target=srv.run, daemon=True)
    t.start()
    for _ in range(100):
        if srv.started:
            break
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}/mcp"
    srv.should_exit = True


def test_live_client_sdk(mcp_url):
    c = LiveSwiggyClient("test-token", url=mcp_url, timeout=10)

    async def go():
        rs = norm_restaurants(await c.search_restaurants("addr_1", "momos"))
        assert any(r["name"] == "Momo Nation" for r in rs)
        menu = norm_menu(await c.get_restaurant_menu("addr_1", rs[0]["swiggy_id"]))
        assert menu and menu[0]["price"] > 0
        cart = await c.update_food_cart("addr_1", rs[0]["swiggy_id"], rs[0]["name"],
                                        [{"menu_item_id": menu[0]["swiggy_item_id"], "quantity": 2}])
        assert cart["data"]["pricing"]["item_total"] == menu[0]["price"] * 2
    asyncio.run(go())


def test_live_client_raw_jsonrpc(mcp_url):
    c = LiveSwiggyClient("test-token", url=mcp_url, timeout=10)
    res = asyncio.run(c._call_raw("search_restaurants", {"addressId": "a", "query": "pizza"}))
    assert norm_restaurants(res)


def test_agent_llm_tool_loop(monkeypatch):
    """A scripted model: first asks for swap_pick, then answers. Checks tools run and the bill changes."""
    from fastapi.testclient import TestClient

    from app.clock import clock
    from app.main import app
    from app.services.agent import llm as llm_mod
    calls = {"n": 0}

    async def fake_chat(self, messages, tools=None, json_mode=False, **kw):
        calls["n"] += 1
        if json_mode:
            return {"content": '{"size": 3, "budget_per_head": 250, "veg_count": 1}'}
        if not any(m.get("role") == "tool" for m in messages):
            return {"content": "", "tool_calls": [{"id": "c1", "type": "function", "function": {
                "name": "swap_pick", "arguments": '{"member": "Aman", "want": "paneer"}'}}]}
        tool_msg = next(m for m in messages if m.get("role") == "tool")
        return {"content": f"Swapped. ({tool_msg['content'][:40]})"}

    monkeypatch.setattr(llm_mod.LLM, "available", property(lambda self: True))
    monkeypatch.setattr(llm_mod.LLM, "chat", fake_chat)
    H = {n: {"X-Demo-User": n} for n in ("rahul", "aman")}
    with TestClient(app) as c:
        clock.set_hhmm("20:30")
        p = c.post("/api/v1/party/plan", json={"text": "three of us, 250 each, one veg (llm parse)"}, headers=H["rahul"]).json()
        assert p["constraints"]["parsed_by"].startswith("llm") and p["constraints"]["size"] == 3
        c.post(f"/api/v1/party/{p['id']}/choose", json={"restaurant_id": p["candidates"][0]["restaurant_id"]}, headers=H["rahul"])
        c.post(f"/api/v1/party/{p['id']}/join", json={"consent_history": True}, headers=H["aman"])
        r = c.post(f"/api/v1/party/{p['id']}/chat", json={"message": "give Aman something with paneer"}, headers=H["rahul"]).json()
        assert r["tool_calls"][0]["tool"] == "swap_pick" and r["tool_calls"][0]["result"].get("ok")
        assert "paneer" in r["tool_calls"][0]["result"]["new_dish"].lower()
        assert r["reply"].startswith("Swapped")
        clock.reset()
