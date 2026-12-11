"""Lista de rostros (known_faces): conocidos, empleados y lista negra. Dato biométrico:
  * se puede LEER (admin/operator) y BORRAR (admin) siempre;
  * AGREGAR/activar exige el reconocimiento facial encendido en Privacidad (finalidad y base legal),
    rol admin y un motivo; todo queda en la bitácora SIN el nombre completo (solo categoría y huella).
Las fotos de entrenamiento viven en Frigate (Face Library), no aquí: al borrar hay que quitarlas
también allí; la respuesta lo recuerda."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..audit import append_audit
from ..config import Settings
from ..db import get_db
from ..models import FaceDetected, KnownFace
from ..security.rbac import CurrentUser, require_role
from ..utils import clean_reason, short_fingerprint
from .privacy import require_feature_enabled

router = APIRouter(prefix="/api/faces", tags=["faces"])
_settings = Settings()

CATEGORIES = {"known": "Conocido", "employee": "Empleado", "blacklist": "Lista negra"}


class FaceCreate(BaseModel):
    frigate_face_name: str
    display_name: str
    category: str = "known"
    reason: str | None = None


class FaceUpdate(BaseModel):
    active: bool
    reason: str | None = None


class FaceRemove(BaseModel):
    reason: str | None = None


class FaceOut(BaseModel):
    id: int
    frigate_face_name: str | None
    display_name: str
    category: str
    category_label: str
    reason: str | None
    active: bool


def _out(face: KnownFace) -> FaceOut:
    return FaceOut(
        id=face.id, frigate_face_name=face.frigate_face_name, display_name=face.display_name,
        category=face.category, category_label=CATEGORIES.get(face.category, face.category),
        reason=face.reason, active=bool(face.active),
    )


def _summary(face: KnownFace) -> dict:
    return {"category": face.category, "name_fingerprint": short_fingerprint(face.frigate_face_name or face.display_name),
            "active": face.active}


@router.get("", response_model=list[FaceOut])
def list_faces(db: Session = Depends(get_db), _user=Depends(require_role("admin", "operator"))):
    return [_out(f) for f in db.scalars(select(KnownFace).order_by(KnownFace.category, KnownFace.display_name)).all()]


@router.post("", response_model=FaceOut, status_code=status.HTTP_201_CREATED)
def add_face(
    body: FaceCreate,
    db: Session = Depends(get_db),
    user: CurrentUser = Depends(require_role("admin")),
):
    require_feature_enabled(db, "face_recognition")
    if body.category not in CATEGORIES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Categoría inválida: usa {', '.join(CATEGORIES)}.")
    name, display = body.frigate_face_name.strip(), body.display_name.strip()
    if not name or not display:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Indica el nombre en Frigate y el nombre a mostrar.")
    reason = clean_reason(body.reason, required=True)
    if db.scalar(select(KnownFace).where(KnownFace.frigate_face_name == name)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Ya existe un rostro con ese nombre de Frigate.")

    face = KnownFace(
        frigate_face_name=name, display_name=display, category=body.category, reason=reason,
        added_by=uuid.UUID(user.user_id), active=True, created_at=datetime.now(timezone.utc),
    )
    db.add(face)
    db.flush()
    append_audit(
        db, _settings.audit_hmac_key, user,
        action="face.added", target=f"face:{face.id}", new_value=_summary(face), reason=reason,
    )
    db.commit()
    return _out(face)


@router.patch("/{face_id}", response_model=FaceOut)
def set_face_active(
    face_id: int,
    body: FaceUpdate,
    db: Session = Depends(get_db),
    user: CurrentUser = Depends(require_role("admin")),
):
    face = db.get(KnownFace, face_id)
    if face is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Rostro no encontrado")
    reason = clean_reason(body.reason, required=True)
    if body.active and not face.active:
        require_feature_enabled(db, "face_recognition")
    old = _summary(face)
    face.active = body.active
    append_audit(
        db, _settings.audit_hmac_key, user,
        action="face.activated" if body.active else "face.deactivated", target=f"face:{face.id}",
        old_value=old, new_value=_summary(face), reason=reason,
    )
    db.commit()
    return _out(face)


@router.delete("/{face_id}")
def remove_face(
    face_id: int,
    body: FaceRemove,
    db: Session = Depends(get_db),
    user: CurrentUser = Depends(require_role("admin")),
):
    reason = clean_reason(body.reason, required=True)
    face = db.get(KnownFace, face_id)
    if face is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Rostro no encontrado")
    old = _summary(face)
    db.execute(update(FaceDetected).where(FaceDetected.known_face_id == face_id).values(known_face_id=None))
    db.delete(face)
    append_audit(
        db, _settings.audit_hmac_key, user,
        action="face.removed", target=f"face:{face_id}", old_value=old, reason=reason,
    )
    db.commit()
    return {
        "deleted": face_id,
        "frigate_action_required": "Borra también las fotos de entrenamiento de esa persona en Frigate "
                                   "(Face Library); este registro solo administra la lista de este sistema.",
    }
