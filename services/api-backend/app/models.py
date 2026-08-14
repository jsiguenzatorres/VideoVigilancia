"""Modelos ORM que mapean el esquema de postgres/init/001_schema.sql.
Solo se mapean las columnas que esta API necesita leer/escribir hoy;
se irán ampliando según lo requiera el dashboard (Fase 5)."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Numeric, String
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
