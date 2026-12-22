"""One place that turns a confirmed payment into the right follow-up, whatever the feature."""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.models import Payment, User
from app.services import deals, payments, windows
from app.services import party as party_svc


async def on_paid(db: Session, razorpay_order_id: str, razorpay_payment_id: str | None) -> dict:
    pay = db.query(Payment).filter_by(razorpay_order_id=razorpay_order_id).one_or_none()
    if pay is None:
        return {"ok": False, "error": "unknown order"}
    if pay.kind == "party":
        return {"kind": "party", **(await party_svc.confirm_payment(db, razorpay_order_id, razorpay_payment_id))}
    payments.mark_paid(db, razorpay_order_id, razorpay_payment_id)
    db.commit()
    if pay.kind == "deal":
        return {"kind": "deal", **deals.confirm_paid(db, pay.ref_id)}
    if pay.kind == "dues":
        u = db.get(User, pay.user_id)
        u.dues = max(0, u.dues - pay.amount)
        db.commit()
        return {"kind": "dues", "ok": True, "dues": u.dues}
    if pay.kind == "window":
        return {"kind": "window", **windows.confirm_paid(db, pay.ref_id)}
    return {"ok": True}
