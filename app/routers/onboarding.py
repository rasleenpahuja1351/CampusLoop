from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import current_user
from app.models import User
from app.routers.auth import user_view
from app.routers.schemas import OnboardingIn
from app.services import community

router = APIRouter(tags=["onboarding"])

QUESTIONS = [
    {"key": "is_veg", "question": "Do you eat non-veg?", "options": [{"label": "Veg only", "value": True},
                                                                      {"label": "I eat non-veg", "value": False}]},
    {"key": "spice_level", "question": "How spicy do you like it?", "options": [
        {"label": "Mild", "value": 0}, {"label": "Medium", "value": 1}, {"label": "Bring the heat", "value": 2}]},
    {"key": "budget_band", "question": "Usual spend on one meal?", "options": [
        {"label": "Under ₹150", "value": 150}, {"label": "₹150–250", "value": 220}, {"label": "₹250+", "value": 320}]},
]


@router.get("/onboarding/questions")
def questions():
    """3 quick taste questions for new users (cold start)."""
    return {"questions": QUESTIONS}


@router.post("/onboarding/answers")
def answers(body: OnboardingIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Saves taste answers (veg, spice, budget, hostel); used for cold-start picks."""
    for k, v in body.model_dump(exclude_unset=True).items():  # only what was sent, so profile edits keep the rest
        if v is not None and (k != "hostel_id" or v):
            setattr(user, k, v)
    user.onboarded = True
    db.commit()
    community.ensure_badges(db)
    return user_view(db, user)
