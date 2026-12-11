"""Privacidad: el reconocimiento facial y el de placas nacen APAGADOS y solo se
«activan» (aquí) tras registrar finalidad, base legal, responsable y retención.

Importante — qué hace y qué NO hace esta activación:
  * Registra la decisión (quién, cuándo, para qué, base legal) en privacy_features y en la
    bitácora auditada, fija los días de retención de esos datos y habilita administrar las
    listas (placas vigiladas / rostros), que sin activación responden 409.
  * NO enciende el reconocimiento dentro de Frigate: ese interruptor sigue siendo
    `lpr.enabled` / `face_recognition.enabled` en frigate/config/config.*.yml (ver
    docs/privacidad.md). La respuesta indica el paso manual y GET /api/doctor avisa si
    Frigate y este registro no coinciden.
No es asesoría legal: las bases de abajo son categorías para ordenar el registro, no un dictamen."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..audit import append_audit
from ..config import Settings
from ..db import get_db
from ..models import PrivacyFeature
from ..retention import set_retention_days
from ..security.rbac import CurrentUser, require_role
from ..utils import clean_reason

router = APIRouter(prefix="/api/privacy", tags=["privacy"])
_settings = Settings()

FEATURES: dict[str, dict] = {
    "face_recognition": {
        "label": "Reconocimiento facial",
        "sensitive": "biométrico",
        "retention_type": "faces",
        "frigate_key": "face_recognition",
        "lists": "lista de rostros",
    },
    "lpr": {
        "label": "Reconocimiento de placas",
        "sensitive": "identificador de vehículo/persona",
        "retention_type": "plates",
        "frigate_key": "lpr",
        "lists": "placas vigiladas",
    },
}

# Categorías para ordenar el registro (NO es un dictamen legal). `otra` exige explicarla en el detalle.
LEGAL_BASES = {
    "consentimiento": "Consentimiento informado de las personas",
    "interes_legitimo": "Interés legítimo de seguridad del titular del sitio",
    "obligacion_legal": "Obligación o autorización legal expresa",
    "relacion_contractual": "Relación contractual (p. ej. empleados, con aviso previo)",
    "otra": "Otra (explicar en el detalle)",
}

MIN_PURPOSE = 20
MIN_DETAIL = 20


class FeatureOut(BaseModel):
    feature: str
    label: str
    sensitive: str
    enabled: bool
    purpose: str | None
    legal_basis: str | None
    legal_basis_detail: str | None
    responsible: str | None
    retention_days: int | None
    legal_review_confirmed: bool
    activated_by: str | None
    activated_at: datetime | None


class PrivacyOut(BaseModel):
    features: list[FeatureOut]
    legal_bases: dict[str, str]
    disclaimer: str


class FeatureIn(BaseModel):
    enabled: bool
    purpose: str | None = None
    legal_basis: str | None = None
    legal_basis_detail: str | None = None
    responsible: str | None = None
    retention_days: int | None = None
    legal_review_confirmed: bool = False
    reason: str | None = None  # obligatorio al desactivar


class FeatureChangeOut(BaseModel):
    feature: FeatureOut
    frigate_action_required: str


DISCLAIMER = (
    "Este registro ordena la decisión y la deja auditada; no es asesoría legal. La ley salvadoreña de "
    "protección de datos (noviembre de 2024) trata lo biométrico como dato sensible: confirma la base "
    "legal con un abogado local antes de activar."
)


def _row(db: Session, feature: str) -> PrivacyFeature:
    row = db.get(PrivacyFeature, feature)
    if row is None:
        row = PrivacyFeature(feature=feature, enabled=False, legal_review_confirmed=False)
        db.add(row)
        db.flush()
    return row


def _out(feature: str, row: PrivacyFeature) -> FeatureOut:
    meta = FEATURES[feature]
    return FeatureOut(
        feature=feature,
        label=meta["label"],
        sensitive=meta["sensitive"],
        enabled=bool(row.enabled),
        purpose=row.purpose,
        legal_basis=row.legal_basis,
        legal_basis_detail=row.legal_basis_detail,
        responsible=row.responsible,
        retention_days=row.retention_days,
        legal_review_confirmed=bool(row.legal_review_confirmed),
        activated_by=row.activated_by,
        activated_at=row.activated_at,
    )


def is_feature_enabled(db: Session, feature: str) -> bool:
    row = db.get(PrivacyFeature, feature)
    return bool(row and row.enabled)


def require_feature_enabled(db: Session, feature: str) -> None:
    """Gate para las listas: sin asistente completado, 409 con la ruta a seguir."""
    if not is_feature_enabled(db, feature):
        meta = FEATURES[feature]
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"{meta['label']} está apagado. Para administrar la {meta['lists']}, un administrador debe "
            "activarlo antes en Privacidad registrando finalidad y base legal.",
        )


@router.get("", response_model=PrivacyOut)
def get_privacy(db: Session = Depends(get_db), _user=Depends(require_role("admin", "operator"))):
    return PrivacyOut(
        features=[_out(name, _row(db, name)) for name in FEATURES],
        legal_bases=LEGAL_BASES,
        disclaimer=DISCLAIMER,
    )


@router.put("/features/{feature}", response_model=FeatureChangeOut)
def set_feature(
    feature: str,
    body: FeatureIn,
    db: Session = Depends(get_db),
    user: CurrentUser = Depends(require_role("admin")),
):
    if feature not in FEATURES:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Función desconocida: {feature!r}")
    meta = FEATURES[feature]
    row = _row(db, feature)
    now = datetime.now(timezone.utc)
    before = _out(feature, row).model_dump(mode="json")

    if body.enabled:
        purpose = (body.purpose or "").strip()
        detail = (body.legal_basis_detail or "").strip()
        responsible = (body.responsible or "").strip()
        if len(purpose) < MIN_PURPOSE:
            raise HTTPException(status.HTTP_400_BAD_REQUEST,
                                f"Describe la finalidad concreta (mínimo {MIN_PURPOSE} caracteres): ¿para qué se usará?")
        if body.legal_basis not in LEGAL_BASES:
            raise HTTPException(status.HTTP_400_BAD_REQUEST,
                                f"Elige la base legal: {', '.join(LEGAL_BASES)}.")
        if len(detail) < MIN_DETAIL:
            raise HTTPException(status.HTTP_400_BAD_REQUEST,
                                f"Explica la base legal elegida (mínimo {MIN_DETAIL} caracteres).")
        if len(responsible) < 3:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Indica la persona o cargo responsable del tratamiento.")
        if body.retention_days is None or not 1 <= body.retention_days <= 365:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Los días de retención deben estar entre 1 y 365.")
        if not body.legal_review_confirmed:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                "Confirma que la base legal fue revisada con asesoría legal local (este sistema no la sustituye).",
            )
        reason = clean_reason(body.reason, required=False)

        row.enabled = True
        row.purpose, row.legal_basis, row.legal_basis_detail = purpose, body.legal_basis, detail
        row.responsible, row.retention_days, row.legal_review_confirmed = responsible, body.retention_days, True
        row.activated_by, row.activated_at, row.updated_at = user.username, now, now
        set_retention_days(db, meta["retention_type"], body.retention_days, user.username)
        action = "privacy.feature.activated"
        instruction = (
            f"Falta un paso manual: en frigate/config/config.<acelerador>.yml pon `{meta['frigate_key']}.enabled: true` "
            "y reinicia Frigate (docker compose restart frigate). Ver docs/privacidad.md."
        )
    else:
        reason = clean_reason(body.reason, required=True)
        row.enabled, row.updated_at = False, now
        action = "privacy.feature.deactivated"
        instruction = (
            f"Para detenerlo también en Frigate pon `{meta['frigate_key']}.enabled: false` y reinicia Frigate. "
            "Los datos ya guardados se eliminan al vencer su retención, o antes desde Privacidad → Retención."
        )

    append_audit(
        db, _settings.audit_hmac_key, user,
        action=action, target=f"privacy:{feature}",
        old_value={"enabled": before["enabled"], "legal_basis": before["legal_basis"]},
        new_value={
            "enabled": row.enabled, "purpose": row.purpose, "legal_basis": row.legal_basis,
            "legal_basis_detail": row.legal_basis_detail, "responsible": row.responsible,
            "retention_days": row.retention_days, "legal_review_confirmed": row.legal_review_confirmed,
        },
        reason=reason,
    )
    db.commit()
    return FeatureChangeOut(feature=_out(feature, row), frigate_action_required=instruction)
