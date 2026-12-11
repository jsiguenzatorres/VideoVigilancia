"""Asistente «doctor»: GET /api/doctor revisa la instalación y dice, check por check, qué falla y cómo
arreglarlo. Las comprobaciones de red/Frigate viven en vigilancia_common.doctor (también las usa
scripts/doctor.py desde la PC del servidor, que además ve Docker, RAM y disco: aquí dentro del
contenedor no se ven)."""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import inspect, select, text
from sqlalchemy.orm import Session
from vigilancia_common import doctor as dx

from ..audit import verify_chain
from ..config import Settings
from ..db import get_db
from ..models import AlertRule, Camera, PrivacyFeature, SiteProfile
from ..security.rbac import require_role

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/doctor", tags=["doctor"])
_settings = Settings()

EXPECTED_TABLES = {
    "alert_rules": "003_alert_rules_audit.sql",
    "audit_log": "003_alert_rules_audit.sql",
    "site_profile": "003 / 004",
    "queue_stats_log": "007_queue_stats.sql",
    "privacy_features": "011_privacy.sql",
    "retention_policy": "012_retention.sql",
    "alert_feedback": "013_alert_feedback.sql",
}


def _safe(check_id: str, title: str, fn) -> list[dx.Check]:
    """Una comprobación que revienta se reporta como fallo propio; no tumba el resto del informe."""
    try:
        result = fn()
        return result if isinstance(result, list) else [result]
    except Exception as exc:  # noqa: BLE001
        logger.exception("doctor: falló la comprobación %s", check_id)
        return [dx.Check(check_id, title, dx.WARN, f"La comprobación no pudo completarse ({exc.__class__.__name__}).")]


def _database(db: Session) -> list[dx.Check]:
    db.execute(text("SELECT 1"))
    present = set(inspect(db.get_bind()).get_table_names())
    missing = {t: f for t, f in EXPECTED_TABLES.items() if t not in present}
    checks = [dx.Check("db.connect", "Base de datos responde", dx.OK, "Conexión correcta.")]
    if missing:
        files = sorted(set(missing.values()))
        checks.append(dx.Check(
            "db.migrations", "Migraciones aplicadas", dx.FAIL, f"Faltan tablas: {', '.join(sorted(missing))}.",
            "Aplica a mano: " + "; ".join(f"docker compose exec -T postgres psql -U vigilancia -d vigilancia < postgres/init/{f}" for f in files if f.endswith('.sql')),
            {"missing_tables": sorted(missing)},
        ))
    else:
        checks.append(dx.Check("db.migrations", "Migraciones aplicadas", dx.OK, "Están todas las tablas esperadas (003 a 013)."))
    return checks


def _site(db: Session, frigate_cameras: list[str] | None) -> list[dx.Check]:
    site = db.get(SiteProfile, 1)
    checks = []
    if not site or not site.business_type:
        checks.append(dx.Check("site.profile", "Tipo de organización elegido", dx.WARN,
                               "Sin tipo de organización: todas las alertas están activas, incluidas las que necesitan modelos que no existen.",
                               "Elígelo en «Reglas de alerta» (admin) para activar solo las que corresponden."))
    else:
        checks.append(dx.Check("site.profile", "Tipo de organización elegido", dx.OK, f"Tipo: {site.business_type}."))
    if not site or not site.operating_hours:
        checks.append(dx.Check("site.hours", "Horario de operación", dx.WARN,
                               "Sin horario de operación: la alerta de presencia fuera de horario no se dispara.",
                               "Configúralo en Ajustes → Horario de operación."))
    else:
        checks.append(dx.Check("site.hours", "Horario de operación", dx.OK, "Configurado."))
    if frigate_cameras is not None:
        known = {c.frigate_name for c in db.scalars(select(Camera)).all()}
        unseen = sorted(set(frigate_cameras) - known)
        if unseen:
            checks.append(dx.Check("cameras.registered", "Cámaras de Frigate vistas por el sistema", dx.WARN,
                                   f"Sin eventos aún (no están en el panel): {', '.join(unseen)}.",
                                   "Se registran solas con el primer evento; si lleva horas, revisa que alert-orchestrator esté arriba y MQTT conectado."))
        else:
            checks.append(dx.Check("cameras.registered", "Cámaras de Frigate vistas por el sistema", dx.OK, "Todas aparecen en el panel."))
    return checks


def _rules_needing_models(db: Session) -> list[dx.Check]:
    needing = sorted(
        r.name for r in db.scalars(select(AlertRule).where(AlertRule.enabled.is_(True))).all()
        if r.requires and "modelo entrenado" in r.requires.lower()
    )
    if needing:
        return [dx.Check(
            "rules.models", "Alertas activas que necesitan un modelo entrenado", dx.WARN,
            f"Activas pero sin modelo en el repo (en desarrollo): {', '.join(needing)}.",
            "Estas alertas no dispararán hasta tener su modelo .onnx en services/<detector>/models/. No las ofrezcas al cliente como listas.",
            {"rules": needing},
        )]
    return [dx.Check("rules.models", "Alertas activas que necesitan un modelo entrenado", dx.OK, "Ninguna.")]


def _audit(db: Session) -> list[dx.Check]:
    report = verify_chain(db, _settings.audit_hmac_key)
    if report.ok:
        return [dx.Check("audit.chain", "Bitácora de auditoría íntegra", dx.OK, f"{report.entries} entradas verificadas.")]
    return [dx.Check("audit.chain", "Bitácora de auditoría íntegra", dx.FAIL, report.detail or "Cadena rota.",
                     "Alguien modificó la base por debajo de la API. Revisa quién tuvo acceso; no reescribas la bitácora.")]


@router.get("")
def run_doctor(db: Session = Depends(get_db), _user=Depends(require_role("admin"))):
    checks: list[dx.Check] = []
    checks += _safe("db", "Base de datos", lambda: _database(db))

    frigate_checks, config, stats = dx.check_frigate(_settings.frigate_url)
    checks += frigate_checks
    camera_names = sorted((config or {}).get("cameras") or {}) if config else None
    checks += _safe("site", "Sitio", lambda: _site(db, camera_names))
    if config is not None:
        checks += _safe("cameras", "Cámaras", lambda: dx.check_cameras_flow(config, stats))
        checks += _safe("rtsp", "RTSP", lambda: dx.check_rtsp(config))
        checks += _safe("hardware", "Hardware", lambda: dx.check_detectors(config, stats))
        registered = {f.feature: bool(f.enabled) for f in db.scalars(select(PrivacyFeature)).all()}
        checks += _safe("privacy", "Privacidad", lambda: dx.check_privacy_alignment(config, registered))

    ok, detail = dx.tcp_reachable(_settings.mqtt_host, _settings.mqtt_port)
    checks.append(dx.Check(
        "mqtt.reachable", "Broker MQTT alcanzable", dx.OK if ok else dx.FAIL, f"{_settings.mqtt_host}:{_settings.mqtt_port}: {detail}.",
        None if ok else "Revisa el contenedor mosquitto y MQTT_HOST/MQTT_PORT del API.",
    ))
    checks += _safe("rules", "Reglas", lambda: _rules_needing_models(db))
    checks += _safe("audit", "Auditoría", lambda: _audit(db))
    checks.append(dx.Check(
        "retention.schedule", "Purga programada de datos personales",
        dx.OK if _settings.retention_purge_interval_hours > 0 else dx.WARN,
        f"Cada {_settings.retention_purge_interval_hours} h." if _settings.retention_purge_interval_hours > 0 else "Desactivada: solo se purga a mano.",
        None if _settings.retention_purge_interval_hours > 0 else "Pon RETENTION_PURGE_INTERVAL_HOURS mayor que 0.",
    ))

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "summary": dx.summarize(checks),
        "checks": [c.as_dict() for c in checks],
        "not_covered": (
            "Desde el API no se ven Docker, RAM ni disco del equipo: corre `python scripts/doctor.py` en la PC "
            "servidor. Frigate se leyó según su documentación; no se ha probado contra una instancia real."
        ),
    }
