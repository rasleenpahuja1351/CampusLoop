"""One object that serves every model, with a rule-based fallback for each.

Used two ways:
  * in-process by the backend (ML_MODE=local, the simplest free deployment), or
  * behind ml/service.py on Hugging Face Spaces (ML_MODE=remote).
"""
from __future__ import annotations

import json
import logging
from functools import cached_property
from pathlib import Path

import numpy as np

from ml.paths import ARTIFACTS, DATA

log = logging.getLogger("campusloop.ml")


class MLEngine:
    def __init__(self, artifacts: Path = ARTIFACTS, data: Path = DATA):
        self.artifacts, self.data = artifacts, data

    # Lazy loading keeps startup fast on free hosts; failures fall back to rules.
    @cached_property
    def rec(self):
        try:
            from ml.recommender import Recommender
            return Recommender(self.artifacts, self.data)
        except Exception as e:  # noqa: BLE001
            log.warning("SASRec unavailable, using popularity fallback: %s", e)
            return None

    @cached_property
    def leftover(self):
        try:
            from ml.forecast.leftover import LeftoverForecaster
            return LeftoverForecaster(self.artifacts, self.data)
        except Exception as e:  # noqa: BLE001
            log.warning("Leftover model unavailable: %s", e)
            return None

    @cached_property
    def demand(self):
        try:
            from ml.forecast.window_demand import WindowDemand
            return WindowDemand(self.artifacts, self.data)
        except Exception as e:  # noqa: BLE001
            log.warning("Window demand model unavailable: %s", e)
            return None

    # ------------------------------------------------------------- endpoints
    def rec_picks(self, history: list[str], menu: list[dict], budget: float, diet: dict | None = None,
                  deal_dishes: list[dict] | None = None, hostel_id: str | None = None, taste: dict | None = None,
                  hour: int = 21) -> dict:
        if self.rec:
            return self.rec.picks(history, menu, budget, diet, deal_dishes, hostel_id, taste, hour)
        return _fallback_picks(menu, budget, diet or {})

    def group_fit(self, members: list[dict], restaurants: list[dict]) -> list[dict]:
        if self.rec:
            return self.rec.group_fit(members, restaurants)
        return _fallback_group_fit(members, restaurants)

    def forecast_leftovers(self, restaurant_id: str, date: str, today_rows: list[dict] | None = None,
                           calendar_row: dict | None = None) -> list[dict]:
        if not self.leftover:
            return []
        import pandas as pd
        today = pd.DataFrame(today_rows) if today_rows else None
        return self.leftover.predict(restaurant_id, date, today, calendar_row)

    def forecast_discount(self, predicted_units: float, time_left_min: float, restaurant_max: float | None = None) -> dict:
        if self.leftover:
            return self.leftover.discount(predicted_units, time_left_min, restaurant_max)
        from ml.forecast.leftover import suggest_discount
        return suggest_discount(predicted_units, time_left_min, None, restaurant_max=restaurant_max)

    def window_demand(self, zone_id: str, date: str, flags: dict | None = None) -> dict:
        if self.demand:
            return self.demand.predict(zone_id, date, flags)
        return {"zone_id": zone_id, "date": date, "slots": [], "best": None}

    def match_deal(self, deal_dish: dict, users: list[dict], cap: int = 200) -> list[dict]:
        if self.rec:
            return self.rec.match_deal(deal_dish, users, cap)
        return [{"user_id": u["user_id"], "score": 0.5} for u in users
                if not u.get("is_veg") or deal_dish.get("is_veg")][:cap]

    def zones(self, hostels: list[dict], eps_m: float = 400, min_samples: int = 2) -> dict:
        from ml.zones.dbscan import build_zones
        return build_zones(hostels, eps_m, min_samples)

    def metrics(self) -> dict:
        out = {}
        for name in ("sasrec", "leftover", "window_demand"):
            p = self.artifacts / f"{name}_metrics.json"
            if p.exists():
                m = json.loads(p.read_text())
                m.pop("history", None)
                out[name] = m
        return out


def _fallback_picks(menu, budget, diet):
    ok = [m for m in menu if float(m.get("price", 0)) <= budget and (not diet.get("veg") or m.get("is_veg"))]
    ok.sort(key=lambda m: -float(m.get("popularity", 0)))
    slots = ["favourite", "similar", "budget", "new"]
    return {"mode": "fallback", "picks": [
        {"slot": s, "dish_id": m.get("id"), "name": m.get("name"), "price": m.get("price"), "is_veg": m.get("is_veg"),
         "score": 0.5, "reason": "Popular with students"} for s, m in zip(slots, ok)]}


def _fallback_group_fit(members, restaurants):
    out = []
    for r in restaurants:
        ok = all(any(float(d.get("price", 0)) <= m.get("budget", 1e9) and (not m.get("diet", {}).get("veg") or d.get("is_veg"))
                     for d in r.get("menu", [])) for m in members)
        out.append({"restaurant_id": r["id"], "name": r.get("name"), "score": float(r.get("rating", 4)) / 5 if ok else 0,
                    "excluded": not ok, "reason": "Everyone has a dish within budget" if ok else None, "at_risk": []})
    return sorted(out, key=lambda x: -x["score"])


_engine: MLEngine | None = None


def get_engine() -> MLEngine:
    global _engine
    if _engine is None:
        _engine = MLEngine()
    return _engine
