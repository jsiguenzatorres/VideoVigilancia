from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict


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


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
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
