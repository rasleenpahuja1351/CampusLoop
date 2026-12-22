"""CampusLoop API: FastAPI app. Run locally with
    uvicorn app.main:app --reload
Docs at /docs. Everything lives under /api/v1."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import settings
from app.db import init_db
from app.routers import admin, auth, budieee, deals, home, jobs, onboarding, party, payments, realtime, windows

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("campusloop")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    if settings.seed_on_startup:
        from app.seed import seed_if_empty
        res = seed_if_empty()
        if res:
            log.info("seeded: %s", res)
    if settings.demo_mode and settings.env == "demo" and settings.demo_clock_start:
        from app.clock import clock
        clock.set_hhmm(settings.demo_clock_start)
        # Free hosts restart after sleeping, so open tonight's windows and deals on every start.
        try:
            from app.db import SessionLocal
            from app.services import jobs as job_service
            with SessionLocal() as db:
                log.info("demo start: %s", job_service.tick(db))
        except Exception:  # noqa: BLE001
            log.exception("demo start jobs failed; the API still starts")
    yield


app = FastAPI(title=settings.app_name, version="1.0.0", lifespan=lifespan,
              description="Swiggy CampusLoop: Party Split, Hostel Community windows, Leftover Flash Deals, "
                          "Party Pack and Deal Window. Swiggy MCP + LLM agent + SASRec/LightGBM/DBSCAN.")
app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in settings.cors_origins.split(",")],
                   allow_credentials=False, allow_methods=["*"], allow_headers=["*"])

API = "/api/v1"
for r in (auth.router, onboarding.router, home.router, party.router, windows.router, deals.router,
          payments.router, admin.router, jobs.router, realtime.router, budieee.router):
    app.include_router(r, prefix=API)


@app.get("/")
def root():
    return {"name": settings.app_name, "docs": "/docs", "api": API}


@app.get("/health")
def health():
    from app.clock import clock
    return {"ok": True, "now": clock.now().isoformat(), "swiggy_mode": settings.swiggy_mode,
            "llm": settings.llm_provider, "ml_mode": settings.ml_mode, "real_orders": settings.allow_real_orders}


@app.exception_handler(ValueError)
async def value_error(_: Request, exc: ValueError):
    return JSONResponse(status_code=400, content={"detail": str(exc)})
