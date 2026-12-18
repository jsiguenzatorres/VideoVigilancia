from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, ConfigDict


def _uuid_a_texto(valor):
    """Postgres entrega los identificadores como uuid.UUID; Pydantic 2 NO convierte UUID a str por su cuenta
    (daba 500 en GET /api/alerts con alertas reales). Se convierte aquí, antes de validar."""
    return str(valor) if isinstance(valor, uuid.UUID) else valor


IdTexto = Annotated[str, BeforeValidator(_uuid_a_texto)]
IdTextoOpc = Annotated[str | None, BeforeValidator(_uuid_a_texto)]


class LoginRequest(BaseModel):
    username: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class CameraOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    frigate_name: str
    display_name: str
    location: str | None
    is_wifi: bool
    weapon_detection_enabled: bool
    audio_risk_enabled: bool
    enabled: bool
    monitor_after_hours: bool
    is_zone: bool = False


class CameraCreate(BaseModel):
    frigate_name: str
    display_name: str
    location: str | None = None
    is_wifi: bool = False
    weapon_detection_enabled: bool = False
    audio_risk_enabled: bool = True
    enabled: bool = True
    monitor_after_hours: bool = True


class CameraUpdate(BaseModel):
    """frigate_name deliberadamente no es editable — es la clave con la que
    se hace match contra los eventos entrantes (ver get_or_create_camera_id
    en alert-orchestrator/app/db.py); cambiarla desconectaría el histórico
    de esa cámara sin que se note."""

    display_name: str | None = None
    location: str | None = None
    is_wifi: bool | None = None
    weapon_detection_enabled: bool | None = None
    audio_risk_enabled: bool | None = None
    enabled: bool | None = None
    monitor_after_hours: bool | None = None


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: IdTexto
    source: str
    event_type: str
    label: str | None
    sub_label: str | None
    confidence: float | None
    severity: str
    threat_level: int | None
    started_at: datetime


class WatchlistPlateOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    plate_text: str
    reason: str | None
    severity: str
    active: bool


class WatchlistPlateCreate(BaseModel):
    plate_text: str
    reason: str | None = None
    severity: str = "high"


class AlertOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: IdTexto
    event_id: IdTextoOpc
    rule_triggered: str
    severity: str
    status: str
    channels_notified: list
    acknowledged_by: IdTextoOpc
    acknowledged_at: datetime | None
    created_at: datetime


class IncidentNoteIn(BaseModel):
    note: str


class IncidentNoteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: IdTexto
    alert_id: IdTexto
    author_id: IdTextoOpc
    note: str
    created_at: datetime


class PanicRequest(BaseModel):
    camera: str | None = None
    note: str | None = None


class AuthorizedFleetCreate(BaseModel):
    plate_text: str
    route_name: str | None = None
    camera_id: int | None = None


class AuthorizedFleetOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    plate_text: str
    route_name: str | None
    camera_id: int | None
    active: bool


class ZoneOccupancyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    zone_name: str
    object_label: str
    count: int
    capacity_threshold: int | None
    recorded_at: datetime


class PushSubscriptionKeys(BaseModel):
    p256dh: str
    auth: str


class PushSubscriptionIn(BaseModel):
    """Shape estándar del objeto que devuelve `PushSubscription.toJSON()` en
    el navegador — ver frontend/src/push.js."""

    endpoint: str
    keys: PushSubscriptionKeys


class VapidPublicKeyOut(BaseModel):
    public_key: str


class UserOut(BaseModel):
    id: str
    username: str
    email: str
    role: str
    is_active: bool


class UserCreate(BaseModel):
    username: str
    email: str
    password: str
    role: str = "viewer"


class UserUpdate(BaseModel):
    role: str | None = None
    is_active: bool | None = None


class PasswordResetIn(BaseModel):
    new_password: str


class BusinessTypeOut(BaseModel):
    id: str
    label: str
    recommended_count: int


class SiteProfileOut(BaseModel):
    business_type: str | None
    business_type_label: str | None
    applied_by: str | None
    applied_at: datetime | None
    business_types: list[BusinessTypeOut]


class SiteProfileIn(BaseModel):
    business_type: str
    reason: str | None = None


class AlertRuleOut(BaseModel):
    name: str
    title: str
    description: str
    category: str
    severity: str
    requires: str | None
    locked: bool
    enabled: bool
    recommended: bool | None  # None = aún no se eligió tipo de organización
    customized: bool
    profiles: list[str]
    uses_operating_hours: bool


class AlertRuleToggle(BaseModel):
    enabled: bool
    reason: str | None = None


class AuditEntryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    actor_username: str
    action: str
    target: str
    old_value: dict | None
    new_value: dict | None
    reason: str | None
    entry_hash: str
    prev_hash: str


class AuditVerifyOut(BaseModel):
    ok: bool
    entries: int
    head_hash: str | None
    first_invalid_id: int | None
    detail: str | None


class OperatingHoursWindow(BaseModel):
    days: list[str]
    start: str
    end: str


class OperatingHoursOut(BaseModel):
    configured: bool
    timezone: str | None
    windows: list[OperatingHoursWindow]
    closed_dates: list[str]


class OperatingHoursIn(BaseModel):
    timezone: str
    windows: list[OperatingHoursWindow]
    closed_dates: list[str] = []
    reason: str | None = None


class ReasonIn(BaseModel):
    reason: str | None = None


class QueueStatsOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    zone_name: str
    recorded_at: datetime
    length: int
    oldest_wait_seconds: int
    avg_wait_seconds: int | None
    served_recent: int
    max_length: int | None
    max_wait_seconds: int | None


class AlertFeedbackIn(BaseModel):
    verdict: str  # false_positive | confirmed
    reason: str | None = None


class AlertFeedbackOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    alert_id: IdTexto
    verdict: str
    reason: str | None
    marked_by: str
    marked_at: datetime
