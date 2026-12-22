"""End-to-end demo flow on the mock Swiggy client, no LLM key, simulated payments.

    pytest -q
"""
from __future__ import annotations

import os
import tempfile

os.environ.setdefault("DATABASE_URL", f"sqlite:///{tempfile.mkdtemp()}/test.db")
os.environ.setdefault("SWIGGY_MODE", "mock")
os.environ.setdefault("LLM_PROVIDER", "none")
os.environ.setdefault("RAZORPAY_KEY_ID", "")
os.environ.setdefault("DEMO_MODE", "true")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.clock import clock  # noqa: E402
from app.main import app  # noqa: E402

API = "/api/v1"
H = {n: {"X-Demo-User": n} for n in ("rahul", "priya", "aman", "sneha")}


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client:
        clock.set_hhmm("20:30")
        yield client
        clock.reset()


def test_parser_regex():
    from app.services.agent.parser import regex_parse
    k = regex_parse("Dinner for 4, ₹200 each, one veg person")
    assert (k.size, k.budget_per_head, k.veg_count, k.meal) == (4, 200, 1, "dinner")
    k = regex_parse("6 friends, budget 1200 total, all veg, no egg, momos")
    assert (k.size, k.budget_total, k.veg_count, k.no_egg) == (6, 1200, 6, True) and "momos" in k.cuisines


def test_bill_split_matches_screen():
    from app.money import shared_fees, split_bill
    food = [("rahul", 22000), ("priya", 14000), ("aman", 18000), ("sneha", 12000)]
    fees = shared_fees(sum(f for _, f in food))
    assert fees["total"] == 8000  # ₹40 delivery + ₹40 taxes & charges
    s = split_bill(food, fees["total"], "rahul")
    assert [s[k]["total"] for k, _ in food] == [24000, 16000, 20000, 14000]


def test_party_split_end_to_end(c):
    r = c.post(f"{API}/party/plan", json={"text": "Dinner for 4, ₹200 each, one veg person"}, headers=H["rahul"])
    assert r.status_code == 200, r.text
    p = r.json()
    assert len(p["candidates"]) == 3 and p["constraints"]["size"] == 4
    assert all("All 4 of you can eat here under ₹200" == x["reason"] for x in p["candidates"])
    pid = p["id"]
    rid = next((x["restaurant_id"] for x in p["candidates"] if x["name"] == "Punjabi Dhaba"), p["candidates"][0]["restaurant_id"])
    p = c.post(f"{API}/party/{pid}/choose", json={"restaurant_id": rid}, headers=H["rahul"]).json()
    code = p["share"]["share_code"]
    assert c.get(f"{API}/party/join/{code}").json()["party_id"] == pid
    for n in ("priya", "aman", "sneha"):
        j = c.post(f"{API}/party/{pid}/join", json={"consent_history": True}, headers=H[n])
        assert j.status_code == 200, j.text
        picks = j.json()["picks"]
        assert 3 <= len(picks) <= 4
        slots = {x["slot"] for x in picks}
        assert "favourite" in slots
        if n in ("priya", "aman", "sneha"):
            menu = c.get(f"{API}/party/{pid}/menu", headers=H[n]).json()["items"]
            veg = {m["id"] for m in menu if m["is_veg"]}
            assert all(x["dish_id"] in veg for x in picks), "veg members only get veg picks"
    for n in ("rahul", "priya", "aman", "sneha"):
        mp = c.get(f"{API}/party/{pid}/picks", headers=H[n]).json()
        b = c.post(f"{API}/party/{pid}/pick", json={"dish_id": mp["picks"][0]["dish_id"]}, headers=H[n])
        assert b.status_code == 200, b.text
    bill = c.get(f"{API}/party/{pid}/bill").json()
    assert bill["member_count"] == 4
    assert sum(r["total"] for r in bill["rows"]) == bill["group_total"]
    # agent follow-up without an LLM key goes through the rule router
    chat = c.post(f"{API}/party/{pid}/chat", json={"message": "swap Aman to something spicy"}, headers=H["rahul"]).json()
    assert "Aman" in chat["reply"]
    # pay: everyone pays their share; the last payment places the (simulated) order
    last = None
    for n in ("rahul", "priya", "aman", "sneha"):
        pay = c.post(f"{API}/party/{pid}/pay", headers=H[n])
        assert pay.status_code == 200, pay.text
        last = c.post(f"{API}/payments/verify", json={"razorpay_order_id": pay.json()["razorpay_order_id"],
                                                     "razorpay_payment_id": "pay_test"}, headers=H[n]).json()
    assert last["all_paid"] and last["order"]["orders"][0]["simulated"] is True
    st = c.get(f"{API}/party/{pid}").json()
    assert st["status"] == "ordered"
    assert c.get(f"{API}/party/{pid}/track").json()["orders"][0]["orderStatus"] == "ORDER_CONFIRMED"


def test_flash_deals_and_combos(c):
    ev = c.post(f"{API}/admin/demo/evening", headers=H["rahul"])
    assert ev.status_code == 200, ev.text
    sugg = c.get(f"{API}/admin/deals/suggested", headers=H["rahul"]).json()["deals"]
    pd = [d for d in sugg if d["restaurant"]["name"] == "Punjabi Dhaba"]
    assert pd and pd[0]["dish"]["name"] == "Paneer Kathi Roll" and 11 <= pd[0]["predicted_qty"] <= 18
    assert "Punjabi Dhaba: ~" in pd[0]["alert_text"]
    deals = c.get(f"{API}/deals", headers=H["priya"]).json()["deals"]
    assert any(d["dish"]["name"] == "Paneer Kathi Roll" for d in deals)
    # no ops panel: other restaurants' suggested deals are confirmed automatically and go live too
    assert len({d["restaurant"]["name"] for d in deals}) > 1, deals
    deal = next(d for d in deals if d["dish"]["name"] == "Paneer Kathi Roll")
    assert deal["discount_pct"] <= 60
    q = c.get(f"{API}/deals/{deal['id']}/quote", headers=H["priya"]).json()
    co = c.post(f"{API}/deals/{deal['id']}/checkout", headers=H["priya"])
    assert co.status_code == 200, co.text
    paid = c.post(f"{API}/payments/{co.json()['payment']['razorpay_order_id']}/demo-paid", headers=H["priya"]).json()
    assert paid["ok"] and q["you_save"] > 0
    # windows: the zone of Hostel B has a window open; join and see the fee drop
    ws = c.get(f"{API}/windows", headers=H["priya"]).json()["windows"]
    assert ws
    w = next(x for x in ws if x["status"] == "open")
    c.post(f"{API}/windows/{w['id']}/join", headers=H["priya"])
    v = c.post(f"{API}/admin/demo/bots", params={"window_id": w["id"], "n": 8}, headers=H["rahul"]).json()["window"]
    assert v["joined_count"] >= 9 and v["fee_per_person"] == 1300  # flat ₹13 handling fee
    feed = c.get(f"{API}/feed", headers=H["priya"]).json()
    assert feed["popular_tonight"] and "me" in feed
    assert c.get(f"{API}/leaderboard").json()["leaderboard"]
    # Party Pack while deals are live
    p = c.post(f"{API}/party/plan", json={"text": "Party for 6, ₹200 each, 2 veg"}, headers=H["rahul"]).json()
    rid = next((x["restaurant_id"] for x in p["candidates"] if x["name"] == "Punjabi Dhaba"), p["candidates"][0]["restaurant_id"])
    c.post(f"{API}/party/{p['id']}/choose", json={"restaurant_id": rid}, headers=H["rahul"])
    packs = c.get(f"{API}/party-packs", params={"party_id": p["id"]}).json()["packs"]
    assert isinstance(packs, list)


def test_home_models_and_onboarding(c):
    assert c.get(f"{API}/home", headers=H["priya"]).json()["cards"]["flash_deals"]["count"] >= 1
    m = c.get(f"{API}/admin/models", headers=H["rahul"]).json()
    assert m["metrics"]["sasrec"]["test"]["menu_hr@4"] > m["metrics"]["sasrec"]["test"]["pop_menu_hr@4"]
    g = c.post(f"{API}/auth/guest", json={"name": "Judge"}).json()
    hdr = g["header"]
    assert c.get(f"{API}/onboarding/questions").json()["questions"]
    u = c.post(f"{API}/onboarding/answers", json={"is_veg": True, "spice_level": 2, "budget_band": 150}, headers=hdr).json()
    assert u["diet"]["veg"] is True


def test_realtime_websocket(c):
    p = c.post(f"{API}/party/plan", json={"text": "lunch for 2, 300 each"}, headers=H["sneha"]).json()
    with c.websocket_connect(f"{API}/ws/party:{p['id']}") as ws:
        c.post(f"{API}/party/{p['id']}/choose", json={"restaurant_id": p["candidates"][0]["restaurant_id"]},
               headers=H["sneha"])
        events = {ws.receive_json()["event"] for _ in range(2)}
        assert events & {"status", "picks_ready"}


def test_pool_cod_and_dues(c):
    w = c.post(f"{API}/windows/start", headers=H["sneha"]).json()
    assert w["status"] == "open" and w["fee_per_person"] == 1300 and w["pool"]["target"] == 24900
    rid = c.get(f"{API}/windows/{w['id']}/restaurants").json()["restaurants"][0]["id"]
    dish = c.get(f"{API}/restaurants/{rid}/menu").json()["items"][0]["id"]
    o = c.post(f"{API}/windows/{w['id']}/order", headers=H["sneha"],
               json={"restaurant_id": rid, "payment_method": "cod", "items": [{"dish_id": dish}]}).json()
    assert o["payment_method"] == "cod" and o["order_id"]
    x = c.post(f"{API}/windows/orders/{o['window_order_id']}/cancel", headers=H["sneha"]).json()
    assert x["cod"] and x["dues"] == o["to_pay"]
    blocked = c.post(f"{API}/windows/{w['id']}/order", headers=H["sneha"],
                     json={"restaurant_id": rid, "items": [{"dish_id": dish}]})
    assert blocked.status_code == 402
    d = c.post(f"{API}/me/dues/pay", headers=H["sneha"]).json()
    c.post(f"{API}/payments/{d['payment']['razorpay_order_id']}/demo-paid", headers=H["sneha"])
    assert c.get(f"{API}/auth/me", headers=H["sneha"]).json()["dues"] == 0


def test_pool_tiers_rewards_and_sponsors(c):
    w = c.post(f"{API}/windows/start", headers=H["aman"]).json()
    if w["status"] == "scheduled":  # previous pool locked: wait out the cooldown
        c.post(f"{API}/admin/clock", json={"advance_minutes": 6}, headers=H["rahul"])
        w = c.post(f"{API}/windows/start", headers=H["aman"]).json()
    assert w["status"] == "open" and w["pool"]["target"] == 24900 and w["pool"]["max"] == 59900
    rests = c.get(f"{API}/windows/{w['id']}/restaurants").json()["restaurants"]
    assert rests[0]["sponsored"] and rests[0]["sponsor_offer"]
    rest = rests[0]["id"]
    menu = c.get(f"{API}/restaurants/{rest}/menu").json()["items"]
    # a dish (price in rupees) and a count k >= 3 so that k items land between ₹499 and ₹598
    cheap, k = next((m, k) for m in menu for k in range(3, 40) if m["price"] < 249 and 499 <= m["price"] * k < 599)

    def order(user, qty):
        return c.post(f"{API}/windows/{w['id']}/order", headers=H[user], json={"restaurant_id": rest, "payment_method": "cod",
                      "items": [{"dish_id": cheap["id"], "qty": qty}]}).json()
    order("aman", 1)
    assert c.post(f"{API}/windows/{w['id']}/place", headers=H["aman"]).status_code == 409  # below ₹249
    order("sneha", k - 1)  # sneha now has the highest order; group passes ₹499 but stays open below ₹599
    v = c.get(f"{API}/windows/{w['id']}", headers=H["aman"]).json()
    assert v["status"] == "open" and v["pool"]["can_place"] and v["pool"]["tiers"][1]["reached"]
    v = c.post(f"{API}/windows/{w['id']}/place", headers=H["aman"]).json()
    r = v["pool"]["rewards"]
    assert v["status"] == "closed" and r["free_delivery"] and r["dessert"]["name"] == "Sneha" and r["discount"] is None
    nxt = c.post(f"{API}/windows/start", headers=H["aman"]).json()
    assert nxt["id"] != w["id"] and nxt["status"] == "scheduled" and 0 < nxt["seconds_to_open"] <= 300
    # auto-lock with 10% off at ₹599
    c.post(f"{API}/admin/clock", json={"advance_minutes": 6}, headers=H["rahul"])
    w = c.post(f"{API}/windows/start", headers=H["aman"]).json()
    assert w["status"] == "open"
    order("aman", -(-600 // cheap["price"]))
    v = c.get(f"{API}/windows/{w['id']}", headers=H["aman"]).json()
    assert v["status"] == "closed" and v["pool"]["rewards"]["discount"]["pct"] == 10
    assert c.get(f"{API}/admin/sponsorships", headers=H["rahul"]).json()["sponsorships"]


def test_account_settings_and_addresses(c):
    s = c.get(f"{API}/me/settings", headers=H["aman"]).json()
    assert s["sms_reminders"] is True and len(s["addresses"]) == 3
    assert c.post(f"{API}/me/settings", json={"sms_reminders": False}, headers=H["aman"]).json()["sms_reminders"] is False
    first = s["addresses"][0]["id"]
    r = c.put(f"{API}/me/addresses/{first}", json={"label": "Room", "line": "Room 214, Hostel C", "kind": "hostel"}, headers=H["aman"]).json()
    assert r["addresses"][0] == {"id": first, "label": "Room", "line": "Room 214, Hostel C", "kind": "hostel"}
    assert len(c.delete(f"{API}/me/addresses/{first}", headers=H["aman"]).json()["addresses"]) == 2
    assert c.delete(f"{API}/me/addresses/{first}", headers=H["aman"]).status_code == 404
    assert len(c.post(f"{API}/me/addresses", json={"label": "Gym", "line": "Sports complex gate"}, headers=H["aman"]).json()["addresses"]) == 3
    assert c.get(f"{API}/me/settings", headers=H["aman"]).json()["sms_reminders"] is False
    # other students are untouched
    assert c.get(f"{API}/me/settings", headers=H["sneha"]).json()["sms_reminders"] is True
