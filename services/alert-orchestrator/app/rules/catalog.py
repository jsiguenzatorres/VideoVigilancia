"""Catálogo de reglas en Postgres: sincronización desde rules.yml al arrancar y
lectura (con caché corto) del estado que el admin define en el dashboard:
alertas desactivadas, horario de operación y cámaras de 24 h."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass

from sqlalchemy import JSON, Boolean, Column, MetaData, SmallInteger, String, Table, select
from sqlalchemy.orm import Session
from vigilancia_common import SITE_SCHEDULE, Schedule, parse_schedule

from ..db import AlertRule, SiteProfile
from .engine import Rule

logger = logging.getLogger(__name__)

# Lecturas de solo unas columnas, sin pasar por los modelos ORM: si falta una
# migración, esa lectura falla sola y el orquestador sigue alertando (un modelo
# ORM con una columna inexistente rompería TODA consulta de esa tabla).
_columns = MetaData()
_site_profile = Table("site_profile", _columns, Column("id", SmallInteger), Column("operating_hours", JSON))
_cameras = Table("cameras", _columns, Column("frigate_name", String), Column("monitor_after_hours", Boolean))


def sync_catalog(session: Session, rules: list[Rule]) -> None:
    """Refleja rules.yml en alert_rules sin tocar `enabled` de las filas que ya existen.

    Una regla nueva (ej. tras actualizar el sistema) nace activada si aún no hay
    tipo de organización elegido, o según la sugerencia de ese tipo si ya lo hay.
    Las que ya no están en rules.yml se borran del catálogo."""
    profile = session.get(SiteProfile, 1)
    business_type = profile.business_type if profile else None

    existing = {row.name: row for row in session.scalars(select(AlertRule))}
    for rule in rules:
        row = existing.get(rule.name)
        if row is None:
            row = AlertRule(name=rule.name, enabled=not business_type or rule.locked or business_type in rule.profiles)
            session.add(row)
        row.title = rule.title or rule.name
        row.description = rule.description
        row.category = rule.category
        row.severity = rule.severity
        row.requires = rule.requires
        row.locked = rule.locked
        row.profiles = list(rule.profiles)
        row.uses_operating_hours = rule.uses_operating_hours
        if rule.locked:
            row.enabled = True

    current = {rule.name for rule in rules}
    for name, row in existing.items():
        if name not in current:
            session.delete(row)
    session.commit()


@dataclass(frozen=True)
class SiteSnapshot:
    disabled: frozenset[str] = frozenset()
    hours: Schedule | None = None  # horario de operación; None = sin configurar
    silent_cameras: frozenset[str] = frozenset()  # cámaras de 24 h: sin alertas fuera de horario


class SiteState:
    """Estado configurable desde el dashboard, con caché para no consultar Postgres
    en cada mensaje MQTT. Si una lectura falla (ej. migración sin aplicar) se conserva
    el último valor conocido: es preferible seguir alertando que dejar de vigilar.
    Se debe pedir al INICIO de cada mensaje, antes de escribir nada en la sesión, porque
    ante un fallo hace rollback."""

    def __init__(self, ttl_seconds: float = 10.0):
        self._ttl = ttl_seconds
        self._snapshot = SiteSnapshot()
        self._loaded_at: float | None = None

    def snapshot(self, session: Session) -> SiteSnapshot:
        now = time.monotonic()
        if self._loaded_at is None or now - self._loaded_at >= self._ttl:
            previous = self._snapshot
            self._snapshot = SiteSnapshot(
                disabled=self._read(session, "alert_rules", self._load_disabled, previous.disabled),
                hours=self._read(session, "el horario de operación", self._load_hours, previous.hours),
                silent_cameras=self._read(session, "cameras", self._load_silent_cameras, previous.silent_cameras),
            )
            self._loaded_at = now
        return self._snapshot

    @staticmethod
    def _read(session: Session, what: str, load, fallback):
        try:
            return load(session)
        except Exception:
            session.rollback()
            logger.exception("No se pudo leer %s (¿migración pendiente?); se conserva el último valor", what)
            return fallback

    @staticmethod
    def _load_disabled(session: Session) -> frozenset[str]:
        names = session.scalars(
            select(AlertRule.name).where(AlertRule.enabled.is_(False), AlertRule.locked.is_(False))
        ).all()
        return frozenset(names)

    @staticmethod
    def _load_hours(session: Session) -> Schedule | None:
        raw = session.scalar(select(_site_profile.c.operating_hours).where(_site_profile.c.id == 1))
        return parse_schedule(SITE_SCHEDULE, raw, where="horario de operación") if raw else None

    @staticmethod
    def _load_silent_cameras(session: Session) -> frozenset[str]:
        names = session.scalars(select(_cameras.c.frigate_name).where(_cameras.c.monitor_after_hours.is_(False))).all()
        return frozenset(names)
