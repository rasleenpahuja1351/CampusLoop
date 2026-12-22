"""ML service (internal). Deploy as a Hugging Face Docker Space (CPU, free).

Endpoints (from the implementation plan):
  POST /rec/picks            4 dishes with slot and reason
  POST /rec/group_fit        score per restaurant + who is at risk
  POST /forecast/leftovers   per-dish quantity with p10 and p90
  POST /forecast/discount    discount percent
  POST /forecast/window_demand  expected joiners per 20-minute slot
  POST /match/deal           ranked users to alert, capped at 200
plus POST /zones and GET /metrics, /health.
"""
from __future__ import annotations

import os
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from ml.engine import get_engine

app = FastAPI(title="CampusLoop ML service", version="1.0.0")
TOKEN = os.environ.get("ML_SERVICE_TOKEN", "")


def auth(x_ml_token: str | None = Header(default=None)):
    if TOKEN and x_ml_token != TOKEN:
        raise HTTPException(401, "bad ML token")


class PicksIn(BaseModel):
    user_id: str | None = None
    history: list[str] = Field(default_factory=list, description="dish ids, oldest first")
    menu: list[dict[str, Any]]
    budget: float
    diet: dict[str, Any] = Field(default_factory=dict)
    deal_dishes: list[dict[str, Any]] | None = None
    hostel_id: str | None = None
    taste: dict[str, Any] | None = None
    hour: int = 21


class GroupFitIn(BaseModel):
    members: list[dict[str, Any]]
    restaurants: list[dict[str, Any]]


class LeftoverIn(BaseModel):
    restaurant_id: str
    date: str
    today_rows: list[dict[str, Any]] | None = None
    calendar_row: dict[str, Any] | None = None


class DiscountIn(BaseModel):
    predicted_units: float
    time_left_min: float
    price: float | None = None
    restaurant_max: float | None = None


class DemandIn(BaseModel):
    zone_id: str
    date: str
    flags: dict[str, Any] | None = None


class MatchIn(BaseModel):
    deal_dish: dict[str, Any]
    users: list[dict[str, Any]]
    cap: int = 200


class ZonesIn(BaseModel):
    hostels: list[dict[str, Any]]
    eps_m: float = 400
    min_samples: int = 2


@app.get("/health")
def health():
    e = get_engine()
    return {"ok": True, "sasrec": e.rec is not None, "leftover": e.leftover is not None, "window_demand": e.demand is not None}


@app.post("/rec/picks", dependencies=[Depends(auth)])
def picks(b: PicksIn):
    return get_engine().rec_picks(b.history, b.menu, b.budget, b.diet, b.deal_dishes, b.hostel_id, b.taste, b.hour)


@app.post("/rec/group_fit", dependencies=[Depends(auth)])
def group_fit(b: GroupFitIn):
    return {"results": get_engine().group_fit(b.members, b.restaurants)}


@app.post("/forecast/leftovers", dependencies=[Depends(auth)])
def leftovers(b: LeftoverIn):
    return {"restaurant_id": b.restaurant_id, "date": b.date,
            "dishes": get_engine().forecast_leftovers(b.restaurant_id, b.date, b.today_rows, b.calendar_row)}


@app.post("/forecast/discount", dependencies=[Depends(auth)])
def discount(b: DiscountIn):
    return get_engine().forecast_discount(b.predicted_units, b.time_left_min, b.restaurant_max)


@app.post("/forecast/window_demand", dependencies=[Depends(auth)])
def window_demand(b: DemandIn):
    return get_engine().window_demand(b.zone_id, b.date, b.flags)


@app.post("/match/deal", dependencies=[Depends(auth)])
def match_deal(b: MatchIn):
    return {"users": get_engine().match_deal(b.deal_dish, b.users, b.cap)}


@app.post("/zones", dependencies=[Depends(auth)])
def zones(b: ZonesIn):
    return get_engine().zones(b.hostels, b.eps_m, b.min_samples)


@app.get("/metrics")
def metrics():
    return get_engine().metrics()
