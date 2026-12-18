"""Acceso a Postgres. Los modelos mapean solo las columnas que este servicio
necesita leer/escribir de las tablas definidas en postgres/init/001_schema.sql
(el esquema completo, incluyendo tablas que otros servicios usan, vive ahí)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, BigInteger, Boolean, Integer, DateTime, ForeignKey, Numeric, SmallInteger, String, Text, create_engine, select
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker
from vigilancia_common.db_types import PgEnumText


class Base(DeclarativeBase):
    pass


class Camera(Base):
    __tablename__ = "cameras"

    id: Mapped[int] = mapped_column(primary_key=True)
    frigate_name: Mapped[str] = mapped_column(String(50), unique=True)
    display_name: Mapped[str] = mapped_column(String(100))
    location: Mapped[str | None] = mapped_column(String(150))
    is_zone: Mapped[bool] = mapped_column(Boolean, default=False)


class Event(Base):
    __tablename__ = "events"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    source: Mapped[str] = mapped_column(PgEnumText("event_source", 30))
    camera_id: Mapped[int | None] = mapped_column(ForeignKey("cameras.id"))
    frigate_event_id: Mapped[str | None] = mapped_column(String(64))
    event_type: Mapped[str] = mapped_column(String(50))
    label: Mapped[str | None] = mapped_column(String(50))
    sub_label: Mapped[str | None] = mapped_column(String(100))
    confidence: Mapped[float | None] = mapped_column(Numeric(5, 4))
    severity: Mapped[str] = mapped_column(PgEnumText("event_severity", 20), default="info")
    threat_level: Mapped[int | None] = mapped_column(SmallInteger)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Alert(Base):
    __tablename__ = "alerts"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    event_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("events.id"))
    rule_triggered: Mapped[str] = mapped_column(String(100))
    severity: Mapped[str] = mapped_column(PgEnumText("event_severity", 20))
    status: Mapped[str] = mapped_column(PgEnumText("alert_status", 20), default="pending")
    channels_notified: Mapped[list] = mapped_column(JSON, default=list)


class ClipRequest(Base):
    """Quién pidió un clip de video por Telegram (postgres/init/015_clip_requests.sql). Solo inserción."""

    __tablename__ = "clip_requests"

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    alert_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    camera: Mapped[str | None] = mapped_column(String(50))
    chat_id: Mapped[str] = mapped_column(String(30))
    telegram_user_id: Mapped[str | None] = mapped_column(String(30))
    telegram_username: Mapped[str | None] = mapped_column(String(100))
    outcome: Mapped[str] = mapped_column(String(30))
    detail: Mapped[str | None] = mapped_column(Text)


class NotificationLog(Base):
    __tablename__ = "notification_log"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    alert_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("alerts.id"))
    channel: Mapped[str] = mapped_column(String(20))
    target: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20))
    error: Mapped[str | None] = mapped_column(String)


class WatchlistPlate(Base):
    __tablename__ = "watchlist_plates"

    id: Mapped[int] = mapped_column(primary_key=True)
    plate_text: Mapped[str] = mapped_column(String(15), unique=True)
    severity: Mapped[str] = mapped_column(PgEnumText("event_severity", 20), default="high")
    active: Mapped[bool] = mapped_column(default=True)


class KnownFace(Base):
    __tablename__ = "known_faces"

    id: Mapped[int] = mapped_column(primary_key=True)
    frigate_face_name: Mapped[str | None] = mapped_column(String(100), unique=True)
    category: Mapped[str] = mapped_column(String(20), default="known")
    active: Mapped[bool] = mapped_column(default=True)


class User(Base):
    """Solo se mapean las columnas que WebPushNotifier necesita leer
    (services/api-backend/app/models.py tiene el mapeo completo)."""

    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    is_active: Mapped[bool] = mapped_column(default=True)
    push_subscription: Mapped[dict | None] = mapped_column(JSON)


class AuthorizedFleet(Base):
    """Placas autorizadas por andén/cámara (o global si camera_id es NULL) —
    usado por rules/fleet.py para la regla `unauthorized_vehicle_in_bay`."""

    __tablename__ = "authorized_fleet"

    id: Mapped[int] = mapped_column(primary_key=True)
    plate_text: Mapped[str] = mapped_column(String(15))
    camera_id: Mapped[int | None] = mapped_column(ForeignKey("cameras.id"))
    active: Mapped[bool] = mapped_column(default=True)


class AlertRule(Base):
    """Catálogo + estado de cada regla (postgres/init/003_alert_rules_audit.sql).
    alert-orchestrator sincroniza el catálogo desde rules.yml al arrancar; `enabled`
    solo lo cambia api-backend (con su entrada en audit_log)."""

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


class SiteProfile(Base):
    __tablename__ = "site_profile"

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    business_type: Mapped[str | None] = mapped_column(String(40))


def get_or_create_camera_id(session: Session, frigate_name: str | None, is_zone: bool = False) -> int | None:
    """Resuelve el id de `cameras` a partir del nombre usado en Frigate,
    creando la fila si es la primera vez que se ve esa cámara (hoy no hay
    ninguna sincronización automática entre frigate/config/*.yml y esta
    tabla — ver TODO en services/api-backend/app/routers/cameras.py). Sin
    esto, `events.camera_id` y las reglas de control de flota por cámara
    (que necesitan ese id) no tienen nada a qué engancharse."""
    if not frigate_name or frigate_name in {"unknown", "_system", "_general"}:
        return None

    camera = session.scalar(select(Camera).where(Camera.frigate_name == frigate_name))
    if camera is None:
        camera = Camera(frigate_name=frigate_name, display_name=frigate_name, is_zone=is_zone)
        session.add(camera)
        session.flush()
    return camera.id


_engine = None
SessionLocal: sessionmaker[Session] | None = None


def init_engine(database_url: str) -> None:
    global _engine, SessionLocal
    _engine = create_engine(database_url, pool_pre_ping=True)
    SessionLocal = sessionmaker(bind=_engine, expire_on_commit=False)


def get_session() -> Session:
    if SessionLocal is None:
        raise RuntimeError("init_engine() no fue llamado antes de get_session()")
    return SessionLocal()
