from __future__ import annotations

import uuid

import paho.mqtt.client as mqtt
from vigilancia_common import Topics

from .config import Settings


def build_mqtt_client(settings: Settings) -> mqtt.Client:
    """Un solo cliente MQTT cubre todas las cámaras que corren en este proceso
    (un hilo de inferencia por cámara, ver main.py). El Last Will es a nivel
    de servicio (Topics.health), no por cámara: un cliente MQTT solo admite un
    LWT. El "online" por cámara se publica de forma informativa al arrancar,
    pero no queda cubierto automáticamente si un hilo individual muere sin
    tumbar el proceso completo — para eso, ver el log del contenedor."""

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"weapon-detector-{uuid.uuid4().hex[:8]}")
    if settings.mqtt_username:
        client.username_pw_set(settings.mqtt_username, settings.mqtt_password)

    client.will_set(Topics.health("weapon-detector"), "offline", retain=True)
    client.connect(settings.mqtt_host, settings.mqtt_port, keepalive=60)
    client.loop_start()

    client.publish(Topics.health("weapon-detector"), "online", retain=True)
    for camera in settings.cameras:
        client.publish(Topics.weapon_status(camera), "online", retain=True)

    return client
