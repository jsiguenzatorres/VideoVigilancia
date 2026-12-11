from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from vigilancia_common import DAYS, SITE_SCHEDULE, parse_schedule

from ..audit import append_audit
from ..config import Settings
from ..db import get_db
from ..schemas import OperatingHoursIn, OperatingHoursOut, ReasonIn
from ..security.rbac import CurrentUser, require_role
from .rules import _clean_reason, _site

router = APIRouter(prefix="/api/site/hours", tags=["hours"])

_settings = Settings()


def _out(config: dict | None) -> OperatingHoursOut:
    if not config:
        return OperatingHoursOut(configured=False, timezone=None, windows=[], closed_dates=[])
    return OperatingHoursOut(configured=True, **config)


def _normalize(body: OperatingHoursIn) -> dict:
    """Valida con el mismo parser que usa el orquestador y devuelve la config normalizada."""
    config = {
        "timezone": body.timezone.strip(),
        "windows": [
            {"days": sorted(set(w.days), key=lambda d: DAYS.index(d) if d in DAYS else 99),
             "start": w.start.strip(), "end": w.end.strip()}
            for w in body.windows
        ],
        "closed_dates": [d.strip() for d in body.closed_dates if d.strip()],
    }
    try:
        parse_schedule(SITE_SCHEDULE, config, where="horario")
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return config


@router.get("", response_model=OperatingHoursOut)
def get_hours(db: Session = Depends(get_db), _user=Depends(require_role("admin", "operator", "viewer"))):
    return _out(_site(db).operating_hours)


@router.put("", response_model=OperatingHoursOut)
def set_hours(
    body: OperatingHoursIn,
    db: Session = Depends(get_db),
    user: CurrentUser = Depends(require_role("admin")),
):
    config = _normalize(body)
    site = _site(db)
    if config == site.operating_hours:
        return _out(config)
    reason = _clean_reason(body.reason, required=True)

    previous = site.operating_hours
    site.operating_hours = config
    append_audit(
        db, _settings.audit_hmac_key, user,
        action="hours.updated", target="site:hours", old_value=previous, new_value=config, reason=reason,
    )
    db.commit()
    return _out(config)


@router.post("/clear", response_model=OperatingHoursOut)
def clear_hours(
    body: ReasonIn,
    db: Session = Depends(get_db),
    user: CurrentUser = Depends(require_role("admin")),
):
    site = _site(db)
    if not site.operating_hours:
        return _out(None)
    reason = _clean_reason(body.reason, required=True)

    previous = site.operating_hours
    site.operating_hours = None
    append_audit(
        db, _settings.audit_hmac_key, user,
        action="hours.cleared", target="site:hours", old_value=previous, new_value=None, reason=reason,
    )
    db.commit()
    return _out(None)
