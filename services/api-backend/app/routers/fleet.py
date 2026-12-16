from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import AuthorizedFleet
from ..schemas import AuthorizedFleetCreate, AuthorizedFleetOut
from ..security.rbac import CurrentUser, require_role

router = APIRouter(prefix="/api/fleet", tags=["fleet"])


@router.get("", response_model=list[AuthorizedFleetOut])
def list_fleet(db: Session = Depends(get_db), _user=Depends(require_role("admin", "operator", "viewer"))):
    return db.scalars(select(AuthorizedFleet)).all()


@router.post("", response_model=AuthorizedFleetOut)
def add_to_fleet(
    body: AuthorizedFleetCreate,
    db: Session = Depends(get_db),
    user: CurrentUser = Depends(require_role("admin", "operator")),
):
    entry = AuthorizedFleet(**body.model_dump(), added_by=uuid.UUID(user.user_id))
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return entry


@router.delete("/{fleet_id}", status_code=status.HTTP_204_NO_CONTENT, response_model=None)
def remove_from_fleet(
    fleet_id: int,
    db: Session = Depends(get_db),
    _user: CurrentUser = Depends(require_role("admin", "operator")),
) -> None:
    entry = db.get(AuthorizedFleet, fleet_id)
    if entry is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No encontrado en la flota autorizada")
    db.delete(entry)
    db.commit()
