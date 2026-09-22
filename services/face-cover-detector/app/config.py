from pydantic_settings import BaseSettings, SettingsConfigDict

from .confirmer import norm_label


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    mqtt_host: str = "mosquitto"
    mqtt_port: int = 1883
    mqtt_username: str | None = None
    mqtt_password: str | None = None

    face_cover_cameras: str = ""
    face_cover_fps: int = 2
    face_cover_provider: str = "CPUExecutionProvider"
    face_cover_model_path: str = "/app/models/face-cover-yolox.onnx"
    # Clases del modelo en el orden EXACTO del entrenamiento: cópialas de lo que imprimió
    # `pipeline.py download`. Sin valor por defecto a propósito: un orden equivocado etiqueta mal.
    face_cover_labels: str = ""
    # Cuáles de esas clases alertan — es una POLÍTICA del sitio, no algo técnico. Por defecto solo las que
    # ocultan el rostro por completo; mascarilla (salud), gorra y gafas quedan fuera. Sin distinguir
    # mayúsculas ni guiones/espacios ("full-face helmet" = "full_face_helmet").
    face_cover_alert_labels: str = "balaclava,full-face-helmet"
    face_cover_confidence: float = 0.5
    face_cover_iou_threshold: float = 0.45
    # Caja mínima como fracción del fotograma: en un cajero el rostro ocupa mucho; lo diminuto es ruido.
    face_cover_min_area_fraction: float = 0.005

    face_cover_hits: int = 3
    face_cover_window_seconds: float = 5.0
    face_cover_cooldown_seconds: float = 300.0

    # Calibración: registra lo que alertaría sin publicar.
    face_cover_dry_run: bool = False

    frigate_go2rtc_base_url: str = "rtsp://frigate:8554"
    face_cover_snapshot_dir: str = "/media/frigate/exports/face-cover-detector"
    # Los snapshots muestran personas: retención corta. 0 = nunca borrar (no recomendado).
    face_cover_snapshot_retention_days: int = 14

    @property
    def cameras(self) -> list[str]:
        return [c.strip() for c in self.face_cover_cameras.split(",") if c.strip()]

    @property
    def labels(self) -> tuple[str, ...]:
        return tuple(c.strip() for c in self.face_cover_labels.split(",") if c.strip())

    @property
    def alert_labels(self) -> frozenset[str]:
        return frozenset(norm_label(c) for c in self.face_cover_alert_labels.split(",") if c.strip())

    def unknown_alert_labels(self) -> list[str]:
        return sorted(self.alert_labels - {norm_label(label) for label in self.labels})
