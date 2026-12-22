"""Hostel window demand: expected orders per zone per 20-minute slot (LightGBM, Poisson).

Slots run from 7:00 PM to 1:00 AM (18 slots). A window opens on the slot with
the highest expected joiners, if at least 6 are expected.

Run:  python -m ml.forecast.window_demand
"""
from __future__ import annotations

import json
import pickle
import time
from datetime import datetime, timedelta
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd

from ml.paths import ARTIFACTS, DATA
from ml.zones.dbscan import build_zones

SLOT_START_HOUR = 19
N_SLOTS = 18
SLOT_MIN = 20
MIN_JOINERS = 6
FEATURES = ["dow", "slot", "exam", "event", "holiday", "rain", "zone_code", "zone_size", "last_week_same_slot",
            "avg_4w_same_slot"]


def slot_of(ts: pd.Series) -> pd.Series:
    """Minutes after 19:00 (wrapping past midnight) // 20; -1 outside the window range."""
    mins = (ts.dt.hour * 60 + ts.dt.minute - SLOT_START_HOUR * 60) % (24 * 60)
    s = mins // SLOT_MIN
    return s.where(s < N_SLOTS, -1)


def slot_label(slot: int) -> str:
    t = datetime(2000, 1, 1, SLOT_START_HOUR) + timedelta(minutes=SLOT_MIN * slot)
    e = t + timedelta(minutes=SLOT_MIN)
    return f"{t.hour % 12 or 12}:{t.minute:02d} – {e.hour % 12 or 12}:{e.minute:02d} {e:%p}"


def build_counts(orders: pd.DataFrame, hostel_zone: dict, cal: pd.DataFrame) -> pd.DataFrame:
    o = orders.copy()
    o["ts"] = pd.to_datetime(o.ordered_at)
    # an order after midnight belongs to the previous evening
    o["evening"] = (o.ts - pd.to_timedelta((o.ts.dt.hour < 6).astype(int), unit="D")).dt.date.astype(str)
    o["slot"] = slot_of(o.ts)
    o = o[o.slot >= 0]
    o["zone"] = o.hostel_id.map(hostel_zone)
    cnt = o.groupby(["zone", "evening", "slot"]).size().rename("n").reset_index()
    zones = sorted(set(hostel_zone.values()))
    grid = pd.MultiIndex.from_product([zones, cal.date.astype(str).tolist(), range(N_SLOTS)],
                                      names=["zone", "evening", "slot"]).to_frame(index=False)
    g = grid.merge(cnt, on=["zone", "evening", "slot"], how="left").fillna({"n": 0})
    return g


def _features(g: pd.DataFrame, cal: pd.DataFrame, zone_codes: dict, zone_sizes: dict) -> pd.DataFrame:
    g = g.copy()
    g["dt"] = pd.to_datetime(g.evening)
    lag = g[["zone", "dt", "slot", "n"]].copy()
    feats = []
    for k in (1, 2, 3, 4):
        t = lag.copy()
        t["dt"] = t.dt + pd.Timedelta(days=7 * k)
        t["k"] = k
        feats.append(t)
    L = pd.concat(feats)
    lw = L[L.k == 1].rename(columns={"n": "last_week_same_slot"}).drop(columns="k")
    avg = L.groupby(["zone", "dt", "slot"]).n.mean().rename("avg_4w_same_slot").reset_index()
    g = g.merge(lw, on=["zone", "dt", "slot"], how="left").merge(avg, on=["zone", "dt", "slot"], how="left")
    c = cal.copy()
    c["evening"] = c.date.astype(str)
    g = g.merge(c[["evening", "exam", "event", "holiday", "rain"]], on="evening", how="left")
    g["dow"] = g.dt.dt.day_of_week
    g["zone_code"] = g.zone.map(zone_codes)
    g["zone_size"] = g.zone.map(zone_sizes)
    return g


def train(data: Path = DATA, out: Path = ARTIFACTS) -> dict:
    t0 = time.time()
    hostels = pd.read_csv(data / "hostels.csv")
    zones = build_zones(hostels.to_dict("records"))
    users = pd.read_csv(data / "users.csv")
    zone_sizes = users.hostel_id.map(zones["hostel_zone"]).value_counts().to_dict()
    zone_codes = {z: i for i, z in enumerate(sorted(zone_sizes))}
    cal = pd.read_csv(data / "calendar.csv")
    orders = pd.read_csv(data / "orders.csv")
    g = build_counts(orders, zones["hostel_zone"], cal[cal.date < cal.date.max()])
    X = _features(g, cal, zone_codes, zone_sizes).dropna(subset=["last_week_same_slot"])
    cutoff = X.dt.max() - pd.Timedelta(days=21)
    tr, te = X[X.dt <= cutoff], X[X.dt > cutoff]
    m = lgb.LGBMRegressor(objective="poisson", n_estimators=300, learning_rate=0.05, num_leaves=15,
                          min_child_samples=30, verbose=-1)
    m.fit(tr[FEATURES], tr.n, categorical_feature=["zone_code"])
    pred = m.predict(te[FEATURES])
    metrics = {"mae": float(np.mean(np.abs(pred - te.n))), "baseline_mae_last_week": float(np.mean(np.abs(te.last_week_same_slot - te.n))),
               "test_rows": int(len(te))}
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "window_demand_lgbm.pkl", "wb") as f:
        pickle.dump({"model": m, "zone_codes": zone_codes, "zone_sizes": zone_sizes}, f)
    (out / "zones.json").write_text(json.dumps(zones, indent=2))
    res = {"model": "window_demand_lgbm", "metrics": metrics, "trained_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
           "train_seconds": round(time.time() - t0, 1)}
    (out / "window_demand_metrics.json").write_text(json.dumps(res, indent=2))
    print(json.dumps(res, indent=2))
    return res


class WindowDemand:
    def __init__(self, artifacts: Path = ARTIFACTS, data: Path = DATA):
        with open(artifacts / "window_demand_lgbm.pkl", "rb") as f:
            b = pickle.load(f)
        self.model, self.zone_codes, self.zone_sizes = b["model"], b["zone_codes"], b["zone_sizes"]
        self.zones = json.loads((artifacts / "zones.json").read_text())
        self.cal = pd.read_csv(data / "calendar.csv")
        orders = pd.read_csv(data / "orders.csv")
        self.counts = build_counts(orders, self.zones["hostel_zone"], self.cal)

    def predict(self, zone_id: str, date: str, flags: dict | None = None) -> dict:
        cal = self.cal
        if flags or date not in set(cal.date.astype(str)):
            dt = pd.to_datetime(date)
            row = {"date": date, "dow": dt.day_of_week, "exam": 0, "event": 0, "holiday": 0, "rain": 0, "temp_c": 20.0}
            row.update(flags or {})
            cal = pd.concat([cal[cal.date != date], pd.DataFrame([row])])
        g = pd.DataFrame({"zone": zone_id, "evening": date, "slot": range(N_SLOTS), "n": 0})
        hist = self.counts[(self.counts.zone == zone_id) & (self.counts.evening != date)]
        X = _features(pd.concat([hist, g]), cal, self.zone_codes, self.zone_sizes)
        X = X[X.evening == date].copy()
        X["last_week_same_slot"] = X.last_week_same_slot.fillna(0)
        X["avg_4w_same_slot"] = X.avg_4w_same_slot.fillna(0)
        if zone_id not in self.zone_codes:
            return {"zone_id": zone_id, "date": date, "slots": [], "best": None}
        pred = self.model.predict(X[FEATURES])
        slots = [{"slot": int(s), "label": slot_label(int(s)), "expected_joiners": round(float(p), 2)}
                 for s, p in zip(X.slot, pred)]
        best = max(slots, key=lambda s: s["expected_joiners"])
        return {"zone_id": zone_id, "date": date, "slots": slots,
                "best": best if best["expected_joiners"] >= MIN_JOINERS else None, "min_joiners": MIN_JOINERS}


if __name__ == "__main__":
    train()
    wd = WindowDemand()
    for z in wd.zones["zones"]:
        r = wd.predict(z["id"], "2026-12-20")
        print(z["name"], r["best"])
