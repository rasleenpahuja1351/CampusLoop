"""Protected job endpoints for GitHub Actions cron (X-Job-Token header)."""
from __future__ import annotations

import csv
import io

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import job_guard
from app.models import Hostel, ModelRun, OrderHistory, Suggestion, Zone
from app.services import deals, jobs, windows
from app.services.ml_client import ml

router = APIRouter(prefix="/jobs", tags=["jobs"], dependencies=[Depends(job_guard)])


def refresh_zones(db: Session) -> dict:
    """Nightly: recompute DBSCAN zones from hostel coordinates."""
    hs = db.execute(select(Hostel)).scalars().all()
    z = ml.zones([{"id": h.id, "name": h.name, "lat": h.lat, "lng": h.lng} for h in hs])
    for zone in z["zones"]:
        row = db.get(Zone, zone["id"]) or Zone(id=zone["id"])
        row.name, row.polygon = zone["name"], zone["polygon"]
        row.pickup_label = zone["pickup_point"]["label"]
        row.pickup_point_lat, row.pickup_point_lng = zone["pickup_point"]["lat"], zone["pickup_point"]["lng"]
        db.add(row)
    db.flush()
    for h in hs:
        h.zone_id = z["hostel_zone"][h.id]
    db.commit()
    return {"zones": len(z["zones"])}


JOBS = {
    "tick": jobs.tick,
    "forecast": lambda db: deals.run_forecast(db),
    "alerts": lambda db: {"alerts": deals.create_alerts(db, force=True)},
    "deal_tick": deals.tick,
    "open_windows": lambda db: {"opened": windows.open_windows(db)},
    "open_deal_windows": lambda db: {"opened": windows.open_deal_windows(db)},
    "windows_tick": windows.tick,
    "zones": refresh_zones,
}


@router.post("/tick")
def tick(db: Session = Depends(get_db)):
    """Runs everything due at the current time (idempotent). Called every 5 minutes."""
    return jobs.tick(db)


@router.post("/run/{name}")
def run(name: str, db: Session = Depends(get_db)):
    """Runs one named job: forecast, alerts, deal_tick, open_windows, open_deal_windows, windows_tick, zones."""
    return JOBS[name](db)


@router.get("/export/feedback.csv")
def export_feedback(db: Session = Depends(get_db)):
    """For the nightly retrain in GitHub Actions: new real orders + accepted suggestions as extra
    training sequences (same columns as ml/data/out/orders.csv)."""
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["user_id", "dish_id", "restaurant_id", "hostel_id", "price", "ordered_at", "source"])
    hostel = {}
    for o in db.execute(select(OrderHistory).where(OrderHistory.source.in_(["mcp", "campusloop"]))).scalars():
        w.writerow([o.user_id, o.dish_id, o.restaurant_id, hostel.get(o.user_id, ""), o.price // 100,
                    o.ordered_at.replace(tzinfo=None).isoformat(), o.source])
    for s in db.execute(select(Suggestion).where(Suggestion.accepted.is_(True))).scalars():
        w.writerow([s.user_id, s.dish_id, s.dish_id.split("_")[0], "", 0, s.created_at.replace(tzinfo=None).isoformat(),
                    "accepted_suggestion"])
    buf.seek(0)
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv")


@router.post("/model_runs")
def record_model_run(report: dict, db: Session = Depends(get_db)):
    """The retrain workflow posts its promotion report here (shown in /admin/models)."""
    for name, m in report.get("models", {}).items():
        db.add(ModelRun(model=name, metric=m.get("new"), promoted=bool(m.get("promoted")), details=m))
    db.commit()
    return {"ok": True}
