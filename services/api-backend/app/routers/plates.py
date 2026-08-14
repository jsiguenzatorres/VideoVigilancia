from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import WatchlistPlate
from ..schemas import WatchlistPlateCreate, WatchlistPlateOut
from ..security.rbac import require_role

router = APIRouter(prefix="/api/plates", tags=["plates"])


@router.get("/watchlist", response_model=list[WatchlistPlateOut])
def list_watchlist(db: Session = Depends(get_db), _user=Depends(require_role("admin", "operator", "viewer"))):
    return db.scalars(select(WatchlistPlate)).all()


@router.post("/watchlist", response_model=WatchlistPlateOut)
def add_to_watchlist(
    body: WatchlistPlateCreate,
    db: Session = Depends(get_db),
    _user=Depends(require_role("admin", "operator")),
):
    plate = WatchlistPlate(**body.model_dump())
    db.add(plate)
    db.commit()
    db.refresh(plate)
    return plate


# TODO (Fase 5): DELETE /watchlist/{id}, y endpoint GET /api/plates/detected
# con filtro por placa/cámara/rango de fechas para consultar plates_detected
# (tabla ya existe en el esquema, ver postgres/init/001_schema.sql).
