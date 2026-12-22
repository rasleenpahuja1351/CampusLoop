"""Razorpay test mode. Each person pays their own share by UPI.

With RAZORPAY_KEY_ID / SECRET set (test keys, free), we create real test orders via
the Orders API and verify the checkout signature and the webhook signature. Without
keys, orders are simulated so the demo still works, and DEMO_MODE adds a
"mark as paid" endpoint (plan: fallback if test UPI fails on stage).
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import uuid

import httpx
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Payment

log = logging.getLogger("campusloop.payments")
API = "https://api.razorpay.com/v1"


def enabled() -> bool:
    return bool(settings.razorpay_key_id and settings.razorpay_key_secret)


def create_order(db: Session, user_id: str, kind: str, ref_id: str, amount_paise: int, notes: dict | None = None) -> dict:
    """Creates a Razorpay order (or a simulated one) and the Payment row. Returns what the
    frontend needs to open Razorpay Checkout (UPI intent / collect)."""
    notes = {"kind": kind, "ref_id": ref_id, "user_id": user_id, **(notes or {})}
    receipt = f"{kind[:2]}_{ref_id[:30]}"
    simulated = not enabled()
    if simulated:
        order_id = f"order_sim_{uuid.uuid4().hex[:14]}"
    else:
        r = httpx.post(f"{API}/orders", auth=(settings.razorpay_key_id, settings.razorpay_key_secret), timeout=10,
                       json={"amount": int(amount_paise), "currency": "INR", "receipt": receipt, "notes": notes})
        r.raise_for_status()
        order_id = r.json()["id"]
    pay = Payment(user_id=user_id, kind=kind, ref_id=ref_id, amount=int(amount_paise),
                  razorpay_order_id=order_id, simulated=simulated)
    db.add(pay)
    db.flush()
    return {
        "payment_id": pay.id, "razorpay_order_id": order_id, "amount": int(amount_paise), "currency": "INR",
        "key_id": settings.razorpay_key_id or None, "simulated": simulated,
        "checkout": {"method": {"upi": True}, "prefill_method": "upi", "notes": notes},
    }


def verify_checkout_signature(order_id: str, payment_id: str, signature: str) -> bool:
    if not enabled():
        return True  # simulated mode
    msg = f"{order_id}|{payment_id}".encode()
    expected = hmac.new(settings.razorpay_key_secret.encode(), msg, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature or "")


def verify_webhook_signature(body: bytes, signature: str) -> bool:
    if not settings.razorpay_webhook_secret:
        return settings.demo_mode  # accept unsigned webhooks only in demo mode
    expected = hmac.new(settings.razorpay_webhook_secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature or "")


def mark_paid(db: Session, razorpay_order_id: str, razorpay_payment_id: str | None) -> Payment | None:
    pay = db.query(Payment).filter_by(razorpay_order_id=razorpay_order_id).one_or_none()
    if not pay or pay.status == "paid":
        return pay
    pay.status = "paid"
    pay.razorpay_payment_id = razorpay_payment_id or f"pay_sim_{uuid.uuid4().hex[:12]}"
    db.flush()
    return pay


def refund(payment: Payment, amount_paise: int) -> dict:
    """Used when an unpaid member is dropped late or a window fee drops after payment (credit)."""
    if payment.simulated or not enabled() or not payment.razorpay_payment_id:
        return {"simulated": True, "amount": amount_paise}
    r = httpx.post(f"{API}/payments/{payment.razorpay_payment_id}/refund",
                   auth=(settings.razorpay_key_id, settings.razorpay_key_secret), json={"amount": amount_paise}, timeout=10)
    return r.json()
