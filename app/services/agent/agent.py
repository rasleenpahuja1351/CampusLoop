"""The group ordering agent: an LLM with tool calling over Swiggy MCP tools and our own tools.

Tools given to the model (as in the plan):
  Swiggy MCP: search_restaurants, get_restaurant_menu, search_menu
  Ours:       solve_group, group_fit, get_picks, swap_pick, live_deals, update_constraints
The system prompt forbids inventing dishes or prices; every number in a reply
comes from a tool result. Without an LLM key, a rule-based router handles the
common follow-ups ("swap Aman to something spicy", "show deals", "cheaper").
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any

from sqlalchemy.orm import Session

from app.clock import clock
from app.models import Dish, Party, User
from app.services import catalog
from app.services import party as party_svc
from app.services.agent.llm import LLM, LLMUnavailable, tool_schema
from app.services.agent.parser import Constraints
from app.services.agent.solver import solve_group
from app.services.ml_client import ml
from app.services.swiggy.factory import get_swiggy

log = logging.getLogger("campusloop.agent")
MAX_STEPS = 6

SYSTEM = """You are Budieee, CampusLoop's group ordering helper inside Swiggy, helping college students order together.
Rules:
- Use tools for every restaurant, dish and price. Never invent dishes, prices or restaurants.
- Keep replies to 1-3 short sentences, friendly, in plain English. Prices in ₹ (rupees).
- To change someone's dish, call swap_pick with their name and what they want (e.g. "spicy", "cheaper", "paneer").
- Respect each member's budget and diet (veg / Jain / no egg). If nothing fits, say so.
- Placing the final order happens only after everyone pays; you cannot place orders."""

TOOLS = [
    tool_schema("search_restaurants", "Swiggy MCP: search open restaurants near the group's address.",
                {"query": {"type": "string", "description": "cuisine, dish or restaurant name"}}, ["query"]),
    tool_schema("get_restaurant_menu", "Swiggy MCP: the menu of the party's restaurant (or another by id).",
                {"restaurant_id": {"type": "string", "description": "our restaurant id; omit for the party's restaurant"}}),
    tool_schema("search_menu", "Swiggy MCP: find dishes by keyword in the party's restaurant.",
                {"query": {"type": "string"}}, ["query"]),
    tool_schema("solve_group", "Check that every member gets a dish within budget and diet at a restaurant.",
                {"restaurant_id": {"type": "string"}}),
    tool_schema("group_fit", "Rank the candidate restaurants by how happy the whole group will be.", {}),
    tool_schema("get_picks", "Get a member's 4 personal picks (favourite, similar, budget, new).",
                {"member": {"type": "string", "description": "member name"}}, ["member"]),
    tool_schema("swap_pick", "Change a member's dish to match an instruction, within their budget and diet.",
                {"member": {"type": "string"}, "want": {"type": "string", "description": "e.g. spicy, cheaper, paneer, momos"}},
                ["member", "want"]),
    tool_schema("live_deals", "Live flash deals at or near the party's restaurant right now.", {}),
    tool_schema("update_constraints", "Change the plan (budget per head, size, veg count) and re-plan restaurants.",
                {"budget_per_head": {"type": "integer"}, "size": {"type": "integer"}, "veg_count": {"type": "integer"},
                 "cuisines": {"type": "array", "items": {"type": "string"}}}),
]


class PartyTools:
    def __init__(self, db: Session, party: Party, caller: User):
        self.db, self.party, self.caller = db, party, caller
        self.actions: list[dict] = []

    def _member(self, name: str):
        name = (name or "").strip().lower()
        if name in ("me", "my", "i", "myself"):
            return party_svc.member_of(self.party, self.caller)
        for m in self.party.members:
            if m.user.name.lower() == name or m.user.name.lower().startswith(name):
                return m
        raise ValueError(f"no member called {name!r} in this party")

    async def search_restaurants(self, query: str) -> dict:
        sw = await get_swiggy(self.db, self.caller)
        aid = self.party.address_id or await sw.address_id(self.caller)
        rs = await sw.restaurants(aid, query)
        return {"restaurants": [{k: r[k] for k in ("swiggy_id", "name", "rating", "eta_min", "distance_km", "is_open")}
                                for r in rs[:8]], "source": sw.last_source}

    async def get_restaurant_menu(self, restaurant_id: str | None = None) -> dict:
        rid = restaurant_id or self.party.restaurant_id
        menu = catalog.menu_dicts(self.db, rid)
        return {"restaurant_id": rid, "items": [{k: d[k] for k in ("id", "name", "price", "is_veg", "tags")} for d in menu]}

    async def search_menu(self, query: str) -> dict:
        q = query.lower()
        menu = catalog.menu_dicts(self.db, self.party.restaurant_id)
        hits = [d for d in menu if q in d["name"].lower() or any(q in t for t in d["tags"])]
        return {"items": [{k: d[k] for k in ("id", "name", "price", "is_veg")} for d in hits[:12]]}

    async def solve_group(self, restaurant_id: str | None = None) -> dict:
        rid = restaurant_id or self.party.restaurant_id
        c = Constraints(**party_svc._c(self.party))
        return solve_group(catalog.menu_dicts(self.db, rid), c)

    async def group_fit(self) -> dict:
        return {"ranking": [{k: c.get(k) for k in ("name", "group_fit", "reason", "fit_reason", "at_risk")}
                            for c in self.party.candidates]}

    async def get_picks(self, member: str) -> dict:
        m = self._member(member)
        if not m.picks:
            party_svc.compute_picks(self.db, self.party, m)
        return {"member": m.user.name, "budget": m.budget / 100,
                "picks": [{k: p.get(k) for k in ("slot", "name", "price", "deal_price", "reason")} for p in m.picks]}

    async def swap_pick(self, member: str, want: str) -> dict:
        m = self._member(member)
        menu = [d for d in catalog.menu_dicts(self.db, self.party.restaurant_id)
                if d["price"] <= m.budget / 100 and (not m.diet.get("veg") or d["is_veg"])]
        current = m.items[0] if m.items else None
        w = want.lower()
        if "cheap" in w or "budget" in w or "less" in w:
            cap = (current["price"] / 100 - 1) if current else m.budget / 100
            cands = [d for d in menu if d["price"] <= cap]
        else:
            words = [x for x in re.findall(r"[a-z]+", w) if x not in ("something", "a", "an", "the", "more", "dish", "food")]
            cands = [d for d in menu if any(x in d["name"].lower() or x in d["tags"] for x in words)]
        if current:
            cands = [d for d in cands if d["id"] != current["dish_id"]] or cands
        if not cands:
            return {"ok": False, "reason": f"Nothing '{want}' under ₹{m.budget // 100} for {m.user.name}"}
        hist = catalog.history_ids(self.db, m.user_id)
        ranked = ml.picks(hist, cands, m.budget / 100, m.diet, None, m.user.hostel_id, None, clock.now().hour)
        top = ranked["picks"][0]["dish_id"] if ranked["picks"] else cands[0]["id"]
        bill = party_svc.pick(self.db, self.party, m.user, top)
        dish = self.db.get(Dish, top)
        self.actions.append({"type": "swap", "member": m.user.name, "dish": dish.name, "price": dish.price / 100})
        row = next(r for r in bill["rows"] if r["user_id"] == m.user_id)
        return {"ok": True, "member": m.user.name, "new_dish": dish.name, "price": dish.price / 100,
                "member_now_pays": row["total"] / 100}

    async def live_deals(self) -> dict:
        out = []
        for d in party_svc.live_deals_for(self.db, None):
            dish = self.db.get(Dish, d.dish_id)
            out.append({"deal_id": d.id, "dish": dish.name, "price": d.price / 100, "was": d.original_price / 100,
                        "left": d.qty_left, "same_restaurant": d.restaurant_id == self.party.restaurant_id})
        return {"deals": out}

    async def update_constraints(self, **kw) -> dict:
        p = await party_svc.plan(self.db, self.caller, self.party.raw_request, self.party.address_id, kw, self.party)
        self.actions.append({"type": "replan", "constraints": kw})
        return {"constraints": p.constraints.get("chips"), "options": [c["name"] for c in p.candidates]}

    async def run(self, name: str, args: dict) -> Any:
        fn = getattr(self, name, None)
        if fn is None or name.startswith("_") or name == "run":
            return {"error": f"unknown tool {name}"}
        try:
            return await fn(**args)
        except Exception as e:  # noqa: BLE001
            return {"error": str(e)}


async def chat(db: Session, party: Party, caller: User, message: str) -> dict:
    tools = PartyTools(db, party, caller)
    llm = LLM()
    reply, steps = None, []
    if llm.available:
        try:
            reply, steps = await _llm_loop(llm, tools, party, caller, message)
        except LLMUnavailable as e:
            log.info("LLM unavailable, rule router: %s", e)
    if reply is None:
        reply, steps = await _rule_router(tools, message)
    party.agent_log = (party.agent_log or []) + [
        {"role": "user", "name": caller.name, "text": message, "at": clock.now().isoformat()},
        {"role": "agent", "text": reply, "actions": tools.actions, "at": clock.now().isoformat()}]
    db.commit()
    return {"reply": reply, "actions": tools.actions, "tool_calls": steps,
            "bill": party_svc.bill(db, party) if party.restaurant_id else None}


async def tool_loop(llm: LLM, msgs: list[dict], schemas: list[dict], run, temperature: float = 0.0) -> tuple[str | None, list]:
    """Let the model call tools until it answers. Returns (answer, tool calls made); answer is None if it never stops."""
    steps = []
    for _ in range(MAX_STEPS):
        out = await llm.chat(msgs, tools=schemas, temperature=temperature)
        calls = out.get("tool_calls") or []
        if not calls:
            return (out.get("content") or "").strip(), steps
        msgs.append({"role": "assistant", "content": out.get("content") or "", "tool_calls": calls})
        for call in calls:
            fn = call["function"]["name"]
            try:
                args = json.loads(call["function"].get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {}
            res = await run(fn, args)
            steps.append({"tool": fn, "args": args, "result": res})
            msgs.append({"role": "tool", "tool_call_id": call["id"], "name": fn,
                         "content": json.dumps(res, ensure_ascii=False, default=str)[:6000]})
    return None, steps


async def _llm_loop(llm: LLM, tools: PartyTools, party: Party, caller: User, message: str):
    ctx = {"restaurant": party.candidates and next((c["name"] for c in party.candidates
                                                     if c["restaurant_id"] == party.restaurant_id), None),
           "members": [{"name": m.user.name, "dish": m.items[0]["name"] if m.items else None,
                        "veg": m.diet.get("veg"), "budget": m.budget / 100} for m in party.members if not m.dropped],
           "constraints": party.constraints.get("chips"), "caller": caller.name, "status": party.status}
    msgs = [{"role": "system", "content": SYSTEM},
            {"role": "system", "content": "Party state: " + json.dumps(ctx, ensure_ascii=False)},
            *[{"role": "assistant" if e["role"] == "agent" else "user", "content": e["text"]}
              for e in (party.agent_log or [])[-6:]],
            {"role": "user", "content": message}]
    reply, steps = await tool_loop(llm, msgs, TOOLS, tools.run)
    return "I've made the changes above." if reply is None else reply or "Done.", steps


async def _rule_router(tools: PartyTools, message: str):
    t = message.lower().strip()
    steps = []
    m = re.search(r"(?:swap|change|switch|give|make)\s+(\w+)(?:'s)?\s+(?:dish\s+)?(?:to|with|for|into)?\s*(.+)", t)
    if m and m.group(1) not in ("the", "my", "it"):
        res = await tools.run("swap_pick", {"member": m.group(1), "want": m.group(2)})
        steps.append({"tool": "swap_pick", "result": res})
        if res.get("ok"):
            return f"Done: {res['member']} now gets {res['new_dish']} (₹{int(res['price'])}) and pays ₹{int(res['member_now_pays'])}.", steps
        return res.get("reason") or res.get("error", "I couldn't change that."), steps
    if "deal" in t or "offer" in t:
        res = await tools.run("live_deals", {})
        steps.append({"tool": "live_deals", "result": res})
        if not res["deals"]:
            return "No flash deals are live right now. They start around 9:15 PM.", steps
        d = res["deals"][0]
        return f"{d['dish']} is ₹{int(d['price'])} (was ₹{int(d['was'])}), {d['left']} left.", steps
    m = re.search(r"(?:budget|₹|rs\.?)\s*(\d{2,4})", t)
    if m and ("each" in t or "per" in t or "budget" in t):
        res = await tools.run("update_constraints", {"budget_per_head": int(m.group(1))})
        steps.append({"tool": "update_constraints", "result": res})
        return f"Updated the budget to ₹{m.group(1)} each. Options now: {', '.join(res.get('options', []))}.", steps
    m = re.search(r"(?:picks|suggest|what should)\s+(?:for\s+)?(\w+)", t)
    if m:
        res = await tools.run("get_picks", {"member": m.group(1)})
        steps.append({"tool": "get_picks", "result": res})
        if "picks" in res:
            return "; ".join(f"{p['slot']}: {p['name']} ₹{int(p['deal_price'] or p['price'])}" for p in res["picks"]), steps
        return res.get("error", "I couldn't find that member."), steps
    return ("I can swap someone's dish (\"swap Aman to something spicy\"), change the budget "
            "(\"make it ₹250 each\"), or show live deals."), steps
