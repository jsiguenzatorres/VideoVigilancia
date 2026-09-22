from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    mqtt_host: str = "mosquitto"
    mqtt_port: int = 1883
    mqtt_username: str | None = None
    mqtt_password: str | None = None

    abandoned_object_cameras: str = ""
    abandoned_object_fps: int = 2
    abandoned_object_provider: str = "CPUExecutionProvider"
    abandoned_object_model_path: str = "/app/models/coco-yolox.onnx"
    abandoned_object_confidence_threshold: float = 0.5
    abandoned_object_iou_threshold: float = 0.45

    # Segundos que un bulto debe permanecer inmóvil y sin persona cerca antes de alertar.
    abandoned_object_stationary_seconds: float = 120.0
    # Distancia máxima (px, en el frame original) para considerar que una
    # persona "acompaña" al bulto.
    abandoned_object_person_distance_px: float = 150.0

    frigate_go2rtc_base_url: str = "rtsp://frigate:8554"
    snapshot_dir: str = "/media/frigate/exports/abandoned-object-detector"

    @property
    def cameras(self) -> list[str]:
        return [c.strip() for c in self.abandoned_object_cameras.split(",") if c.strip()]
