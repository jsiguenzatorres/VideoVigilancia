from dataclasses import dataclass

from pydantic_settings import BaseSettings, SettingsConfigDict


@dataclass(frozen=True)
class QueueZone:
    zone: str
    max_length: int  # 0 = sin límite de largo
    max_wait_seconds: float  # 0 = sin límite de espera


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    mqtt_host: str = "mosquitto"
    mqtt_port: int = 1883
    mqtt_username: str | None = None
    mqtt_password: str | None = None

    database_url: str = "postgresql+psycopg://vigilancia:vigilancia@postgres:5432/vigilancia"

    # Zonas a vigilar: "zona:objeto:umbral" separadas por coma. La zona debe
    # existir en frigate/config/*.yml (bloque `zones:` de alguna cámara) —
    # este servicio no tiene forma de descubrir zonas por sí solo, así que
    # se le dice explícitamente cuáles mirar (mismo patrón que
    # WEAPON_DETECTOR_CAMERAS en weapon-detector).
    occupancy_zones: str = ""

    # Cooldown para no republicar la misma alerta de aforo excedido en cada
    # cambio de conteo (Frigate publica muy seguido).
    occupancy_alert_cooldown_seconds: int = 300

    # Qué tópico de Frigate se lee para el conteo: "all" = frigate/<zona>/<objeto> (todos los objetos
    # en la zona) | "active" = .../active (solo los que se mueven: una sala de espera con gente
    # sentada quedaría subcontada). Ver README.
    occupancy_count_topic: str = "all"

    # Colas y tiempos de espera: "zona:max_largo:max_espera_min" separadas por coma; 0 desactiva ese
    # criterio. La zona debe estar en frigate/config con `loitering_time` (para no contar a quien solo pasa).
    queue_zones: str = ""
    queue_object: str = "person"
    # Segundos de `loitering_time` de la zona en Frigate: esa espera previa no se ve, se suma.
    queue_loitering_offset_seconds: float = 0.0
    # El largo debe superar el máximo tanto tiempo seguido antes de alertar (evita picos sueltos).
    queue_length_sustain_seconds: float = 30.0
    queue_alert_cooldown_seconds: int = 600
    queue_stats_window_minutes: float = 30.0
    queue_tick_seconds: float = 10.0
    # Al arrancar se consulta la API de Frigate por quien ya estaba en la zona (Frigate no republica
    # eventos de objetos quietos). Si no responde, se arranca igual y se usa el conteo MQTT.
    queue_seed_from_frigate: bool = True
    frigate_api_url: str = "http://frigate:5000/api"
    queue_seed_attempts: int = 3
    queue_seed_retry_seconds: float = 10.0
    queue_sample_seconds: float = 60.0

    @property
    def queue_zone_configs(self) -> list[QueueZone]:
        result = []
        for chunk in self.queue_zones.split(","):
            chunk = chunk.strip()
            if not chunk:
                continue
            parts = chunk.split(":")
            try:
                if len(parts) != 3 or not parts[0].strip():
                    raise ValueError
                max_length, max_wait_minutes = int(parts[1]), float(parts[2])
                if max_length < 0 or max_wait_minutes < 0:
                    raise ValueError
            except ValueError:
                raise ValueError(
                    f"QUEUE_ZONES: '{chunk}' no cumple zona:max_largo:max_espera_min (números >= 0; 0 = sin límite)"
                ) from None
            result.append(QueueZone(parts[0].strip(), max_length, max_wait_minutes * 60))
        return result

    @property
    def zones(self) -> list[tuple[str, str, int]]:
        result = []
        for chunk in self.occupancy_zones.split(","):
            chunk = chunk.strip()
            if not chunk:
                continue
            zone, object_label, threshold = chunk.split(":")
            result.append((zone, object_label, int(threshold)))
        return result
