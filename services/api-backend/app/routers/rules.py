from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session
from vigilancia_common import BUSINESS_TYPES

from ..audit import append_audit
from ..config import Settings
from ..db import get_db
from ..models import AlertRule, SiteProfile
from ..schemas import AlertRuleOut, AlertRuleToggle, BusinessTypeOut, SiteProfileIn, SiteProfileOut
from ..security.rbac import CurrentUser, require_role

router = APIRouter(tags=["rules"])

_settings = Settings()
_MIN_REASON = 5


def _site(db: Session) -> SiteProfile:
    site = db.get(SiteProfile, 1)
    if site is None:
        site = SiteProfile(id=1)
        db.add(site)
        db.flush()
    return site


def _clean_reason(reason: str | None, *, required: bool) -> str | None:
    reason = (reason or "").strip() or None
    if required and (reason is None or len(reason) < _MIN_REASON):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"Indica el motivo (mínimo {_MIN_REASON} caracteres): este cambio queda registrado en la bitácora.",
        )
    return reason


def _suggested(rule: AlertRule, business_type: str) -> bool:
    return rule.locked or business_type in (rule.profiles or [])


def _rule_out(rule: AlertRule, business_type: str | None) -> AlertRuleOut:
    recommended = None if not business_type else _suggested(rule, business_type)
    return AlertRuleOut(
        name=rule.name,
        title=rule.title,
        description=rule.description,
        category=rule.category,
        severity=rule.severity,
        requires=rule.requires,
        locked=rule.locked,
        enabled=rule.enabled,
        recommended=recommended,
        customized=recommended is not None and rule.enabled != recommended,
        profiles=list(rule.profiles or []),
        uses_operating_hours=bool(rule.uses_operating_hours),
    )


def _profile_out(db: Session) -> SiteProfileOut:
    site = _site(db)
    rules = db.scalars(select(AlertRule)).all()
    return SiteProfileOut(
        business_type=site.business_type,
        business_type_label=BUSINESS_TYPES.get(site.business_type) if site.business_type else None,
        applied_by=site.applied_by,
        applied_at=site.applied_at,
        business_types=[
            BusinessTypeOut(id=key, label=label, recommended_count=sum(_suggested(r, key) for r in rules))
            for key, label in BUSINESS_TYPES.items()
        ],
    )


@router.get("/api/site/profile", response_model=SiteProfileOut)
def get_profile(db: Session = Depends(get_db), _user=Depends(require_role("admin", "operator", "viewer"))):
    return _profile_out(db)


@router.put("/api/site/profile", response_model=SiteProfileOut)
def apply_profile(
    body: SiteProfileIn,
    db: Session = Depends(get_db),
    user: CurrentUser = Depends(require_role("admin")),
):
    """Aplica las alertas sugeridas para un tipo de organización: activa las que
    le corresponden y desactiva el resto (salvo las bloqueadas, siempre activas).
    Pisa los ajustes individuales previos; todo queda en la bitácora."""
    if body.business_type not in BUSINESS_TYPES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Tipo de organización desconocido: {body.business_type!r}")
    reason = _clean_reason(body.reason, required=True)

    now = datetime.now(timezone.utc)
    enabled_now: list[str] = []
    disabled_now: list[str] = []
    for rule in db.scalars(select(AlertRule)).all():
        target = _suggested(rule, body.business_type)
        if rule.enabled != target:
            (enabled_now if target else disabled_now).append(rule.name)
            rule.enabled, rule.updated_by, rule.updated_at = target, user.username, now

    site = _site(db)
    previous = site.business_type
    site.business_type, site.applied_by, site.applied_at = body.business_type, user.username, now
    append_audit(
        db,
        _settings.audit_hmac_key,
        user,
        action="profile.applied",
        target="site:profile",
        old_value={"business_type": previous},
        new_value={
            "business_type": body.business_type,
            "enabled": sorted(enabled_now),
            "disabled": sorted(disabled_now),
        },
        reason=reason,
    )
    db.commit()
    return _profile_out(db)


@router.get("/api/alert-rules", response_model=list[AlertRuleOut])
def list_rules(db: Session = Depends(get_db), _user=Depends(require_role("admin", "operator", "viewer"))):
    business_type = _site(db).business_type
    rules = db.scalars(select(AlertRule).order_by(AlertRule.category, AlertRule.title)).all()
    return [_rule_out(r, business_type) for r in rules]


@router.patch("/api/alert-rules/{name}", response_model=AlertRuleOut)
def toggle_rule(
    name: str,
    body: AlertRuleToggle,
    db: Session = Depends(get_db),
    user: CurrentUser = Depends(require_role("admin")),
):
    rule = db.get(AlertRule, name)
    if rule is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Alerta no encontrada")

    business_type = _site(db).business_type
    if body.enabled == rule.enabled:
        return _rule_out(rule, business_type)
    if rule.locked and not body.enabled:
        raise HTTPException(status.HTTP_409_CONFLICT, "Esta alerta es de seguridad crítica y no se puede desactivar.")
    reason = _clean_reason(body.reason, required=not body.enabled)

    rule.enabled, rule.updated_by, rule.updated_at = body.enabled, user.username, datetime.now(timezone.utc)
    out = _rule_out(rule, business_type)
    append_audit(
        db,
        _settings.audit_hmac_key,
        user,
        action="rule.enabled" if body.enabled else "rule.disabled",
        target=f"rule:{name}",
        old_value={"enabled": not body.enabled},
        new_value={"enabled": body.enabled, "business_type": business_type, "recommended": out.recommended},
        reason=reason,
    )
    db.commit()
    return out
