from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    mqtt_host: str = "mosquitto"
    mqtt_port: int = 1883
    mqtt_username: str | None = None
    mqtt_password: str | None = None

    database_url: str = "postgresql+psycopg://vigilancia:vigilancia@postgres:5432/vigilancia"

    rules_path: str = "/app/rules/rules.yml"

    telegram_bot_token: str | None = None
    telegram_default_chat_id: str | None = None

    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: str | None = None
    smtp_from: str | None = None

    alert_webhook_url: str | None = None

    home_assistant_url: str | None = None
    home_assistant_token: str | None = None

    severity_critical_channels: str = "telegram,email,webhook"
    severity_high_channels: str = "telegram,email"
    severity_medium_channels: str = "telegram"
    severity_low_channels: str = ""

    def channels_for(self, severity: str) -> list[str]:
        mapping = {
            "critical": self.severity_critical_channels,
            "high": self.severity_high_channels,
            "medium": self.severity_medium_channels,
            "low": self.severity_low_channels,
            "info": "",
        }
        raw = mapping.get(severity, "")
        return [c.strip() for c in raw.split(",") if c.strip()]
