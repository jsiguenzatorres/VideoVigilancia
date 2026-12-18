from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..audit import append_audit
from ..config import Settings
from ..db import get_db
from ..models import Camera
from ..schemas import CameraCreate, CameraOut, CameraUpdate
from ..security.rbac import CurrentUser, require_role

router = APIRouter(prefix="/api/cameras", tags=["cameras"])

_settings = Settings()


def _get_camera_or_404(camera_id: int, db: Session) -> Camera:
    camera = db.get(Camera, camera_id)
    if camera is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cámara no encontrada")
    return camera


@router.get("", response_model=list[CameraOut])
def list_cameras(db: Session = Depends(get_db), _user=Depends(require_role("admin", "operator", "viewer"))):
    # Las zonas de aforo/cola (is_zone) no son cámaras: solo existen para colgar sus alertas.
    return db.scalars(select(Camera).where(Camera.is_zone.is_(False)).order_by(Camera.id)).all()


@router.post("", response_model=CameraOut)
def create_camera(
    body: CameraCreate,
    db: Session = Depends(get_db),
    _user=Depends(require_role("admin", "operator")),
):
    """Registro manual — normalmente no hace falta: una cámara se registra
    sola en cuanto llega su primer evento de Frigate (get_or_create_camera_id
    en services/alert-orchestrator/app/db.py). Esto sirve para configurar
    los flags (weapon_detection_enabled, etc.) ANTES de que llegue ese primer
    evento, o si quieres darle un nombre visible desde ya."""
    camera = Camera(**body.model_dump())
    db.add(camera)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Ya existe una cámara con frigate_name='{body.frigate_name}'",
        ) from exc
    db.refresh(camera)
    return camera


@router.put("/{camera_id}", response_model=CameraOut)
def update_camera(
    camera_id: int,
    body: CameraUpdate,
    db: Session = Depends(get_db),
    user: CurrentUser = Depends(require_role("admin", "operator")),
):
    camera = _get_camera_or_404(camera_id, db)
    # Estos flags apagan o encienden alertas de esa cámara: cada cambio real queda en la bitácora.
    changes = {f: v for f, v in body.model_dump(exclude_unset=True).items() if getattr(camera, f) != v}
    old_values = {f: getattr(camera, f) for f in changes}
    for field, value in changes.items():
        setattr(camera, field, value)
    if changes:
        append_audit(
            db,
            _settings.audit_hmac_key,
            user,
            action="camera.updated",
            target=f"camera:{camera.frigate_name}",
            old_value=old_values,
            new_value=changes,
        )
    db.commit()
    db.refresh(camera)
    return camera


@router.delete("/{camera_id}", status_code=status.HTTP_204_NO_CONTENT, response_model=None)
def delete_camera(
    camera_id: int,
    db: Session = Depends(get_db),
    _user=Depends(require_role("admin")),
) -> None:
    camera = _get_camera_or_404(camera_id, db)
    db.delete(camera)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No se puede eliminar: hay eventos, flota autorizada o registros de aforo que referencian esta cámara.",
        ) from exc
