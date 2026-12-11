from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    mqtt_host: str = "mosquitto"
    mqtt_port: int = 1883
    mqtt_username: str | None = None
    mqtt_password: str | None = None

    # Descripción de los dispositivos (zigbee/devices.example.yml -> zigbee/devices.yml).
    zigbee_devices_file: str = "/config/devices.yml"
