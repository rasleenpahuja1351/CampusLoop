"""Leftover Flash Deals (screens 08, 09)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import current_user, optional_user
from app.models import FlashDeal, User
from app.routers.schemas import ClaimIn
from app.services import deals as svc

router = APIRouter(tags=["flash deals"])


def _d(db, did) -> FlashDeal:
    d = db.get(FlashDeal, did)
    if not d:
        raise HTTPException(404, "deal not found")
    return d


@router.get("/deals")
def list_deals(lat: float | None = None, lng: float | None = None, veg: bool = False, under: int | None = None,
               within_km: float | None = None, user: User | None = Depends(optional_user), db: Session = Depends(get_db)):
    """Live deals, matched to the user's taste first. Filters: veg, under=99, within_km=2."""
    items = svc.list_live(db, user, veg, under, within_km)
    closes = min((d["times"]["last_order_at"] for d in items), default=None)
    return {"deals": items, "closes_at": closes, "count": len(items)}


@router.get("/deals/{deal_id}")
def get_deal(deal_id: str, user: User | None = Depends(optional_user), db: Session = Depends(get_db)):
    """Deal detail with stock, timeline and (signed in) the checkout quote."""
    d = _d(db, deal_id)
    out = svc.deal_view(db, d, user)
    if user:
        out["quote"] = svc.deal_quote(db, d, user)
    return out


@router.get("/deals/{deal_id}/quote")
def quote(deal_id: str, qty: int = 1, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Item total, delivery (₹10 in a Deal Window), taxes and 'you save tonight'."""
    return svc.deal_quote(db, _d(db, deal_id), user, qty)


@router.post("/deals/{deal_id}/claim")
def claim(deal_id: str, body: ClaimIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Reserves quantity for a person, party or window (groups first, live .. +15 min)."""
    c = svc.claim(db, _d(db, deal_id), user, body.qty, body.party_id, body.window_id)
    return {"claim_id": c.id, "qty": c.qty, "reserved_until": c.reserved_until.isoformat()}


@router.post("/deals/{deal_id}/checkout")
def checkout(deal_id: str, qty: int = 1, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Claim + Razorpay order. If the user's hostel has an open Deal Window, delivery is the window fee."""
    return svc.checkout(db, _d(db, deal_id), user, qty)
