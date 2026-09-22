"""Bitácora de auditoría protegida.

Cada entrada guarda un HMAC-SHA256 (con AUDIT_HMAC_KEY, que NO vive en la base
de datos) de su contenido más el hash de la entrada anterior. Consecuencias:
  - editar o borrar una fila intermedia rompe la cadena y verify_chain() lo detecta;
  - quien solo tenga acceso a la base no puede recalcular una cadena válida
    sin la clave;
  - además, en Postgres los triggers de 003_alert_rules_audit.sql bloquean
    UPDATE/DELETE/TRUNCATE.
Límite conocido: borrar las ÚLTIMAS entradas no rompe la cadena (no hay siguiente
fila que lo delate) — por eso verify_chain devuelve `entries` y `head_hash`, para
que se anoten fuera del sistema y se comparen después."""

from __future__ import annotations

import hashlib
import hmac
import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from .models import AuditLog
from .security.rbac import CurrentUser

GENESIS_HASH = "0" * 64
_ADVISORY_LOCK_KEY = 7301  # serializa los INSERT para que la cadena no se bifurque


def _iso(moment: datetime) -> str:
    if moment.tzinfo is None:  # SQLite devuelve datetimes sin zona
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).isoformat(timespec="microseconds")


def _digest(key: str, *, created_at: datetime, actor_id, actor_username: str, action: str, target: str,
            old_value, new_value, reason, prev_hash: str) -> str:
    canonical = json.dumps(
        {
            "ts": _iso(created_at),
            "actor_id": str(actor_id) if actor_id else None,
            "actor": actor_username,
            "action": action,
            "target": target,
            "old": old_value,
            "new": new_value,
            "reason": reason,
            "prev": prev_hash,
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hmac.new(key.encode("utf-8"), canonical.encode("utf-8"), hashlib.sha256).hexdigest()


def append_audit(
    db: Session,
    key: str,
    actor: CurrentUser,
    *,
    action: str,
    target: str,
    old_value: dict | None = None,
    new_value: dict | None = None,
    reason: str | None = None,
) -> AuditLog:
    """Agrega una entrada a la sesión (sin commit): debe confirmarse en la MISMA
    transacción que el cambio que registra, para que no exista uno sin el otro."""
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _ADVISORY_LOCK_KEY})

    last = db.scalar(select(AuditLog).order_by(AuditLog.id.desc()).limit(1))
    prev_hash = last.entry_hash if last else GENESIS_HASH

    created_at = datetime.now(timezone.utc)
    actor_id = uuid.UUID(actor.user_id)
    entry = AuditLog(
        created_at=created_at,
        actor_id=actor_id,
        actor_username=actor.username,
        action=action,
        target=target,
        old_value=old_value,
        new_value=new_value,
        reason=reason,
        prev_hash=prev_hash,
        entry_hash=_digest(
            key, created_at=created_at, actor_id=actor_id, actor_username=actor.username, action=action,
            target=target, old_value=old_value, new_value=new_value, reason=reason, prev_hash=prev_hash,
        ),
    )
    db.add(entry)
    db.flush()
    return entry


@dataclass
class ChainReport:
    ok: bool
    entries: int
    head_hash: str | None
    first_invalid_id: int | None = None
    detail: str | None = None


def verify_chain(db: Session, key: str) -> ChainReport:
    expected_prev = GENESIS_HASH
    count = 0
    rows = db.scalars(select(AuditLog).order_by(AuditLog.id).execution_options(yield_per=500))
    for row in rows:
        count += 1
        if row.prev_hash != expected_prev:
            return ChainReport(
                False, count, None, row.id,
                "La entrada no enlaza con la anterior: falta o se modificó una entrada previa.",
            )
        recomputed = _digest(
            key, created_at=row.created_at, actor_id=row.actor_id, actor_username=row.actor_username,
            action=row.action, target=row.target, old_value=row.old_value, new_value=row.new_value,
            reason=row.reason, prev_hash=row.prev_hash,
        )
        if not hmac.compare_digest(recomputed, row.entry_hash):
            return ChainReport(False, count, None, row.id, "El contenido de la entrada fue alterado.")
        expected_prev = row.entry_hash
    return ChainReport(True, count, expected_prev if count else None)
