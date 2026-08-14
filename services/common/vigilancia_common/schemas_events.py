"""Schemas Pydantic de los payloads MQTT/eventos internos. Ver docs/mqtt-contract.md."""

from __future__ import annotations

from datetime import datetime
from enum import Enum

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
    timestamp: datetime
