from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://vigilancia:vigilancia@postgres:5432/vigilancia"

    # Para el puente MQTT -> WebSocket de /ws/events (app/ws.py)
    mqtt_host: str = "mosquitto"
    mqtt_port: int = 1883
    mqtt_username: str | None = None
    mqtt_password: str | None = None

    jwt_secret: str = "changeme-genera-una-clave-larga-y-aleatoria"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 480

    # Clave HMAC de la bitácora de auditoría (app/audit.py). Distinta de JWT_SECRET
    # a propósito, y NO se rota una vez que hay entradas: invalidaría la verificación
    # de todas las anteriores. Ver docs/seguridad.md.
    audit_hmac_key: str = "changeme-genera-una-clave-larga-y-aleatoria"

    api_cors_origins: str = "http://localhost:3000"

    # Purga programada de datos personales vencidos (app/retention.py). 0 = desactivada
    # (solo purga manual desde Privacidad → Retención).
    retention_purge_interval_hours: int = 6

    # Para el asistente "doctor" (GET /api/doctor, app/doctor_checks.py): dónde está Frigate.
    frigate_url: str = "http://frigate:5000"

    # Ver docs/seguridad.md — nunca actives esto en un despliegue expuesto
    # fuera de tu red local. Solo para arrancar rápido en desarrollo.
    allow_insecure_secrets: bool = False

    # Solo la clave PÚBLICA de VAPID vive aquí — la privada es exclusiva de
    # alert-orchestrator (es la única que firma envíos). Debe ser el mismo
    # valor que VAPID_PUBLIC_KEY en el .env de alert-orchestrator, generado
    # con scripts/generate_vapid_keys.py.
    vapid_public_key: str | None = None

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.api_cors_origins.split(",") if o.strip()]
