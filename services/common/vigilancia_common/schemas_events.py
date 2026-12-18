"""Schemas Pydantic de los payloads MQTT/eventos internos. Ver docs/mqtt-contract.md."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field


class AlertSeverity(str, Enum):
    INFO = "info"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class EventSource(str, Enum):
    FRIGATE_REVIEW = "frigate_review"
    FRIGATE_EVENT = "frigate_event"
    WEAPON_DETECTOR = "weapon_detector"
    AUDIO_RISK = "audio_risk"
    MANUAL = "manual"
    SYSTEM = "system"  # meta-eventos generados por el propio stack, ej. watchdog de servicios caídos
    FLEET_CONTROL = "fleet_control"
    OCCUPANCY_MONITOR = "occupancy_monitor"
    ABANDONED_OBJECT = "abandoned_object"
    CAMERA_TAMPER = "camera_tamper"
    FIRE_SMOKE = "fire_smoke"
    FACE_COVER = "face_cover"
    BEHAVIOR = "behavior"
    PHYSICAL = "physical"


class WeaponDetection(BaseModel):
    """Payload publicado por weapon-detector en vigilancia/weapon-detector/<camera>/detection."""

    camera: str
    label: str
    confidence: float = Field(ge=0.0, le=1.0)
    bbox: tuple[int, int, int, int]
    frame_ts: datetime
    snapshot_path: str | None = None


class AudioRiskAlert(BaseModel):
    """Payload publicado por audio-risk en vigilancia/audio-risk/<camera>/alert."""

    camera: str
    frigate_event_id: str | None = None
    trigger_label: str  # speech | scream | gunshot | explosion | glass | alarm | siren ...
    transcript_excerpt: str | None = None
    matched_keywords: list[str] = Field(default_factory=list)
    risk_score: float = Field(ge=0.0, le=1.0)
    timestamp: datetime


class OccupancyAlert(BaseModel):
    """Payload publicado por occupancy-monitor en vigilancia/occupancy-monitor/<zona>/alert."""

    zone: str
    object_label: str
    count: int
    threshold: int
    timestamp: datetime


class QueueAlert(BaseModel):
    """Payload publicado por occupancy-monitor en vigilancia/occupancy-monitor/<zona>/queue-alert."""

    zone: str
    kind: Literal["length", "wait"]
    length: int
    oldest_wait_seconds: int
    avg_wait_seconds: int | None = None
    threshold: int  # personas si kind = length; segundos si kind = wait
    timestamp: datetime


class AbandonedObjectDetection(BaseModel):
    """Payload publicado por abandoned-object-detector en
    vigilancia/abandoned-object-detector/<camera>/detection."""

    camera: str
    label: str  # backpack | handbag | suitcase
    confidence: float = Field(ge=0.0, le=1.0)
    bbox: tuple[int, int, int, int]
    stationary_seconds: float
    frame_ts: datetime
    snapshot_path: str | None = None


class CameraTamperDetection(BaseModel):
    """Payload publicado por camera-tamper-detector en
    vigilancia/camera-tamper-detector/<camera>/detection."""

    camera: str
    tamper_type: Literal["covered", "defocused", "moved", "no_signal"]
    duration_seconds: float
    frame_ts: datetime
    metrics: dict[str, float] = Field(default_factory=dict)  # para calibrar umbrales; vacío en no_signal
    snapshot_path: str | None = None


class FireSmokeDetection(BaseModel):
    """Payload publicado por fire-smoke-detector en
    vigilancia/fire-smoke-detector/<camera>/detection, ya confirmado en el tiempo
    (varias detecciones dentro de una ventana, no un solo fotograma)."""

    camera: str
    label: Literal["fire", "smoke"]
    confidence: float = Field(ge=0.0, le=1.0)  # la más alta de la ventana
    bbox: tuple[int, int, int, int]
    hits: int  # fotogramas con detección dentro de la ventana
    window_seconds: float
    frame_ts: datetime
    snapshot_path: str | None = None


class FaceCoverDetection(BaseModel):
    """Payload publicado por face-cover-detector en
    vigilancia/face-cover-detector/<camera>/detection, ya confirmado en el tiempo."""

    camera: str
    label: str  # clase del modelo que disparó el aviso, tal como se entrenó (ej. balaclava)
    confidence: float = Field(ge=0.0, le=1.0)  # la más alta de la ventana
    bbox: tuple[int, int, int, int]
    hits: int
    window_seconds: float
    frame_ts: datetime
    snapshot_path: str | None = None


class BehaviorDetection(BaseModel):
    """Payload publicado por behavior-detector en vigilancia/behavior-detector/<camera>/detection."""

    camera: str
    kind: Literal["fight", "person_down", "close_pair"]
    people: int  # personas involucradas
    duration_seconds: float
    bbox: tuple[int, int, int, int]
    frame_ts: datetime
    metrics: dict[str, float] = Field(default_factory=dict)  # para calibrar (agitación, velocidad del par...)
    snapshot_path: str | None = None


class PhysicalEvent(BaseModel):
    """Payload publicado por zigbee-bridge en vigilancia/physical/<dispositivo>/event."""

    device: str  # nombre del dispositivo en Zigbee2MQTT (friendly_name)
    kind: Literal["door_opened", "door_left_open", "sensor_offline", "sensor_battery_low"]
    camera: str | None = None  # cámara que cubre ese lugar, si se configuró
    location: str | None = None
    detail: str | None = None
    timestamp: datetime


class UnifiedEvent(BaseModel):
    """Representación normalizada de un evento entrante (de Frigate o de un microservicio propio),
    usada internamente por alert-orchestrator antes de evaluarlo contra las reglas."""

    source: EventSource
    camera: str
    event_type: str  # person, car, weapon, scream, gunshot, plate, face, review
    label: str | None = None
    sub_label: str | None = None
    confidence: float | None = None
    threat_level: int | None = None  # 0/1/2, de frigate review.genai si aplica
    zones: list[str] = Field(default_factory=list)  # zonas de Frigate en las que estuvo/está el objeto
    frigate_event_id: str | None = None
    payload: dict = Field(default_factory=dict)
    started_at: datetime


class UnifiedAlert(BaseModel):
    """Payload publicado por alert-orchestrator en vigilancia/alert-orchestrator/alerts."""

    alert_id: str
    event_id: str | None = None
    rule_triggered: str
    source: EventSource
    camera: str
    severity: AlertSeverity
    event_type: str
    threat_level: int | None = None
    description: str
    clip_url: str | None = None
    snapshot_url: str | None = None
    timestamp: datetime  # cuándo se despachó la alerta (NO sirve para cortar un clip: ver event_time)
    # Instante en que ocurrió lo que desencadenó la alerta, en UTC. Por fuente: evento de Frigate = su
    # start_time; detectores (cámara tapada, pelea, objeto abandonado...) = el fotograma que confirmó la
    # condición (frame_ts); aforo/cola = el momento en que el monitor la declaró; sistema = el despacho.
    event_time: datetime | None = None
    # Nombre visible de la cámara con su ubicación ("Bodega — nave 2"); None si solo hay nombre técnico.
    camera_label: str | None = None
    frigate_event_id: str | None = None
    snapshot_path: str | None = None  # captura que dejó un detector propio, si la hay
    clip_available: bool = False  # True si la cámara existe en Frigate y se puede pedir el clip
