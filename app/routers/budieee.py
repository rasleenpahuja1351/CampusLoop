"""Budieee, the food buddy chat."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import current_user
from app.models import User
from app.routers.schemas import ChatIn
from app.services import budieee as svc

router = APIRouter(tags=["budieee"])


@router.get("/budieee")
def messages(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The chat so far (starts with a hello)."""
    return svc.view(db, user)


@router.post("/budieee/chat")
async def chat(body: ChatIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """One message to Budieee; returns its reply with dish cards and quick replies."""
    return await svc.chat(db, user, body.message)


@router.post("/budieee/clear")
def clear(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Forget everything Budieee knows from this chat and start over."""
    return svc.clear(db, user)
