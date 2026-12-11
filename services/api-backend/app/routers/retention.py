from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..audit import append_audit
from ..config import Settings
from ..db import get_db
from ..models import RetentionPolicy
from ..retention import (
    DATA_TYPES,
    get_retention_days,
    purge_and_audit,
    run_purge,
    set_retention_days,
    validate_days,
)
from ..security.rbac import CurrentUser, require_role
from ..utils import clean_reason

router = APIRouter(prefix="/api/retention", tags=["retention"])
_settings = Settings()


class RetentionItem(BaseModel):
    data_type: str
    label: str
    covers: str
    personal: bool
    days: int
    default_days: int
    is_default: bool
    pending_purge: dict[str, int]  # lo que una purga ejecutada AHORA afectaría
    updated_by: str | None = None


class RetentionOut(BaseModel):
    items: list[RetentionItem]
    scheduled_every_hours: int
    note: str


class RetentionIn(BaseModel):
    days: int
    reason: str | None = None


class PurgeIn(BaseModel):
    reason: str | None = None


@router.get("", response_model=RetentionOut)
def get_retention(db: Session = Depends(get_db), _user=Depends(require_role("admin", "operator"))):
    preview = run_purge(db, dry_run=True)
    items = []
    for data_type, meta in DATA_TYPES.items():
        row = db.get(RetentionPolicy, data_type)
        items.append(
            RetentionItem(
                data_type=data_type, label=meta["label"], covers=meta["covers"], personal=meta["personal"],
                days=get_retention_days(db, data_type), default_days=meta["default_days"],
                is_default=row is None, pending_purge=preview[data_type]["affected"],
                updated_by=row.updated_by if row else None,
            )
        )
    return RetentionOut(
        items=items,
        scheduled_every_hours=_settings.retention_purge_interval_hours,
        note=(
            "Los plazos iniciales son valores técnicos de partida, no una recomendación legal. La purga no "
            "toca las alertas ni sus notas, ni el video de Frigate/Drive (su retención se configura aparte)."
        ),
    )


@router.put("/{data_type}", response_model=RetentionItem)
def set_retention(
    data_type: str,
    body: RetentionIn,
    db: Session = Depends(get_db),
    user: CurrentUser = Depends(require_role("admin")),
):
    if data_type not in DATA_TYPES:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Tipo de dato desconocido")
    try:
        validate_days(data_type, body.days)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from None
    reason = clean_reason(body.reason, required=True)

    old = get_retention_days(db, data_type)
    if old != body.days:
        set_retention_days(db, data_type, body.days, user.username)
        append_audit(
            db, _settings.audit_hmac_key, user,
            action="retention.updated", target=f"retention:{data_type}",
            old_value={"days": old}, new_value={"days": body.days}, reason=reason,
        )
    db.commit()
    meta = DATA_TYPES[data_type]
    row = db.get(RetentionPolicy, data_type)
    return RetentionItem(
        data_type=data_type, label=meta["label"], covers=meta["covers"], personal=meta["personal"],
        days=get_retention_days(db, data_type), default_days=meta["default_days"], is_default=row is None,
        pending_purge=run_purge(db, dry_run=True)[data_type]["affected"], updated_by=row.updated_by if row else None,
    )


@router.post("/purge")
def purge_now(
    body: PurgeIn,
    db: Session = Depends(get_db),
    user: CurrentUser = Depends(require_role("admin")),
):
    """Ejecuta la purga ya (la programada corre sola cada RETENTION_PURGE_INTERVAL_HOURS)."""
    reason = clean_reason(body.reason, required=True)
    return purge_and_audit(db, _settings.audit_hmac_key, user, reason=f"Purga manual: {reason}")
