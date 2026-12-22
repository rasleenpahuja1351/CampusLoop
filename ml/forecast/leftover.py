"""Leftover forecaster (LightGBM, quantile 0.1 / 0.5 / 0.9) and flash-deal discount.

Target: units unsold at closing per dish per day. Features are what a kitchen
knows at 8 PM: weekday, sales so far vs the same weekday's average, prepared
quantity, weather, exam / event / holiday flags, price, category, restaurant.

Run:  python -m ml.forecast.leftover
"""
from __future__ import annotations

import json
import pickle
import time
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression

from ml.paths import ARTIFACTS, DATA

QUANTILES = (0.1, 0.5, 0.9)
FEATURES = ["dow", "sold_by_8pm", "same_dow_avg_8pm", "ratio_vs_dow", "prepared", "prep_minus_expected",
            "rain", "temp_c", "exam", "event", "holiday", "price", "category_code", "restaurant_code"]
MAX_DISCOUNT = 0.60
MIN_DISCOUNT = 0.20


def _features(rows: pd.DataFrame, history: pd.DataFrame, cal: pd.DataFrame, dishes: pd.DataFrame,
              cats: dict, rests: dict) -> pd.DataFrame:
    """rows: (date, dish_id, prepared, sold_by_8pm). history: past sales with sold + sold_by_8pm."""
    rows = rows.copy()
    rows["date_dt"] = pd.to_datetime(rows.date)
    rows["dow"] = rows.date_dt.dt.day_of_week
    h = history.copy()
    h["date_dt"] = pd.to_datetime(h.date)
    h["dow"] = h.date_dt.dt.day_of_week
    # same weekday average over the previous 4 weeks (strictly before the row's date)
    h = h.sort_values("date_dt")
    stats = []
    for lag in (7, 14, 21, 28):
        tmp = h[["dish_id", "date_dt", "sold_by_8pm", "sold"]].copy()
        tmp["date_dt"] = tmp.date_dt + pd.Timedelta(days=lag)
        stats.append(tmp)
    lagged = pd.concat(stats).groupby(["dish_id", "date_dt"]).agg(
        same_dow_avg_8pm=("sold_by_8pm", "mean"), same_dow_avg_sold=("sold", "mean")).reset_index()
    rows = rows.merge(lagged, on=["dish_id", "date_dt"], how="left")
    rows["same_dow_avg_8pm"] = rows.same_dow_avg_8pm.fillna(rows.sold_by_8pm)
    rows["same_dow_avg_sold"] = rows.same_dow_avg_sold.fillna(rows.sold_by_8pm / 0.62)
    rows["ratio_vs_dow"] = rows.sold_by_8pm / (rows.same_dow_avg_8pm + 1)
    # expected total sales = today's pace scaled by the usual share sold by 8 PM
    rows["prep_minus_expected"] = rows.prepared - rows.sold_by_8pm / 0.62
    c = cal.copy()
    c["date"] = c.date.astype(str)
    rows = rows.merge(c[["date", "rain", "temp_c", "exam", "event", "holiday"]], on="date", how="left")
    d = dishes.set_index("id")
    rows["price"] = rows.dish_id.map(d.price)
    rows["category_code"] = rows.dish_id.map(d.category).map(cats).fillna(-1).astype(int)
    rows["restaurant_code"] = rows.dish_id.map(d.restaurant_id).map(rests).fillna(-1).astype(int)
    return rows


def train(data: Path = DATA, out: Path = ARTIFACTS, extra_sales: pd.DataFrame | None = None) -> dict:
    t0 = time.time()
    sales = pd.read_csv(data / "sales.csv")
    if extra_sales is not None and len(extra_sales):
        sales = pd.concat([sales, extra_sales], ignore_index=True).drop_duplicates(["date", "dish_id"], keep="last")
    cal = pd.read_csv(data / "calendar.csv")
    dishes = pd.read_csv(data / "dishes.csv")
    cats = {c: i for i, c in enumerate(sorted(dishes.category.unique()))}
    rests = {r: i for i, r in enumerate(sorted(dishes.restaurant_id.unique()))}
    X = _features(sales[["date", "dish_id", "prepared", "sold_by_8pm", "leftover"]], sales, cal, dishes, cats, rests)
    cutoff = pd.to_datetime(sales.date).max() - pd.Timedelta(days=28)
    tr, te = X[X.date_dt <= cutoff], X[X.date_dt > cutoff]
    models, metrics = {}, {}
    for q in QUANTILES:
        m = lgb.LGBMRegressor(objective="quantile", alpha=q, n_estimators=400, learning_rate=0.05,
                              num_leaves=31, min_child_samples=40, subsample=0.8, subsample_freq=1,
                              colsample_bytree=0.9, verbose=-1)
        m.fit(tr[FEATURES], tr.leftover, categorical_feature=["category_code", "restaurant_code"])
        models[q] = m
        pred = np.clip(m.predict(te[FEATURES]), 0, None)
        metrics[f"q{int(q * 100)}"] = {"mae": float(np.mean(np.abs(pred - te.leftover)))}
    p10 = models[0.1].predict(te[FEATURES]); p90 = models[0.9].predict(te[FEATURES])
    metrics["p10_p90_coverage"] = float(np.mean((te.leftover >= np.floor(p10)) & (te.leftover <= np.ceil(p90))))
    # baseline: same-weekday average leftover over the previous 4 weeks
    base = _baseline(sales, te)
    metrics["baseline_mae"] = float(np.mean(np.abs(base - te.leftover.to_numpy())))
    metrics["test_rows"] = int(len(te))

    curve = fit_discount_curve(pd.read_csv(data / "deal_outcomes.csv"))
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "leftover_lgbm.pkl", "wb") as f:
        pickle.dump({"models": models, "cats": cats, "rests": rests, "features": FEATURES}, f)
    with open(out / "discount_curve.pkl", "wb") as f:
        pickle.dump(curve, f)
    res = {"model": "leftover_lgbm", "metrics": metrics, "trained_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
           "train_seconds": round(time.time() - t0, 1)}
    (out / "leftover_metrics.json").write_text(json.dumps(res, indent=2))
    print(json.dumps(res, indent=2))
    return res


def _baseline(sales, te):
    s = sales.copy()
    s["date_dt"] = pd.to_datetime(s.date)
    out = []
    idx = s.set_index(["dish_id", "date_dt"]).leftover
    for r in te[["dish_id", "date_dt"]].itertuples():
        vals = [idx.get((r.dish_id, r.date_dt - pd.Timedelta(days=7 * k))) for k in range(1, 5)]
        vals = [v for v in vals if v is not None]
        out.append(np.mean(vals) if vals else 0)
    return np.array(out)


# ----------------------------------------------------------------- discount
def fit_discount_curve(outcomes: pd.DataFrame) -> LogisticRegression:
    """Price-response curve: P(unit sells) given discount, minutes left, quantity."""
    X = outcomes[["discount", "time_left_min", "qty"]].to_numpy()
    Xr = np.vstack([X, X])
    y = np.r_[np.ones(len(X)), np.zeros(len(X))]
    w = np.r_[outcomes.sold.to_numpy(), (outcomes.qty - outcomes.sold).to_numpy()].astype(float)
    m = LogisticRegression(max_iter=1000)
    m.fit(Xr, y, sample_weight=w)
    return m


def rule_discount(predicted_units: float) -> float:
    return float(np.clip(0.20 + 0.02 * predicted_units, MIN_DISCOUNT, MAX_DISCOUNT))


def suggest_discount(predicted_units: float, time_left_min: float, curve=None, target_sell_through: float = 0.85,
                     restaurant_max: float | None = None) -> dict:
    """Lowest discount whose predicted sell-through >= target; falls back to the rule."""
    cap = min(MAX_DISCOUNT, restaurant_max) if restaurant_max else MAX_DISCOUNT
    rule = min(rule_discount(predicted_units), cap)
    if curve is None:
        return {"discount": round(rule, 2), "method": "rule", "rule_discount": round(rule, 2)}
    chosen, st = None, None
    for d in np.arange(MIN_DISCOUNT, cap + 1e-9, 0.05):
        p = float(curve.predict_proba([[d, time_left_min, max(1, predicted_units)]])[0, 1])
        if p >= target_sell_through:
            chosen, st = float(d), p
            break
    if chosen is None:
        chosen = cap
        st = float(curve.predict_proba([[cap, time_left_min, max(1, predicted_units)]])[0, 1])
    return {"discount": round(chosen, 2), "predicted_sell_through": round(st, 3), "method": "price_response_curve",
            "rule_discount": round(rule, 2)}


# ----------------------------------------------------------------- serving
class LeftoverForecaster:
    def __init__(self, artifacts: Path = ARTIFACTS, data: Path = DATA):
        with open(artifacts / "leftover_lgbm.pkl", "rb") as f:
            b = pickle.load(f)
        self.models, self.cats, self.rests = b["models"], b["cats"], b["rests"]
        try:
            with open(artifacts / "discount_curve.pkl", "rb") as f:
                self.curve = pickle.load(f)
        except FileNotFoundError:
            self.curve = None
        self.data = data
        self.sales = pd.read_csv(data / "sales.csv")
        self.cal = pd.read_csv(data / "calendar.csv")
        self.dishes = pd.read_csv(data / "dishes.csv")

    def predict(self, restaurant_id: str, date: str, today: pd.DataFrame | None = None,
                calendar_row: dict | None = None) -> list[dict]:
        """today: rows (dish_id, prepared, sold_by_8pm) for this restaurant and date. Uses today_sales.csv
        when not given. Returns per-dish predicted leftover with p10/p50/p90."""
        if today is None:
            ts = pd.read_csv(self.data / "today_sales.csv")
            today = ts[(ts.restaurant_id == restaurant_id) & (ts.date == date)]
            if today.empty:  # fall back to the latest recorded day for this restaurant
                ts = ts[ts.restaurant_id == restaurant_id]
                today = ts[ts.date == ts.date.max()] if not ts.empty else today
        if today.empty:
            return []
        rows = today[["dish_id", "prepared", "sold_by_8pm"]].assign(date=date)
        cal = self.cal
        if calendar_row:
            cal = pd.concat([cal[cal.date != date], pd.DataFrame([{"date": date, **calendar_row}])])
        elif date not in set(cal.date):
            dt = pd.to_datetime(date)
            cal = pd.concat([cal, pd.DataFrame([{"date": date, "dow": dt.weekday(), "exam": 0, "event": 0,
                                                 "holiday": 0, "rain": 0, "temp_c": 20.0}])])
        X = _features(rows, self.sales, cal, self.dishes, self.cats, self.rests)
        preds = {q: np.clip(m.predict(X[FEATURES]), 0, None) for q, m in self.models.items()}
        d = self.dishes.set_index("id")
        out = []
        for i, r in enumerate(X.itertuples()):
            p50 = float(preds[0.5][i])
            out.append({"dish_id": r.dish_id, "name": d.name.get(r.dish_id), "price": int(d.price.get(r.dish_id, 0)),
                        "predicted_qty": int(round(p50)),
                        "p10": int(np.floor(min(preds[0.1][i], p50))), "p90": int(np.ceil(max(preds[0.9][i], p50))),
                        "prepared": int(r.prepared), "sold_by_8pm": int(r.sold_by_8pm)})
        return sorted(out, key=lambda x: -x["predicted_qty"])

    def baseline(self, dish_id: str, date: str) -> float:
        s = self.sales[self.sales.dish_id == dish_id]
        dt = pd.to_datetime(date)
        vals = s[pd.to_datetime(s.date).isin([dt - pd.Timedelta(days=7 * k) for k in range(1, 5)])].leftover
        return float(vals.mean()) if len(vals) else 0.0

    def discount(self, predicted_units, time_left_min, restaurant_max=None):
        return suggest_discount(predicted_units, time_left_min, self.curve, restaurant_max=restaurant_max)


if __name__ == "__main__":
    train()
