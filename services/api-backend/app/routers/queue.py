from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import QueueStatsLog
from ..schemas import QueueStatsOut
from ..security.rbac import require_role

router = APIRouter(prefix="/api/queue", tags=["queue"])


@router.get("", response_model=list[QueueStatsOut])
def latest_queue_stats(db: Session = Depends(get_db), _user=Depends(require_role("admin", "operator", "viewer"))):
    """Última muestra por zona de cola (poblado por services/occupancy-monitor, ver docs/aforo-y-flota.md)."""
    latest = (
        select(QueueStatsLog.zone_name, func.max(QueueStatsLog.recorded_at).label("latest"))
        .group_by(QueueStatsLog.zone_name)
        .subquery()
    )
    stmt = (
        select(QueueStatsLog)
        .join(latest, and_(QueueStatsLog.zone_name == latest.c.zone_name, QueueStatsLog.recorded_at == latest.c.latest))
        .order_by(QueueStatsLog.zone_name)
    )
    return db.scalars(stmt).all()


@router.get("/{zone_name}/history", response_model=list[QueueStatsOut])
def queue_history(
    zone_name: str,
    limit: int = Query(default=100, ge=1, le=1000),
    db: Session = Depends(get_db),
    _user=Depends(require_role("admin", "operator", "viewer")),
):
    stmt = (
        select(QueueStatsLog)
        .where(QueueStatsLog.zone_name == zone_name)
        .order_by(QueueStatsLog.recorded_at.desc())
        .limit(limit)
    )
    return db.scalars(stmt).all()
