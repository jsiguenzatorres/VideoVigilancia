from typing import ClassVar

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    mqtt_host: str = "mosquitto"
    mqtt_port: int = 1883
    mqtt_username: str | None = None
    mqtt_password: str | None = None

    frigate_api_url: str = "http://frigate:5000/api"

    audio_risk_min_keyword_score: float = 0.5
    audio_transcription_timeout_seconds: int = 30

    keywords_path: str = "/app/app/keywords.yml"

    # Clases de audio_detection (YAMNet) que se consideran riesgo alto directo,
    # sin pasar por transcripción, con su score fijo. Ver frigate/config/*.yml
    # (audio.listen) — deben coincidir con esa lista.
    HIGH_RISK_AUDIO_WEIGHTS: ClassVar[dict[str, float]] = {
        "gunshot": 0.95,
        "explosion": 0.95,
        "scream": 0.85,
        "yell": 0.6,
        "glass": 0.7,
        "shatter": 0.7,
        "breaking": 0.65,
        "alarm": 0.5,
        "fire_alarm": 0.5,
        "smoke_detector": 0.5,
        "car_alarm": 0.4,
        "siren": 0.35,
    }
