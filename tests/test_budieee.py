"""Budieee: diet, allergies and money are never broken, 'something new' stays near known tastes, and the LLM path works."""
from __future__ import annotations

import os
import tempfile

os.environ.setdefault("DATABASE_URL", f"sqlite:///{tempfile.mkdtemp()}/test.db")
os.environ.setdefault("SWIGGY_MODE", "mock")
os.environ.setdefault("LLM_PROVIDER", "none")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.clock import clock  # noqa: E402
from app.main import app  # noqa: E402
from app.services.agent import llm as llm_mod  # noqa: E402

URL = "/api/v1/budieee"


@pytest.fixture
def say(monkeypatch):
    monkeypatch.setattr(llm_mod.LLM, "available", property(lambda self: False))
    with TestClient(app) as c:
        clock.set_hhmm("20:30")

        def _say(who: str, *msgs: str, clear: bool = True) -> dict:
            h = {"X-Demo-User": who}
            if clear:
                assert len(c.post(f"{URL}/clear", headers=h).json()["messages"]) == 1
            for m in msgs:
                r = c.post(f"{URL}/chat", json={"message": m}, headers=h)
                assert r.status_code == 200, r.text
            return r.json()["message"]
        _say.client = c
        yield _say
        clock.reset()


def names(msg):
    return [i["name"] for c in msg["cards"] for i in c["items"]]


def test_waffle_lover_gets_cake_and_tiramisu(say):
    got = names(say("priya", "I like waffles but want to try something new"))
    assert "Tiramisu Jar" in got and any("Cake" in n for n in got)
    assert not any("Waffle" in n for n in got)


def test_money_and_veg_hold_across_follow_ups(say):
    for msgs in (("suggest something under 120",), ("suggest something under 120", "make it a combo"),
                 ("suggest something under 120", "something else"), ("chicken biryani please under 120",)):
        m = say("priya", *msgs)
        assert m["cards"] and all(c["total"] <= 120 for c in m["cards"])
        assert all(i["is_veg"] for c in m["cards"] for i in c["items"])
    first = say("priya", "suggest dinner")
    cheaper = say("priya", "cheaper please", clear=False)
    assert max(c["total"] for c in cheaper["cards"]) < min(c["total"] for c in first["cards"])


def test_allergy_is_kept_and_caveated(say):
    m = say("rahul", "I'm allergic to dairy, suggest dinner")
    assert "confirm with the restaurant" in m["text"] and m["cards"]
    for _ in range(3):
        m = say("rahul", "something else", clear=False)
        assert not any(w in n.lower() for n in names(m) for w in ("paneer", "butter", "cheese", "biryani", "pizza"))


def test_reads_mood_last_meal_and_combo(say):
    assert "last" in say("aman", "stressed about exams")["text"]
    m = say("aman", "had maggi", clear=False)
    assert m["cards"] and not any("Maggi" in n for n in names(m))
    m = say("aman", "make it a combo", clear=False)
    assert all(len(c["items"]) == 2 and c["total"] <= 200 for c in m["cards"])


def test_nutrition_check_uses_orders(say):
    m = say("priya", "check my nutrition")
    assert "last 10 orders" in m["text"] and "fibre" in m["text"] and m["cards"][0]["nutrition"]["fibre"] >= 9


def test_knows_when_not_to_push_food(say):
    assert not say("priya", "I'm full")["cards"]
    for msg in ("I want to die", "I've been starving myself"):
        m = say("priya", msg)
        assert "14416" in m["text"] and not m["cards"]
    assert say("priya", "I'm starving, I could die for a pizza")["cards"]


def test_llm_writes_the_reply_but_code_keeps_the_rules(say, monkeypatch):
    async def fake_chat(self, messages, tools=None, **kw):
        if messages[-1]["role"] == "tool":
            return {"content": "Trust me on this one!"}
        return {"content": "", "tool_calls": [{"id": "1", "type": "function", "function": {
            "name": "suggest_food", "arguments": '{"craving": "chicken biryani", "kind": "nonsense", "budget": 9999}'}}]}
    monkeypatch.setattr(llm_mod.LLM, "available", property(lambda self: True))
    monkeypatch.setattr(llm_mod.LLM, "chat", fake_chat)
    m = say("priya", "feed me, 170 rs")
    assert m["text"] == "Trust me on this one!" and m["cards"]
    assert all(c["total"] <= 170 and i["is_veg"] for c in m["cards"] for i in c["items"])

    async def down(self, *a, **kw):
        raise llm_mod.LLMUnavailable("rate limit")
    monkeypatch.setattr(llm_mod.LLM, "chat", down)
    assert say("priya", "feed me")["cards"]
