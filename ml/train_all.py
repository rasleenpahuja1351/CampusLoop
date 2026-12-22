"""Train every model, with promotion: a new model replaces the live one only if
its offline metric did not drop. Used by the nightly retrain job.

  python -m ml.train_all                # generate data if missing, train all, promote
  python -m ml.train_all --regen        # regenerate synthetic data first
  python -m ml.train_all --feedback feedback.csv   # add accepted suggestions as extra orders
"""
from __future__ import annotations

import argparse
import json
import shutil
import tempfile
import time
from pathlib import Path

import pandas as pd

from ml.paths import ARTIFACTS, DATA

PROMOTE_KEYS = {  # metric, higher_is_better
    "sasrec": (lambda m: m["test"]["menu_hr@4"], True),
    "leftover": (lambda m: m["metrics"]["q50"]["mae"], False),
    "window_demand": (lambda m: m["metrics"]["mae"], False),
}
FILES = {
    "sasrec": ["sasrec.pt", "sasrec_vocab.json", "sasrec_metrics.json"],
    "leftover": ["leftover_lgbm.pkl", "discount_curve.pkl", "leftover_metrics.json"],
    "window_demand": ["window_demand_lgbm.pkl", "zones.json", "window_demand_metrics.json"],
}


def _old_metric(name):
    p = ARTIFACTS / f"{name}_metrics.json"
    if not p.exists():
        return None
    return PROMOTE_KEYS[name][0](json.loads(p.read_text()))


def run(regen=False, feedback: Path | None = None, epochs=60) -> dict:
    from ml.data.gen_data import generate
    from ml.forecast import leftover, window_demand
    from ml.sasrec import train as sas

    if regen or not (DATA / "orders.csv").exists():
        generate(DATA)
    extra = pd.read_csv(feedback) if feedback and feedback.exists() else None
    report = {"started_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "models": {}}
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        results = {
            "sasrec": sas.train(epochs=epochs, out_dir=tmp, extra_orders=extra),
            "leftover": leftover.train(out=tmp),
            "window_demand": window_demand.train(out=tmp),
        }
        ARTIFACTS.mkdir(parents=True, exist_ok=True)
        for name, res in results.items():
            new = PROMOTE_KEYS[name][0](res)
            old = _old_metric(name)
            higher = PROMOTE_KEYS[name][1]
            better = old is None or (new >= old - 1e-9 if higher else new <= old + 1e-9)
            if better:
                for f in FILES[name]:
                    shutil.copy(tmp / f, ARTIFACTS / f)
            report["models"][name] = {"new": new, "old": old, "promoted": better}
    report["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    runs = ARTIFACTS / "model_runs.jsonl"
    with open(runs, "a") as f:
        f.write(json.dumps(report) + "\n")
    print(json.dumps(report, indent=2))
    return report


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--regen", action="store_true")
    ap.add_argument("--feedback", type=Path)
    ap.add_argument("--epochs", type=int, default=60)
    a = ap.parse_args()
    run(a.regen, a.feedback, a.epochs)
