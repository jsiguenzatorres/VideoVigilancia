from pydantic_settings import BaseSettings, SettingsConfigDict

from .analyzer import TamperConfig


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    mqtt_host: str = "mosquitto"
    mqtt_port: int = 1883
    mqtt_username: str | None = None
    mqtt_password: str | None = None

    tamper_cameras: str = ""
    # Nombre del stream en go2rtc. "{camera}_sub" usa el sub-stream de baja resolución
    # (recomendado: se analiza a 320 px, no hace falta decodificar el stream principal).
    tamper_stream_template: str = "{camera}"
    tamper_sample_interval_seconds: float = 1.0

    tamper_covered_seconds: float = 20.0
    tamper_defocused_seconds: float = 30.0
    tamper_moved_seconds: float = 45.0
    tamper_no_signal_seconds: float = 60.0
    tamper_repeat_seconds: float = 600.0
    tamper_moved_adopt_seconds: float = 1800.0

    tamper_blur_ratio: float = 0.25
    tamper_covered_max_std: float = 12.0
    tamper_moved_max_retention: float = 0.3
    tamper_min_baseline_sharpness: float = 15.0

    # Calibración: registra lo que alertaría pero NO publica.
    tamper_dry_run: bool = False
    # Cada cuántos segundos registrar las métricas actuales vs la línea base (0 = nunca).
    tamper_log_metrics_seconds: float = 0.0

    frigate_go2rtc_base_url: str = "rtsp://frigate:8554"
    tamper_snapshot_dir: str = "/media/frigate/exports/camera-tamper-detector"
    # 0 = nunca borrar (no recomendado: el directorio crece sin límite).
    tamper_snapshot_retention_days: int = 30

    @property
    def cameras(self) -> list[str]:
        return [c.strip() for c in self.tamper_cameras.split(",") if c.strip()]

    def analyzer_config(self) -> TamperConfig:
        return TamperConfig(
            covered_seconds=self.tamper_covered_seconds,
            defocused_seconds=self.tamper_defocused_seconds,
            moved_seconds=self.tamper_moved_seconds,
            no_signal_seconds=self.tamper_no_signal_seconds,
            repeat_seconds=self.tamper_repeat_seconds,
            moved_adopt_seconds=self.tamper_moved_adopt_seconds,
            blur_ratio=self.tamper_blur_ratio,
            covered_max_std=self.tamper_covered_max_std,
            moved_max_retention=self.tamper_moved_max_retention,
            min_baseline_sharpness=self.tamper_min_baseline_sharpness,
        )
