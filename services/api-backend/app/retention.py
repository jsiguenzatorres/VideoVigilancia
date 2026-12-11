"""Política de retención y purga de datos personales / sensibles.

Qué se purga (y dónde vive realmente cada dato — verificado en el código, no solo en el esquema):
  * plates / faces: las tablas `plates_detected` y `faces_detected` existen pero NINGÚN servicio las
    escribe hoy; las placas y rostros reconocidos quedan en `events` (event_type 'plate'/'face': el
    texto en `sub_label` y el payload completo de Frigate). Se purgan las tablas (borrado) y esos eventos
    se ANONIMIZAN (sub_label -> NULL, payload -> marca), no se borran: una alerta cuelga del evento y
    borrarlo arrastraría la alerta y su bitácora de incidente.
  * audio_transcripts: igual, la transcripción vive en `events.payload.transcript_excerpt` de los eventos
    audio_risk; se le quita el texto y se conserva el resto del evento.
  * occupancy / queues: conteos agregados anónimos; se borran filas viejas para acotar el crecimiento.
No toca: las alertas y sus notas (bitácora de incidente) ni el video de Frigate/Drive (su retención se
configura en frigate/config/*.yml y en el respaldo).
Los plazos iniciales son valores técnicos de partida, NO una recomendación legal: decide cada cliente."""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from .audit import append_audit
from .models import (
    AudioTranscript,
    Event,
    FaceDetected,
    PlateDetected,
    QueueStatsLog,
    RetentionPolicy,
    ZoneOccupancyLog,
)
from .security.rbac import CurrentUser

logger = logging.getLogger(__name__)

SYSTEM_ACTOR = CurrentUser(user_id=str(uuid.UUID(int=0)), username="sistema", role="system")

# tipo -> (etiqueta, días iniciales, ¿dato personal/sensible?, descripción de lo que cubre)
DATA_TYPES: dict[str, dict] = {
    "plates": {"label": "Placas reconocidas", "default_days": 30, "personal": True,
               "covers": "plates_detected + texto de placa en eventos"},
    "faces": {"label": "Rostros reconocidos", "default_days": 30, "personal": True,
              "covers": "faces_detected + nombre reconocido en eventos"},
    "audio_transcripts": {"label": "Transcripciones de audio", "default_days": 30, "personal": True,
                          "covers": "audio_transcripts + texto transcrito en eventos de audio"},
    "occupancy": {"label": "Aforo por zona (conteos)", "default_days": 365, "personal": False,
                  "covers": "zone_occupancy_log"},
    "queues": {"label": "Colas y esperas (conteos)", "default_days": 365, "personal": False,
               "covers": "queue_stats_log"},
}
MAX_DAYS_PERSONAL = 365
MAX_DAYS_AGGREGATE = 3650
SCRUB_MARK = {"scrubbed_by": "retention"}


def validate_days(data_type: str, days: int) -> None:
    if data_type not in DATA_TYPES:
        raise ValueError(f"Tipo de dato desconocido: {data_type!r}")
    limit = MAX_DAYS_PERSONAL if DATA_TYPES[data_type]["personal"] else MAX_DAYS_AGGREGATE
    if not 1 <= days <= limit:
        raise ValueError(f"Los días de retención de «{DATA_TYPES[data_type]['label']}» deben estar entre 1 y {limit}.")


def get_retention_days(db: Session, data_type: str) -> int:
    row = db.get(RetentionPolicy, data_type)
    return row.days if row else DATA_TYPES[data_type]["default_days"]


def set_retention_days(db: Session, data_type: str, days: int, who: str) -> None:
    """Sin commit: se confirma con el cambio auditado que lo originó."""
    validate_days(data_type, days)
    row = db.get(RetentionPolicy, data_type)
    now = datetime.now(timezone.utc)
    if row is None:
        db.add(RetentionPolicy(data_type=data_type, days=days, updated_by=who, updated_at=now))
    else:
        row.days, row.updated_by, row.updated_at = days, who, now
    db.flush()


def _cutoff(db: Session, data_type: str, now: datetime) -> datetime:
    return now - timedelta(days=get_retention_days(db, data_type))


def _scrub_events(db: Session, event_type: str, cutoff: datetime, dry_run: bool) -> int:
    cond = (Event.event_type == event_type, Event.started_at < cutoff, Event.sub_label.is_not(None))
    if dry_run:
        return db.scalar(select(func.count()).select_from(Event).where(*cond)) or 0
    result = db.execute(
        update(Event).where(*cond).values(sub_label=None, payload=dict(SCRUB_MARK)).execution_options(synchronize_session=False)
    )
    return result.rowcount or 0


def _scrub_transcripts(db: Session, cutoff: datetime, dry_run: bool) -> int:
    rows = db.execute(
        select(Event.id, Event.payload).where(Event.source == "audio_risk", Event.started_at < cutoff)
    ).all()
    targets = [(eid, payload) for eid, payload in rows if isinstance(payload, dict) and payload.get("transcript_excerpt")]
    if not dry_run:
        for eid, payload in targets:
            cleaned = {k: v for k, v in payload.items() if k != "transcript_excerpt"}
            cleaned.update(SCRUB_MARK)
            db.execute(update(Event).where(Event.id == eid).values(payload=cleaned))
    return len(targets)


def _delete_older(db: Session, model, column, cutoff: datetime, dry_run: bool) -> int:
    if dry_run:
        return db.scalar(select(func.count()).select_from(model).where(column < cutoff)) or 0
    return db.execute(delete(model).where(column < cutoff)).rowcount or 0


def run_purge(db: Session, *, now: datetime | None = None, dry_run: bool = False) -> dict[str, dict]:
    """Aplica (o calcula, con dry_run) la purga de TODOS los tipos. No hace commit.
    Devuelve {tipo: {"cutoff": iso, "days": n, "affected": {tabla_o_evento: filas}}}."""
    now = now or datetime.now(timezone.utc)
    out: dict[str, dict] = {}
    for data_type in DATA_TYPES:
        cutoff = _cutoff(db, data_type, now)
        if data_type == "plates":
            affected = {
                "plates_detected": _delete_older(db, PlateDetected, PlateDetected.detected_at, cutoff, dry_run),
                "events_placa_anonimizados": _scrub_events(db, "plate", cutoff, dry_run),
            }
        elif data_type == "faces":
            affected = {
                "faces_detected": _delete_older(db, FaceDetected, FaceDetected.detected_at, cutoff, dry_run),
                "events_rostro_anonimizados": _scrub_events(db, "face", cutoff, dry_run),
            }
        elif data_type == "audio_transcripts":
            affected = {
                "audio_transcripts": _delete_older(db, AudioTranscript, AudioTranscript.created_at, cutoff, dry_run),
                "events_audio_sin_texto": _scrub_transcripts(db, cutoff, dry_run),
            }
        elif data_type == "occupancy":
            affected = {"zone_occupancy_log": _delete_older(db, ZoneOccupancyLog, ZoneOccupancyLog.recorded_at, cutoff, dry_run)}
        else:
            affected = {"queue_stats_log": _delete_older(db, QueueStatsLog, QueueStatsLog.recorded_at, cutoff, dry_run)}
        out[data_type] = {"cutoff": cutoff.isoformat(), "days": get_retention_days(db, data_type), "affected": affected}
    return out


def total_affected(result: dict[str, dict]) -> int:
    return sum(sum(v["affected"].values()) for v in result.values())


def purge_and_audit(db: Session, audit_key: str, actor: CurrentUser, *, reason: str, now: datetime | None = None) -> dict:
    """Purga + entrada en la bitácora en la MISMA transacción. Solo deja rastro si borró algo
    (una purga programada sin nada que purgar no debe llenar la bitácora cada pocas horas)."""
    result = run_purge(db, now=now)
    total = total_affected(result)
    if total:
        append_audit(
            db, audit_key, actor,
            action="retention.purge", target="retention",
            new_value={t: {"cutoff": v["cutoff"], "days": v["days"], "affected": v["affected"]}
                       for t, v in result.items() if sum(v["affected"].values())},
            reason=reason,
        )
    db.commit()
    return {"total": total, "detail": result}
