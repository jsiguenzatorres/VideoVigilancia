from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Alert, Event, IncidentNote
from ..schemas import AlertOut, IncidentNoteIn, IncidentNoteOut
from ..security.rbac import CurrentUser, get_current_user, require_role

router = APIRouter(prefix="/api/alerts", tags=["alerts"])


def _get_alert_or_404(alert_id: str, db: Session) -> Alert:
    try:
        alert_uuid = uuid.UUID(alert_id)
    except ValueError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="alert_id inválido") from None

    alert = db.get(Alert, alert_uuid)
    if alert is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Alerta no encontrada")
    return alert


@router.get("", response_model=list[AlertOut])
def list_alerts(
    limit: int = Query(default=50, le=500),
    status_filter: str | None = Query(default=None, alias="status"),
    db: Session = Depends(get_db),
    _user=Depends(require_role("admin", "operator", "viewer")),
):
    stmt = select(Alert).order_by(Alert.created_at.desc()).limit(limit)
    if status_filter:
        stmt = stmt.where(Alert.status == status_filter)
    return db.scalars(stmt).all()


@router.get("/{alert_id}", response_model=AlertOut)
def get_alert(
    alert_id: str,
    db: Session = Depends(get_db),
    _user=Depends(require_role("admin", "operator", "viewer")),
):
    return _get_alert_or_404(alert_id, db)


@router.post("/{alert_id}/acknowledge", response_model=AlertOut)
def acknowledge_alert(
    alert_id: str,
    db: Session = Depends(get_db),
    user: CurrentUser = Depends(require_role("admin", "operator")),
):
    alert = _get_alert_or_404(alert_id, db)
    alert.status = "acknowledged"
    alert.acknowledged_by = uuid.UUID(user.user_id)
    alert.acknowledged_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(alert)
    return alert


@router.post("/{alert_id}/resolve", response_model=AlertOut)
def resolve_alert(
    alert_id: str,
    body: IncidentNoteIn,
    db: Session = Depends(get_db),
    user: CurrentUser = Depends(require_role("admin", "operator")),
):
    """Cierra el incidente dejando constancia de la resolución en la
    bitácora — pensado para el hand-off a policía municipal/investigación
    (¿qué pasó, qué se hizo?), no solo un cambio de estado sin contexto."""
    alert = _get_alert_or_404(alert_id, db)
    alert.status = "resolved"
    db.add(IncidentNote(alert_id=alert.id, author_id=uuid.UUID(user.user_id), note=body.note))
    db.commit()
    db.refresh(alert)
    return alert


@router.get("/{alert_id}/notes", response_model=list[IncidentNoteOut])
def list_notes(
    alert_id: str,
    db: Session = Depends(get_db),
    _user=Depends(require_role("admin", "operator", "viewer")),
):
    _get_alert_or_404(alert_id, db)
    stmt = select(IncidentNote).where(IncidentNote.alert_id == uuid.UUID(alert_id)).order_by(IncidentNote.created_at)
    return db.scalars(stmt).all()


@router.post("/{alert_id}/notes", response_model=IncidentNoteOut)
def add_note(
    alert_id: str,
    body: IncidentNoteIn,
    db: Session = Depends(get_db),
    user: CurrentUser = Depends(require_role("admin", "operator")),
):
    alert = _get_alert_or_404(alert_id, db)
    note = IncidentNote(alert_id=alert.id, author_id=uuid.UUID(user.user_id), note=body.note)
    db.add(note)
    db.commit()
    db.refresh(note)
    return note


@router.get("/{alert_id}/export")
def export_incident_report(
    alert_id: str,
    db: Session = Depends(get_db),
    user: CurrentUser = Depends(require_role("admin", "operator")),
):
    """Informe de incidente para entregar a autoridades — bitácora completa +
    referencias del evento, con un hash SHA-256 de integridad sobre el
    contenido exportado (para poder demostrar después que el informe no fue
    alterado desde el momento de la exportación). No incluye el archivo de
    video/clip en sí (eso vive en Frigate/Drive vía clip_url/snapshot_url) —
    empaquetar el binario del clip queda como extensión futura."""
    alert = _get_alert_or_404(alert_id, db)
    event = db.get(Event, alert.event_id) if alert.event_id else None
    notes = db.scalars(
        select(IncidentNote).where(IncidentNote.alert_id == alert.id).order_by(IncidentNote.created_at)
    ).all()

    report = {
        "alert": {
            "id": str(alert.id),
            "rule_triggered": alert.rule_triggered,
            "severity": alert.severity,
            "status": alert.status,
            "channels_notified": alert.channels_notified,
            "acknowledged_by": str(alert.acknowledged_by) if alert.acknowledged_by else None,
            "acknowledged_at": alert.acknowledged_at.isoformat() if alert.acknowledged_at else None,
            "created_at": alert.created_at.isoformat(),
        },
        "event": (
            {
                "id": str(event.id),
                "source": event.source,
                "event_type": event.event_type,
                "label": event.label,
                "sub_label": event.sub_label,
                "confidence": float(event.confidence) if event.confidence is not None else None,
                "camera_id": event.camera_id,
                "started_at": event.started_at.isoformat(),
            }
            if event
            else None
        ),
        "notes": [
            {
                "id": str(n.id),
                "author_id": str(n.author_id) if n.author_id else None,
                "note": n.note,
                "created_at": n.created_at.isoformat(),
            }
            for n in notes
        ],
    }

    canonical = json.dumps(report, sort_keys=True, ensure_ascii=False)
    integrity_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    return {
        "report": report,
        "integrity_sha256": integrity_hash,
        "exported_by": user.username,
        "exported_at": datetime.now(timezone.utc).isoformat(),
    }
