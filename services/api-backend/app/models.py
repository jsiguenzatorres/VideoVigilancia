"""Modelos ORM que mapean el esquema de postgres/init/001_schema.sql.
Solo se mapean las columnas que esta API necesita leer/escribir hoy;
se irán ampliando según lo requiera el dashboard (Fase 5)."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import JSON, BigInteger, Boolean, DateTime, ForeignKey, Integer, Numeric, SmallInteger, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Role(Base):
    __tablename__ = "roles"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(30), unique=True)
    description: Mapped[str | None] = mapped_column(String)
    permissions: Mapped[dict] = mapped_column(JSON, default=dict)


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    username: Mapped[str] = mapped_column(String(50), unique=True)
    email: Mapped[str] = mapped_column(String(120), unique=True)
    password_hash: Mapped[str] = mapped_column(String)
    role_id: Mapped[int] = mapped_column(ForeignKey("roles.id"))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    push_subscription: Mapped[dict | None] = mapped_column(JSON)


class Camera(Base):
    __tablename__ = "cameras"

    id: Mapped[int] = mapped_column(primary_key=True)
    frigate_name: Mapped[str] = mapped_column(String(50), unique=True)
    display_name: Mapped[str] = mapped_column(String(100))
    location: Mapped[str | None] = mapped_column(String(150))
    is_wifi: Mapped[bool] = mapped_column(Boolean, default=False)
    weapon_detection_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    audio_risk_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    monitor_after_hours: Mapped[bool] = mapped_column(Boolean, default=True)


class Event(Base):
    __tablename__ = "events"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    source: Mapped[str] = mapped_column(String(30))
    camera_id: Mapped[int | None] = mapped_column(ForeignKey("cameras.id"))
    event_type: Mapped[str] = mapped_column(String(50))
    label: Mapped[str | None] = mapped_column(String(50))
    sub_label: Mapped[str | None] = mapped_column(String(100))
    confidence: Mapped[float | None] = mapped_column(Numeric(5, 4))
    severity: Mapped[str] = mapped_column(String(20), default="info")
    threat_level: Mapped[int | None]
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class WatchlistPlate(Base):
    __tablename__ = "watchlist_plates"

    id: Mapped[int] = mapped_column(primary_key=True)
    plate_text: Mapped[str] = mapped_column(String(15), unique=True)
    reason: Mapped[str | None] = mapped_column(String)
    severity: Mapped[str] = mapped_column(String(20), default="high")
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Alert(Base):
    __tablename__ = "alerts"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    event_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("events.id"))
    rule_triggered: Mapped[str] = mapped_column(String(100))
    severity: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), default="pending")
    channels_notified: Mapped[list] = mapped_column(JSON, default=list)
    acknowledged_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class IncidentNote(Base):
    __tablename__ = "incident_notes"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    alert_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("alerts.id"))
    author_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    note: Mapped[str] = mapped_column(String)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AuthorizedFleet(Base):
    __tablename__ = "authorized_fleet"

    id: Mapped[int] = mapped_column(primary_key=True)
    plate_text: Mapped[str] = mapped_column(String(15))
    route_name: Mapped[str | None] = mapped_column(String(100))
    camera_id: Mapped[int | None] = mapped_column(ForeignKey("cameras.id"))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    added_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ZoneOccupancyLog(Base):
    __tablename__ = "zone_occupancy_log"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    zone_name: Mapped[str] = mapped_column(String(100))
    camera_id: Mapped[int | None] = mapped_column(ForeignKey("cameras.id"))
    object_label: Mapped[str] = mapped_column(String(50), default="person")
    count: Mapped[int] = mapped_column(SmallInteger)
    capacity_threshold: Mapped[int | None] = mapped_column(SmallInteger)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AlertRule(Base):
    """Catálogo + estado de cada regla (postgres/init/003_alert_rules_audit.sql).
    El catálogo lo sincroniza alert-orchestrator desde rules.yml; aquí solo se
    cambia `enabled`, y siempre junto con su entrada en audit_log."""

    __tablename__ = "alert_rules"

    name: Mapped[str] = mapped_column(String(100), primary_key=True)
    title: Mapped[str] = mapped_column(String(150))
    description: Mapped[str] = mapped_column(Text, default="")
    category: Mapped[str] = mapped_column(String(50), default="General")
    severity: Mapped[str] = mapped_column(String(20))
    requires: Mapped[str | None] = mapped_column(Text)
    locked: Mapped[bool] = mapped_column(Boolean, default=False)
    profiles: Mapped[list] = mapped_column(JSON, default=list)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    uses_operating_hours: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_by: Mapped[str | None] = mapped_column(String(50))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SiteProfile(Base):
    __tablename__ = "site_profile"

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, default=1)
    business_type: Mapped[str | None] = mapped_column(String(40))
    applied_by: Mapped[str | None] = mapped_column(String(50))
    applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    operating_hours: Mapped[dict | None] = mapped_column(JSON)


class AuditLog(Base):
    """Solo inserción (triggers en Postgres) y encadenada con HMAC — ver app/audit.py."""

    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    actor_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    actor_username: Mapped[str] = mapped_column(String(50))
    action: Mapped[str] = mapped_column(String(50))
    target: Mapped[str] = mapped_column(String(150))
    old_value: Mapped[dict | None] = mapped_column(JSON)
    new_value: Mapped[dict | None] = mapped_column(JSON)
    reason: Mapped[str | None] = mapped_column(Text)
    prev_hash: Mapped[str] = mapped_column(String(64))
    entry_hash: Mapped[str] = mapped_column(String(64), unique=True)


class QueueStatsLog(Base):
    """Muestras de cola por zona, escritas por occupancy-monitor (postgres/init/007_queue_stats.sql)."""

    __tablename__ = "queue_stats_log"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    zone_name: Mapped[str] = mapped_column(String(100))
    camera_id: Mapped[int | None] = mapped_column(ForeignKey("cameras.id"))
    length: Mapped[int] = mapped_column(SmallInteger)
    oldest_wait_seconds: Mapped[int] = mapped_column(Integer)
    avg_wait_seconds: Mapped[int | None] = mapped_column(Integer)
    served_recent: Mapped[int] = mapped_column(SmallInteger, default=0)
    max_length: Mapped[int | None] = mapped_column(SmallInteger)
    max_wait_seconds: Mapped[int | None] = mapped_column(Integer)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

