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
    # Nombre del servicio de notify de Home Assistant a invocar, ej.
    # "notify/notify" (default), "notify/mobile_app_mi_telefono", etc.
    # Ver docs/home-assistant.md para cómo encontrar el tuyo.
    home_assistant_notify_service: str = "notify/notify"

    # Web Push (VAPID) — estándar abierto del navegador, sin servicio de
    # terceros ni costo. Genera el par de claves con
    # scripts/generate_vapid_keys.py. La privada NUNCA se expone vía API
    # (solo la pública, que api-backend sirve en GET /api/push/vapid-public-key).
    vapid_private_key: str | None = None
    vapid_public_key: str | None = None
    vapid_claim_email: str = "mailto:admin@tudominio.com"

    severity_critical_channels: str = "telegram,email,webhook,webpush"
    severity_high_channels: str = "telegram,email,webpush"
    severity_medium_channels: str = "telegram,webpush"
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
