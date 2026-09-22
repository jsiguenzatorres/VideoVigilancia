from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..audit import verify_chain
from ..config import Settings
from ..db import get_db
from ..models import AuditLog
from ..schemas import AuditEntryOut, AuditVerifyOut
from ..security.rbac import require_role

# Solo lectura y solo admin. No hay endpoints para crear/editar/borrar entradas
# a propósito: las escribe únicamente el código que hace el cambio auditado.
router = APIRouter(prefix="/api/audit-log", tags=["audit"])

_settings = Settings()


@router.get("", response_model=list[AuditEntryOut])
def list_audit_log(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    action: str | None = None,
    db: Session = Depends(get_db),
    _user=Depends(require_role("admin")),
):
    stmt = select(AuditLog).order_by(AuditLog.id.desc()).limit(limit).offset(offset)
    if action:
        stmt = stmt.where(AuditLog.action == action)
    return db.scalars(stmt).all()


@router.get("/verify", response_model=AuditVerifyOut)
def verify_audit_log(db: Session = Depends(get_db), _user=Depends(require_role("admin"))):
    report = verify_chain(db, _settings.audit_hmac_key)
    return AuditVerifyOut(
        ok=report.ok,
        entries=report.entries,
        head_hash=report.head_hash,
        first_invalid_id=report.first_invalid_id,
        detail=report.detail,
    )
