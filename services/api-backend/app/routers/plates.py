from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..audit import append_audit
from ..config import Settings
from ..db import get_db
from ..models import Event, WatchlistPlate
from ..schemas import WatchlistPlateCreate, WatchlistPlateOut
from ..security.rbac import CurrentUser, require_role
from ..utils import clean_reason, mask_plate, short_fingerprint
from .privacy import require_feature_enabled

router = APIRouter(prefix="/api/plates", tags=["plates"])
_settings = Settings()


class WatchlistRemoveIn(BaseModel):
    reason: str | None = None


class PlateDetectedOut(BaseModel):
    event_id: str
    plate_text: str
    camera_id: int | None
    confidence: float | None
    detected_at: datetime
    on_watchlist: bool


def _normalize(plate: str) -> str:
    return (plate or "").strip().upper()


@router.get("/watchlist", response_model=list[WatchlistPlateOut])
def list_watchlist(db: Session = Depends(get_db), _user=Depends(require_role("admin", "operator", "viewer"))):
    return db.scalars(select(WatchlistPlate)).all()


@router.post("/watchlist", response_model=WatchlistPlateOut)
def add_to_watchlist(
    body: WatchlistPlateCreate,
    db: Session = Depends(get_db),
    user: CurrentUser = Depends(require_role("admin", "operator")),
):
    """Agregar una placa a vigilar exige: reconocimiento de placas activado en Privacidad (finalidad y
    base legal registradas) y un motivo, que queda en la bitácora. Esa bitácora guarda la placa
    enmascarada (ver utils.mask_plate), no completa."""
    require_feature_enabled(db, "lpr")
    plate_text = _normalize(body.plate_text)
    if not plate_text or len(plate_text) > 15:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "La placa es obligatoria (máximo 15 caracteres).")
    reason = clean_reason(body.reason, required=True)
    if db.scalar(select(WatchlistPlate).where(WatchlistPlate.plate_text == plate_text)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Esa placa ya está en la lista de vigilancia.")

    plate = WatchlistPlate(plate_text=plate_text, reason=reason, severity=body.severity)
    db.add(plate)
    db.flush()
    append_audit(
        db, _settings.audit_hmac_key, user,
        action="plate.watchlist.added", target=f"plate:{plate.id}",
        new_value={"plate": mask_plate(plate_text), "fingerprint": short_fingerprint(plate_text), "severity": body.severity},
        reason=reason,
    )
    db.commit()
    db.refresh(plate)
    return plate


@router.delete("/watchlist/{plate_id}")
def remove_from_watchlist(
    plate_id: int,
    body: WatchlistRemoveIn,
    db: Session = Depends(get_db),
    user: CurrentUser = Depends(require_role("admin", "operator")),
):
    """Borra de verdad la placa de la lista (minimización de datos). Siempre permitido, aunque el
    reconocimiento esté apagado. Exige motivo; la bitácora conserva solo la placa enmascarada."""
    reason = clean_reason(body.reason, required=True)
    plate = db.get(WatchlistPlate, plate_id)
    if plate is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Placa no encontrada en la lista de vigilancia")
    old = {"plate": mask_plate(plate.plate_text), "fingerprint": short_fingerprint(plate.plate_text),
           "severity": plate.severity, "active": plate.active}
    db.delete(plate)
    append_audit(
        db, _settings.audit_hmac_key, user,
        action="plate.watchlist.removed", target=f"plate:{plate_id}", old_value=old, reason=reason,
    )
    db.commit()
    return {"deleted": plate_id}


@router.get("/detected", response_model=list[PlateDetectedOut])
def list_detected(
    plate: str | None = Query(default=None, max_length=15),
    camera_id: int | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    user: CurrentUser = Depends(require_role("admin", "operator")),
):
    """Placas reconocidas, leídas de `events` (event_type 'plate'; la tabla plates_detected no la
    escribe ningún servicio hoy). Cada consulta queda en la bitácora (quién y con qué filtros):
    ver placas de personas es un acceso a datos personales."""
    stmt = select(Event).where(Event.event_type == "plate", Event.sub_label.is_not(None))
    if plate:
        stmt = stmt.where(Event.sub_label == _normalize(plate))
    if camera_id is not None:
        stmt = stmt.where(Event.camera_id == camera_id)
    if since:
        stmt = stmt.where(Event.started_at >= since)
    if until:
        stmt = stmt.where(Event.started_at <= until)
    events = db.scalars(stmt.order_by(Event.started_at.desc()).limit(limit)).all()

    watched = {p.plate_text for p in db.scalars(select(WatchlistPlate)).all()}
    append_audit(
        db, _settings.audit_hmac_key, user,
        action="plate.detected.queried", target="plates:detected",
        new_value={
            "plate": mask_plate(_normalize(plate)) if plate else None, "camera_id": camera_id,
            "since": since.isoformat() if since else None, "until": until.isoformat() if until else None,
            "results": len(events),
        },
        reason="Consulta de placas reconocidas",
    )
    db.commit()
    return [
        PlateDetectedOut(
            event_id=str(e.id), plate_text=e.sub_label, camera_id=e.camera_id,
            confidence=float(e.confidence) if e.confidence is not None else None,
            detected_at=e.started_at, on_watchlist=e.sub_label in watched,
        )
        for e in events
    ]

