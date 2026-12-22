"""Group feasibility solver.

Each member slot needs one diet-safe dish at or under their budget, and the group
total must fit the total budget. Slots are independent given the per-head budget,
so taking the cheapest compliant dish per slot is an exact check (no ILP needed);
a restaurant that fails is dropped before the LLM ever sees it, so the agent
cannot recommend an impossible option.
"""
from __future__ import annotations

from app.services.agent.parser import Constraints


def member_slots(c: Constraints, members: list[dict] | None = None) -> list[dict]:
    """Known members first (their own diet and budget), then placeholder slots from the constraints."""
    slots = []
    for m in members or []:
        slots.append({"name": m.get("name"), "veg": bool(m.get("diet", {}).get("veg")), "jain": bool(m.get("diet", {}).get("jain")),
                      "no_egg": c.no_egg or bool(m.get("diet", {}).get("no_egg")), "budget": m.get("budget") or c.per_head()})
    known_veg = sum(s["veg"] for s in slots)
    known_jain = sum(s["jain"] for s in slots)
    need_veg = max(0, c.veg_count - known_veg)
    need_jain = max(0, c.jain_count - known_jain)
    while len(slots) < c.size:
        jain = need_jain > 0
        veg = need_veg > 0 or jain
        need_jain -= int(jain)
        need_veg -= int(veg)
        slots.append({"name": f"Guest {len(slots) + 1}", "veg": veg, "jain": jain, "no_egg": c.no_egg, "budget": c.per_head()})
    return slots


def ok_for(d: dict, s: dict) -> bool:
    if s["veg"] and not d.get("is_veg"):
        return False
    if s["jain"] and not d.get("is_jain", "jain" in (d.get("tags") or [])):
        return False
    if s["no_egg"] and "egg" in (d.get("tags") or []):
        return False
    return d.get("in_stock", True) and float(d.get("price", 0)) <= s["budget"]


def solve_group(menu: list[dict], c: Constraints, members: list[dict] | None = None) -> dict:
    """menu items: {id, name, price (rupees), is_veg, is_jain, tags}. Returns feasibility + a cheapest assignment."""
    # side dishes and drinks don't count as a meal
    mains = [d for d in menu if not set(d.get("tags") or []) & {"drink", "side", "bread", "dessert", "snack"}]
    if menu and not mains:
        return {"feasible": False, "reason": "Only sides and desserts here"}
    slots = member_slots(c, members)
    assignment, total = [], 0
    for s in slots:
        ok = [d for d in mains if ok_for(d, s)]
        if not ok:
            return {"feasible": False, "failed_slot": s, "reason": f"No {'Jain' if s['jain'] else 'veg' if s['veg'] else ''} "
                    f"dish under ₹{s['budget']}".replace("  ", " ")}
        best = min(ok, key=lambda d: float(d["price"]))
        assignment.append({"slot": s["name"], "dish": best["name"], "price": float(best["price"])})
        total += float(best["price"])
    if total > c.total():
        return {"feasible": False, "reason": f"Cheapest combo is ₹{int(total)}, over the ₹{c.total()} budget"}
    veg = [d for d in mains if d.get("is_veg")]
    affordable = [d for d in mains if float(d["price"]) <= c.per_head()]
    return {
        "feasible": True, "min_total": int(total), "assignment": assignment,
        "veg_dishes": len([d for d in veg if float(d["price"]) <= c.per_head()]),
        "affordable_dishes": len(affordable),
        "avg_price": int(sum(float(d["price"]) for d in affordable) / max(1, len(affordable))),
        "reason": f"All {c.size} of you can eat here under ₹{c.per_head()}",
    }
