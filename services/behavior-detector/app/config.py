from pydantic_settings import BaseSettings, SettingsConfigDict

from .analysis import BehaviorConfig


def _names(value: str) -> list[str]:
    return [c.strip() for c in value.split(",") if c.strip()]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    mqtt_host: str = "mosquitto"
    mqtt_port: int = 1883
    mqtt_username: str | None = None
    mqtt_password: str | None = None

    # Pelea probable y persona en el suelo.
    behavior_cameras: str = ""
    # Dos personas juntas sostenido: SOLO cámaras de cajero (en otras cámaras sería ruido constante).
    behavior_close_pair_cameras: str = ""
    behavior_person_down: bool = True

    behavior_fps: int = 8
    behavior_provider: str = "CPUExecutionProvider"
    behavior_model_path: str = "/app/models/coco-yolox.onnx"
    behavior_confidence: float = 0.4
    behavior_iou_threshold: float = 0.45
    # "frigate" = analizar solo cuando Frigate ve gente en la cámara | "off" = siempre.
    behavior_gate: str = "frigate"

    behavior_min_box_height: int = 40
    behavior_proximity: float = 0.5
    behavior_fight_agitation: float = 0.55
    behavior_fight_max_pair_speed: float = 0.5
    behavior_fight_cooldown_seconds: float = 120.0
    behavior_down_ratio: float = 1.3
    behavior_down_seconds: float = 20.0
    behavior_close_pair_seconds: float = 30.0

    # Calibración: registra lo que alertaría sin publicar, y cada N s las métricas de los pares (0 = no).
    behavior_dry_run: bool = False
    behavior_log_metrics_seconds: float = 0.0

    frigate_go2rtc_base_url: str = "rtsp://frigate:8554"
    behavior_snapshot_dir: str = "/media/frigate/exports/behavior-detector"
    # Los snapshots muestran personas: retención corta. 0 = nunca borrar (no recomendado).
    behavior_snapshot_retention_days: int = 14

    @property
    def fight_cameras(self) -> list[str]:
        return _names(self.behavior_cameras)

    @property
    def close_pair_cameras(self) -> list[str]:
        return _names(self.behavior_close_pair_cameras)

    @property
    def cameras(self) -> list[str]:
        return list(dict.fromkeys(self.fight_cameras + self.close_pair_cameras))

    def features(self, camera: str) -> dict[str, bool]:
        fight = camera in self.fight_cameras
        return {"fight": fight, "person_down": fight and self.behavior_person_down,
                "close_pair": camera in self.close_pair_cameras}

    def analyzer_config(self) -> BehaviorConfig:
        return BehaviorConfig(
            min_box_height=self.behavior_min_box_height,
            proximity=self.behavior_proximity,
            fight_agitation=self.behavior_fight_agitation,
            fight_max_pair_speed=self.behavior_fight_max_pair_speed,
            fight_cooldown_seconds=self.behavior_fight_cooldown_seconds,
            down_ratio=self.behavior_down_ratio,
            down_seconds=self.behavior_down_seconds,
            close_pair_seconds=self.behavior_close_pair_seconds,
        )
