"""Scheduled jobs. Render's free tier sleeps, so nothing runs on in-process timers:
GitHub Actions cron calls POST /api/v1/jobs/tick every few minutes (and the named
jobs at their times); during the demo, the demo-clock endpoints call them directly."""
from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clock import clock, closing_dt, evening_of
from app.models import KV, Party, Restaurant
from app.services import deals, party as party_svc, windows

log = logging.getLogger("campusloop.jobs")


def _mark(db: Session, key: str) -> bool:
    """True the first time a job runs for this evening."""
    k = f"job:{key}:{evening_of(clock.now()).isoformat()}"
    if db.get(KV, k):
        return False
    db.add(KV(key=k, value={"at": clock.now().isoformat()}))
    db.commit()
    return True


def tick(db: Session) -> dict:
    """Idempotent: runs whatever is due at the current (demo) time."""
    now = clock.now()
    out = {"now": now.isoformat()}
    if now.hour >= 20 or now.hour < 2:
        if _mark(db, "forecast"):
            out["forecast"] = deals.run_forecast(db)
        alerts = deals.create_alerts(db)
        if alerts:
            out["alerts"] = alerts
    if now.hour >= 17 and _mark(db, "open_windows"):
        out["windows"] = windows.open_windows(db)
    out["deals"] = deals.tick(db)
    dw = windows.open_deal_windows(db)
    if dw:
        out["deal_windows"] = dw
    out["windows_tick"] = windows.tick(db)
    changed = []
    for p in db.execute(select(Party).where(Party.status.in_(["inviting", "picking", "paying"]))).scalars():
        c = party_svc.enforce_timeouts(db, p)
        if c["auto_picked"] or c["dropped"]:
            changed.append({"party": p.id, **c})
    if changed:
        out["parties"] = changed
    return out


def next_events(db: Session) -> list[dict]:
    """What the demo clock can jump to next (for the ops panel)."""
    rest = db.execute(select(Restaurant).where(Restaurant.name == "Punjabi Dhaba")).scalar_one_or_none()
    if not rest:
        return []
    c = closing_dt(rest.closes_at, evening_of(clock.now()))
    from datetime import timedelta as td
    return [{"label": "8 PM leftover forecast", "at": "20:00"},
            {"label": "Leftover alert, deal confirmed (closing − 2h)", "at": (c - td(hours=2)).strftime("%H:%M")},
            {"label": "Deal goes live", "at": (c - td(minutes=105)).strftime("%H:%M")},
            {"label": "Last order (closing − 45 min)", "at": (c - td(minutes=45)).strftime("%H:%M")}]
