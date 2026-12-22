from __future__ import annotations

import json

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.deps import current_user
from app.models import User
from app.routers.schemas import VerifyIn
from app.services import payments
from app.services.checkout import on_paid

router = APIRouter(tags=["payments"])


@router.post("/payments/verify")
async def verify(body: VerifyIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Razorpay Checkout success handler: verifies the signature, marks the share paid, and
    places the group order once everyone has paid."""
    if not payments.verify_checkout_signature(body.razorpay_order_id, body.razorpay_payment_id or "",
                                              body.razorpay_signature or ""):
        raise HTTPException(400, "bad payment signature")
    return await on_paid(db, body.razorpay_order_id, body.razorpay_payment_id)


@router.post("/payments/{razorpay_order_id}/demo-paid")
async def demo_paid(razorpay_order_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """"Mark as paid" button, demo mode only (fallback if test UPI fails on stage)."""
    if not settings.demo_mode:
        raise HTTPException(403, "demo only")
    return await on_paid(db, razorpay_order_id, None)


@router.post("/webhooks/razorpay")
async def razorpay_webhook(request: Request, x_razorpay_signature: str | None = Header(default=None),
                           db: Session = Depends(get_db)):
    """payment.captured / order.paid -> marks the share paid; when all paid, triggers the order."""
    body = await request.body()
    if not payments.verify_webhook_signature(body, x_razorpay_signature or ""):
        raise HTTPException(400, "bad webhook signature")
    evt = json.loads(body)
    if evt.get("event") not in ("payment.captured", "order.paid"):
        return {"ignored": evt.get("event")}
    ent = (evt.get("payload", {}).get("payment") or {}).get("entity", {})
    return await on_paid(db, ent.get("order_id"), ent.get("id"))
