from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..config import Settings
from ..db import get_db
from ..models import User
from ..schemas import PushSubscriptionIn, VapidPublicKeyOut
from ..security.rbac import CurrentUser, get_current_user

router = APIRouter(prefix="/api/push", tags=["push"])
_settings = Settings()


@router.get("/vapid-public-key", response_model=VapidPublicKeyOut)
def get_vapid_public_key() -> VapidPublicKeyOut:
    """Público a propósito (sin auth) — es justamente lo que el navegador
    necesita para iniciar la suscripción, antes de tener un token."""
    return VapidPublicKeyOut(public_key=_settings.vapid_public_key or "")


@router.post("/subscribe")
def subscribe(
    body: PushSubscriptionIn,
    db: Session = Depends(get_db),
    user: CurrentUser = Depends(get_current_user),
) -> dict:
    db_user = db.get(User, uuid.UUID(user.user_id))
    db_user.push_subscription = body.model_dump()
    db.commit()
    return {"status": "ok"}


@router.delete("/subscribe")
def unsubscribe(
    db: Session = Depends(get_db),
    user: CurrentUser = Depends(get_current_user),
) -> dict:
    db_user = db.get(User, uuid.UUID(user.user_id))
    db_user.push_subscription = None
    db.commit()
    return {"status": "ok"}
