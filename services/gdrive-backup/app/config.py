from typing import ClassVar

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    mqtt_host: str = "mosquitto"
    mqtt_port: int = 1883
    mqtt_username: str | None = None
    mqtt_password: str | None = None

    database_url: str = "postgresql+psycopg://vigilancia:vigilancia@postgres:5432/vigilancia"

    frigate_api_url: str = "http://frigate:5000/api"

    gdrive_service_account_file: str = "/secrets/gdrive-service-account.json"
    gdrive_root_folder_name: str = "Videovigilancia"

    # Solo se respaldan alertas con severidad >= a esta (info < low < medium < high < critical)
    gdrive_backup_min_severity: str = "high"

    export_poll_interval_seconds: int = 5
    export_poll_timeout_seconds: int = 300
    max_upload_retries: int = 3

    SEVERITY_ORDER: ClassVar[list[str]] = ["info", "low", "medium", "high", "critical"]

    def meets_min_severity(self, severity: str) -> bool:
        try:
            return self.SEVERITY_ORDER.index(severity) >= self.SEVERITY_ORDER.index(
                self.gdrive_backup_min_severity
            )
        except ValueError:
            return False
