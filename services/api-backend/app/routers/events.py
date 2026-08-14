from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Event
from ..schemas import EventOut
from ..security.rbac import require_role

router = APIRouter(prefix="/api/events", tags=["events"])


@router.get("", response_model=list[EventOut])
def list_events(
    limit: int = Query(default=50, le=500),
    db: Session = Depends(get_db),
    _user=Depends(require_role("admin", "operator", "viewer")),
):
    stmt = select(Event).order_by(Event.started_at.desc()).limit(limit)
    return db.scalars(stmt).all()


# TODO (Fase 5): filtros por cámara/tipo/rango de fechas, paginación real
# (cursor en vez de solo limit), y un endpoint de websocket que reenvíe
# vigilancia/alert-orchestrator/alerts en vivo al dashboard (ver
# docs/mqtt-contract.md).
