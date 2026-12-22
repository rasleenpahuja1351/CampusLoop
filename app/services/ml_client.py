"""ML access: in-process engine (ML_MODE=local) or the HF Space (ML_MODE=remote).
Remote calls fall back to the local engine if the Space is asleep or down."""
from __future__ import annotations

import logging
from typing import Any

import httpx

from app.config import settings

log = logging.getLogger("campusloop.ml_client")


class MLClient:
    def __init__(self):
        self._local = None

    @property
    def local(self):
        if self._local is None:
            from ml.engine import get_engine
            self._local = get_engine()
        return self._local

    def _remote(self, path: str, body: dict) -> Any | None:
        if settings.ml_mode != "remote" or not settings.ml_service_url:
            return None
        try:
            r = httpx.post(settings.ml_service_url.rstrip("/") + path, json=body, timeout=15,
                           headers={"X-ML-Token": settings.ml_service_token} if settings.ml_service_token else {})
            r.raise_for_status()
            return r.json()
        except Exception as e:  # noqa: BLE001
            log.warning("ML service %s failed (%s); using local engine", path, e)
            return None

    def picks(self, history, menu, budget, diet=None, deal_dishes=None, hostel_id=None, taste=None, hour=21) -> dict:
        body = {"history": history, "menu": menu, "budget": budget, "diet": diet or {}, "deal_dishes": deal_dishes,
                "hostel_id": hostel_id, "taste": taste, "hour": hour}
        return self._remote("/rec/picks", body) or self.local.rec_picks(**body)

    def group_fit(self, members, restaurants) -> list[dict]:
        r = self._remote("/rec/group_fit", {"members": members, "restaurants": restaurants})
        return r["results"] if r else self.local.group_fit(members, restaurants)

    def leftovers(self, restaurant_id, date, today_rows=None) -> list[dict]:
        r = self._remote("/forecast/leftovers", {"restaurant_id": restaurant_id, "date": date, "today_rows": today_rows})
        return r["dishes"] if r else self.local.forecast_leftovers(restaurant_id, date, today_rows)

    def discount(self, predicted_units, time_left_min, restaurant_max=None) -> dict:
        body = {"predicted_units": predicted_units, "time_left_min": time_left_min, "restaurant_max": restaurant_max}
        return self._remote("/forecast/discount", body) or self.local.forecast_discount(**body)

    def window_demand(self, zone_id, date, flags=None) -> dict:
        body = {"zone_id": zone_id, "date": date, "flags": flags}
        return self._remote("/forecast/window_demand", body) or self.local.window_demand(**body)

    def match_deal(self, deal_dish, users, cap=200) -> list[dict]:
        r = self._remote("/match/deal", {"deal_dish": deal_dish, "users": users, "cap": cap})
        return r["users"] if r else self.local.match_deal(deal_dish, users, cap)

    def zones(self, hostels) -> dict:
        return self._remote("/zones", {"hostels": hostels}) or self.local.zones(hostels)

    def metrics(self) -> dict:
        if settings.ml_mode == "remote" and settings.ml_service_url:
            try:
                return httpx.get(settings.ml_service_url.rstrip("/") + "/metrics", timeout=10).json()
            except Exception:  # noqa: BLE001
                pass
        return self.local.metrics()


ml = MLClient()
