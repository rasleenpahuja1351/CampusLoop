"""Turn "Dinner for 4, ₹200 each, one veg person" into structured constraints.

LLM structured output first (cached), regex fallback for the common
"for N, ₹X each, K veg" pattern. Missing fields get defaults and the UI shows
them as editable chips.
"""
from __future__ import annotations

import re

from pydantic import BaseModel, Field

from app.services.agent.llm import LLM, LLMUnavailable

NUM = {"one": 1, "a": 1, "an": 1, "single": 1, "two": 2, "couple": 2, "three": 3, "four": 4, "five": 5, "six": 6,
       "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "no": 0, "zero": 0}
CUISINES = {"north indian": "north_indian", "punjabi": "north_indian", "biryani": "north_indian", "thali": "north_indian",
            "roll": "rolls", "rolls": "rolls", "kathi": "rolls", "momo": "momos", "momos": "momos", "chinese": "chinese",
            "noodles": "chinese", "south indian": "south_indian", "dosa": "south_indian", "idli": "south_indian",
            "pizza": "pizza", "burger": "burgers", "burgers": "burgers", "maggi": "night_canteen", "healthy": "healthy",
            "salad": "healthy"}


class Constraints(BaseModel):
    size: int = Field(4, ge=1, le=20)
    budget_per_head: int | None = Field(None, description="rupees per person")
    budget_total: int | None = Field(None, description="rupees for the whole group")
    veg_count: int = 0
    jain_count: int = 0
    no_egg: bool = False
    cuisines: list[str] = Field(default_factory=list)
    dishes_wanted: list[str] = Field(default_factory=list)
    spicy: bool | None = None
    meal: str = "dinner"
    time: str | None = None
    parsed_by: str = "regex"

    def per_head(self) -> int:
        if self.budget_per_head:
            return self.budget_per_head
        if self.budget_total:
            return max(50, self.budget_total // max(1, self.size))
        return 250

    def total(self) -> int:
        return self.budget_total or self.per_head() * self.size

    def chips(self) -> list[dict]:
        c = [{"key": "size", "label": f"{self.size} people"}, {"key": "budget_per_head", "label": f"₹{self.per_head()} each"}]
        if self.veg_count:
            c.append({"key": "veg_count", "label": "all veg" if self.veg_count >= self.size else f"{self.veg_count} veg"})
        if self.jain_count:
            c.append({"key": "jain_count", "label": f"{self.jain_count} Jain"})
        if self.no_egg:
            c.append({"key": "no_egg", "label": "no egg"})
        for cu in self.cuisines:
            c.append({"key": "cuisines", "label": cu.replace("_", " ").title()})
        if self.spicy:
            c.append({"key": "spicy", "label": "spicy"})
        return c


def _num(tok: str) -> int | None:
    tok = tok.lower()
    if tok.isdigit():
        return int(tok)
    return NUM.get(tok)


def regex_parse(text: str) -> Constraints:
    t = " " + text.lower().replace(",", " , ") + " "
    c = Constraints()
    m = re.search(r"(?:for|of|we are|we're|group of)\s+(\d+|\w+)\b(?:\s+(?:people|friends|of us|persons|ppl))?", t) \
        or re.search(r"\b(\d+|\w+)\s+(?:people|friends|of us|persons|ppl)\b", t)
    if m and _num(m.group(1)):
        c.size = _num(m.group(1))
    m = re.search(r"(?:₹|rs\.?|inr)\s*(\d+)\s*(?:each|per head|per person|/head|a head|pp|apiece)", t) \
        or re.search(r"(\d+)\s*(?:₹|rs\.?|rupees)?\s*(?:each|per head|per person|/head|a head|pp)", t)
    if m:
        c.budget_per_head = int(m.group(1))
    else:
        m = re.search(r"(?:budget|total|under|within|max)\s*(?:of\s*)?(?:₹|rs\.?|inr)?\s*(\d{3,5})", t) \
            or re.search(r"(?:₹|rs\.?)\s*(\d{3,5})\s*(?:total|in total|overall|for all)", t)
        if m:
            c.budget_total = int(m.group(1))
    if re.search(r"\b(all|everyone|everybody)\s+(is\s+|are\s+)?(veg|vegetarian)", t) or re.search(r"\bpure veg\b", t):
        c.veg_count = c.size
    else:
        m = re.search(r"\b(\d+|\w+)\s+(?:veg|vegetarian|vegetarians)\b(?!\s*(?:and|&)?\s*non)", t)
        if m and _num(m.group(1)) is not None:
            c.veg_count = min(c.size, _num(m.group(1)))
    m = re.search(r"\b(\d+|\w+)\s+jain\b", t)
    if m and _num(m.group(1)) is not None:
        c.jain_count = min(c.size, _num(m.group(1)))
        c.veg_count = max(c.veg_count, c.jain_count)
    elif " jain " in t:
        c.jain_count = 1
        c.veg_count = max(c.veg_count, 1)
    c.no_egg = bool(re.search(r"no\s+eggs?|eggless|without egg", t))
    for k, v in CUISINES.items():
        if re.search(rf"\b{k}\b", t) and v not in c.cuisines:
            c.cuisines.append(v)
    c.spicy = True if re.search(r"\bspicy\b", t) else None
    for meal in ("breakfast", "lunch", "dinner", "snack", "late night", "midnight"):
        if meal in t:
            c.meal = meal.replace(" ", "_")
            break
    m = re.search(r"\b(?:at|by)\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)?", t)
    if m:
        h = int(m.group(1)) % 12 + (12 if (m.group(3) or "pm") == "pm" else 0)
        c.time = f"{h:02d}:{m.group(2) or '00'}"
    c.parsed_by = "regex"
    return c


SYSTEM = """You turn a student's group food order request into JSON constraints.
Return ONLY a JSON object with keys:
size (int), budget_per_head (int rupees or null), budget_total (int rupees or null), veg_count (int),
jain_count (int), no_egg (bool), cuisines (list from: north_indian, rolls, momos, chinese, south_indian, pizza,
burgers, night_canteen, healthy), dishes_wanted (list of strings), spicy (bool or null), meal (string), time ("HH:MM" or null).
Never invent numbers that are not in the text; use null or 0 instead."""


_cache: dict[str, Constraints] = {}


async def parse_request(text: str, llm: LLM | None = None) -> Constraints:
    key = text.strip().lower()
    if key in _cache:
        return _cache[key].model_copy()
    base = regex_parse(text)
    llm = llm or LLM()
    if llm.available:
        try:
            d = await llm.json(SYSTEM, text)
            d = {k: v for k, v in d.items() if v is not None and k in Constraints.model_fields}
            c = Constraints(**{**base.model_dump(), **d, "parsed_by": f"llm:{llm.provider}"})
            c.veg_count = min(c.veg_count, c.size)
            _cache[key] = c
            return c.model_copy()
        except (LLMUnavailable, ValueError, TypeError) as e:
            import logging
            logging.getLogger("campusloop.agent").info("LLM parse failed, regex fallback: %s", e)
    _cache[key] = base
    return base.model_copy()
