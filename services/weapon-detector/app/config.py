from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    mqtt_host: str = "mosquitto"
    mqtt_port: int = 1883
    mqtt_username: str | None = None
    mqtt_password: str | None = None

    # Cámaras a vigilar, separadas por coma. Deben existir en go2rtc/frigate config.yml.
    weapon_detector_cameras: str = "entrada_principal"
    weapon_detector_fps: int = 3
    weapon_detector_provider: str = "CPUExecutionProvider"
    weapon_detector_model_path: str = "/app/models/weapons-yolov8.onnx"
    weapon_detector_confidence_threshold: float = 0.55
    weapon_detector_iou_threshold: float = 0.45
    # "yolov8" (Ultralytics, AGPL-3.0/Enterprise) | "yolox" (Apache-2.0, recomendado).
    # Ver services/weapon-detector/README.md y app/inference.py antes de elegir.
    weapon_detector_model_format: str = "yolov8"
    # Orden de clases EXACTO con el que se entrenó el modelo (separadas por
    # coma). Debe coincidir con el labelmap generado por
    # scripts/weapon_model/pipeline.py make-exp (o el de tu propio dataset).
    weapon_detector_labels: str = "knife,pistol,rifle"
    frigate_go2rtc_base_url: str = "rtsp://frigate:8554"

    snapshot_dir: str = "/media/frigate/exports/weapon-detector"
    # 0 = nunca borrar (no recomendado — el directorio crece sin límite).
    weapon_detector_snapshot_retention_days: int = 30

    @property
    def cameras(self) -> list[str]:
        return [c.strip() for c in self.weapon_detector_cameras.split(",") if c.strip()]

    @property
    def labels(self) -> list[str]:
        return [c.strip() for c in self.weapon_detector_labels.split(",") if c.strip()]
