from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, SmallInteger, String, create_engine, func, select
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker


class Base(DeclarativeBase):
    pass


class Camera(Base):
    __tablename__ = "cameras"

    id: Mapped[int] = mapped_column(primary_key=True)
    frigate_name: Mapped[str] = mapped_column(String(50), unique=True)
    display_name: Mapped[str] = mapped_column(String(100))


class ZoneOccupancyLog(Base):
    __tablename__ = "zone_occupancy_log"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    zone_name: Mapped[str] = mapped_column(String(100))
    camera_id: Mapped[int | None] = mapped_column(ForeignKey("cameras.id"))
    object_label: Mapped[str] = mapped_column(String(50), default="person")
    count: Mapped[int] = mapped_column(SmallInteger)
    capacity_threshold: Mapped[int | None] = mapped_column(SmallInteger)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class QueueStatsLog(Base):
    """Muestra periódica de una zona de cola (postgres/init/007_queue_stats.sql)."""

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
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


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


def get_or_create_zone_pseudo_camera(session: Session, zone_name: str) -> int | None:
    """No hay una tabla propia de "zonas" en el esquema — se reutiliza
    `cameras` como identificador de ubicación genérico (igual que hace
    alert-orchestrator con cámaras reales), creando una fila pseudo-cámara
    con el nombre de la zona la primera vez que se ve. Es una simplificación
    consciente: si más adelante hace falta distinguir zonas de cámaras reales
    en reportes, hay que añadir una tabla `zones` dedicada."""
    camera = session.scalar(select(Camera).where(Camera.frigate_name == zone_name))
    if camera is None:
        camera = Camera(frigate_name=zone_name, display_name=zone_name)
        session.add(camera)
        session.flush()
    return camera.id
