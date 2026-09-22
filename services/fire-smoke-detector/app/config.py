from pydantic_settings import BaseSettings, SettingsConfigDict

from .confirmer import FIRE, SMOKE, ClassRule


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    mqtt_host: str = "mosquitto"
    mqtt_port: int = 1883
    mqtt_username: str | None = None
    mqtt_password: str | None = None

    fire_smoke_cameras: str = ""
    fire_smoke_fps: int = 2
    fire_smoke_provider: str = "CPUExecutionProvider"
    fire_smoke_model_path: str = "/app/models/fire-smoke-yolox.onnx"
    # Orden EXACTO de entrenamiento (D-Fire: smoke,fire). Deben existir "fire" y/o "smoke".
    fire_smoke_labels: str = "smoke,fire"
    fire_smoke_iou_threshold: float = 0.45

    fire_smoke_fire_confidence: float = 0.5
    fire_smoke_smoke_confidence: float = 0.5
    # Caja mínima como fracción del fotograma (filtra lucecitas lejanas).
    fire_smoke_min_area_fraction: float = 0.001

    # Fotogramas con detección dentro de la ventana para confirmar (a 2 fps).
    fire_smoke_fire_hits: int = 3
    fire_smoke_fire_window_seconds: float = 10.0
    fire_smoke_smoke_hits: int = 5
    fire_smoke_smoke_window_seconds: float = 30.0
    # Tras un aviso, silencio de esa clase en esa cámara durante tantos segundos.
    fire_smoke_cooldown_seconds: float = 120.0

    # Calibración: registra lo que alertaría sin publicar.
    fire_smoke_dry_run: bool = False

    frigate_go2rtc_base_url: str = "rtsp://frigate:8554"
    fire_smoke_snapshot_dir: str = "/media/frigate/exports/fire-smoke-detector"
    # 0 = nunca borrar (no recomendado: el directorio crece sin límite).
    fire_smoke_snapshot_retention_days: int = 30

    @property
    def cameras(self) -> list[str]:
        return [c.strip() for c in self.fire_smoke_cameras.split(",") if c.strip()]

    @property
    def labels(self) -> tuple[str, ...]:
        return tuple(c.strip() for c in self.fire_smoke_labels.split(",") if c.strip())

    @property
    def rules(self) -> dict[str, ClassRule]:
        available = set(self.labels)
        rules = {}
        if FIRE in available:
            rules[FIRE] = ClassRule(self.fire_smoke_fire_hits, self.fire_smoke_fire_window_seconds, self.fire_smoke_fire_confidence)
        if SMOKE in available:
            rules[SMOKE] = ClassRule(self.fire_smoke_smoke_hits, self.fire_smoke_smoke_window_seconds, self.fire_smoke_smoke_confidence)
        return rules
