from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Camera
from ..schemas import CameraOut
from ..security.rbac import require_role

router = APIRouter(prefix="/api/cameras", tags=["cameras"])


@router.get("", response_model=list[CameraOut])
def list_cameras(db: Session = Depends(get_db), _user=Depends(require_role("admin", "operator", "viewer"))):
    return db.scalars(select(Camera)).all()


# TODO (Fase 5 / dashboard): POST/PUT/DELETE para gestionar cámaras desde la UI,
# y un endpoint de sync que registre en esta tabla las cámaras que ya existen
# en frigate/config/*.yml (hoy no hay sincronización automática, ver
# docs/decisiones-tecnicas.md y el README de alert-orchestrator sobre camera_id).
