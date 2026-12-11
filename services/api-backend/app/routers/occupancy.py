from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import ZoneOccupancyLog
from ..schemas import ZoneOccupancyOut
from ..security.rbac import require_role

router = APIRouter(prefix="/api/occupancy", tags=["occupancy"])


@router.get("", response_model=list[ZoneOccupancyOut])
def current_occupancy(db: Session = Depends(get_db), _user=Depends(require_role("admin", "operator", "viewer"))):
    """Último conteo conocido por zona (poblado por services/occupancy-monitor/,
    que lee los topics nativos frigate/<zona>/<objeto> — ver docs/aforo-y-flota.md)."""
    stmt = (
        select(ZoneOccupancyLog)
        .distinct(ZoneOccupancyLog.zone_name)
        .order_by(ZoneOccupancyLog.zone_name, ZoneOccupancyLog.recorded_at.desc())
    )
    return db.scalars(stmt).all()


@router.get("/{zone_name}/history", response_model=list[ZoneOccupancyOut])
def occupancy_history(
    zone_name: str,
    limit: int = Query(default=100, le=1000),
    db: Session = Depends(get_db),
    _user=Depends(require_role("admin", "operator", "viewer")),
):
    stmt = (
        select(ZoneOccupancyLog)
        .where(ZoneOccupancyLog.zone_name == zone_name)
        .order_by(ZoneOccupancyLog.recorded_at.desc())
        .limit(limit)
    )
    return db.scalars(stmt).all()
