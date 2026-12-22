"""Party Split endpoints (screens 02–05 and 10)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.deps import current_user, optional_user
from app.models import Party, User
from app.routers.schemas import ChatIn, ChooseIn, ConstraintsPatch, JoinIn, PickIn, PlanIn
from app.services import catalog, packs
from app.services import party as svc
from app.services.agent import agent

router = APIRouter(tags=["party split"])


@router.post("/party/plan")
async def plan(body: PlanIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Agent parses the request, searches Swiggy MCP, solves the group and returns 3 restaurant cards."""
    p = await svc.plan(db, user, body.text, body.address_id)
    return svc.state(db, p, user)


@router.patch("/party/{party_id}/constraints")
async def edit_constraints(party_id: str, body: ConstraintsPatch, user: User = Depends(current_user),
                           db: Session = Depends(get_db)):
    """Editable chips: fix a parsing slip in one tap, then re-plan."""
    p = svc.get_party(db, party_id)
    if p.host_id != user.id:
        raise HTTPException(403, "only the host can edit the plan")
    patch = body.model_dump(exclude_none=True)
    real = patch.pop("real_order", None)
    if real is not None:
        p.constraints = {**p.constraints, "real_order": bool(real and settings.allow_real_orders)}
    if patch and p.status == "planning":
        p = await svc.plan(db, user, p.raw_request, p.address_id, {**svc._c(p), **patch}, p)
    db.commit()
    return svc.state(db, p, user)


@router.get("/party/{party_id}")
def get_party(party_id: str, user: User | None = Depends(optional_user), db: Session = Depends(get_db)):
    """Full party state: chips, 3 cards, members and status, my picks, pack, order, agent log."""
    return svc.state(db, svc.get_party(db, party_id), user)


@router.post("/party/{party_id}/choose")
def choose(party_id: str, body: ChooseIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Host picks a restaurant; creates the share link."""
    p = svc.choose(db, svc.get_party(db, party_id), user, body.restaurant_id)
    return svc.state(db, p, user)


@router.get("/party/join/{share_code}")
def join_landing(share_code: str, db: Session = Depends(get_db)):
    """Invite landing data for /j/[code] (no login needed to view)."""
    p = db.execute(select(Party).where(Party.share_code == share_code.upper())).scalar_one_or_none()
    if not p:
        raise HTTPException(404, "invite not found")
    s = svc.state(db, p)
    return {"party_id": p.id, "host": s["host"], "restaurant": s["restaurant"], "chips": s["chips"],
            "members": [{"name": m["name"], "status": m["status"]} for m in s["members"]],
            "status": p.status, "seconds_to_lock": s["seconds_to_lock"],
            "privacy": "Friends share only their past Swiggy orders, and only after they agree. No tracking by name or location."}


@router.post("/party/{party_id}/join")
async def join(party_id: str, body: JoinIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Joins with consent; pulls history through MCP and returns 4 personal picks."""
    p = svc.get_party(db, party_id)
    m = await svc.join(db, p, user, body.consent_history, body.taste)
    return {"party": svc.state(db, p, user), "picks": m.picks, "budget": m.budget}


@router.get("/party/{party_id}/picks")
def my_picks(party_id: str, refresh: bool = False, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Screen 04: 4 pick cards (favourite, similar, budget, new; a deal can take a slot)."""
    p = svc.get_party(db, party_id)
    m = svc.member_of(p, user)
    if refresh or not m.picks:
        svc.compute_picks(db, p, m)
    used = sum(i["price"] * i["qty"] for i in m.items)
    n_orders = len(catalog.history_ids(db, user.id, 500)) if m.consent_history or m.is_host else 0
    return {"member": user.name, "picks": m.picks, "items": m.items, "budget": m.budget, "used": used,
            "left": max(0, m.budget - used), "from_orders": n_orders}


@router.get("/party/{party_id}/menu")
def menu(party_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Full menu with fits_budget / fits_diet flags for the member browsing it."""
    p = svc.get_party(db, party_id)
    m = svc.member_of(p, user)
    items = catalog.menu_dicts(db, p.restaurant_id)
    for it in items:
        it["fits_budget"] = it["price"] * 100 <= m.budget
        it["fits_diet"] = not m.diet.get("veg") or it["is_veg"]
    return {"restaurant_id": p.restaurant_id, "items": items}


@router.post("/party/{party_id}/pick")
def pick(party_id: str, body: PickIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Records the pick and recalculates the bill (broadcast on party:{id})."""
    return svc.pick(db, svc.get_party(db, party_id), user, body.dish_id, body.qty, body.replace, body.deal_id)


@router.post("/party/{party_id}/chat")
async def chat(party_id: str, body: ChatIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Follow-ups to the agent, e.g. "swap Aman to something spicy"."""
    p = svc.get_party(db, party_id)
    svc.member_of(p, user) if p.restaurant_id else None
    return await agent.chat(db, p, user, body.message)


@router.get("/party/{party_id}/bill")
def bill(party_id: str, db: Session = Depends(get_db)):
    """Screen 05: per-person food, shared fee and total (paise)."""
    return svc.bill(db, svc.get_party(db, party_id))


@router.post("/party/{party_id}/pay")
def pay(party_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Creates a Razorpay (test mode) order for the caller's share. Confirm via POST /payments/verify."""
    return svc.start_payment(db, svc.get_party(db, party_id), user)


@router.post("/party/{party_id}/order")
async def order(party_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Builds the MCP cart and confirms (simulated unless real ordering is explicitly on)."""
    p = svc.get_party(db, party_id)
    if p.host_id != user.id:
        raise HTTPException(403, "only the host can place the order")
    return await svc.place_order(db, p)


@router.get("/party/{party_id}/track")
async def track(party_id: str, db: Session = Depends(get_db)):
    """Swiggy MCP track_food_order for the group order (poll at most every 10 s)."""
    return await svc.track(db, svc.get_party(db, party_id))


@router.post("/party/{party_id}/finalize")
def finalize(party_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Applies the edge-case rules now: budget pick for non-pickers, drop non-payers, re-split."""
    return svc.enforce_timeouts(db, svc.get_party(db, party_id))


# ------------------------------------------------------------ Party Pack (1 + 3)
@router.get("/party-packs")
def party_packs(party_id: str, db: Session = Depends(get_db)):
    """Deal combos sized for the group (only while deals are live)."""
    p = svc.get_party(db, party_id)
    return {"packs": packs.suggest(db, p), "reserved": p.pack}


@router.post("/party/{party_id}/pack/reserve")
def reserve_pack(party_id: str, pack_index: int = 0, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = svc.get_party(db, party_id)
    if p.host_id != user.id:
        raise HTTPException(403, "only the host can reserve the pack")
    return packs.reserve(db, p, pack_index)
