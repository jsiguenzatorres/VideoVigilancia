from __future__ import annotations

import uuid

import paho.mqtt.client as mqtt
from vigilancia_common import Topics

from .config import Settings

SERVICE = "camera-tamper-detector"


def build_mqtt_client(settings: Settings) -> mqtt.Client:
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"{SERVICE}-{uuid.uuid4().hex[:8]}")
    if settings.mqtt_username:
        client.username_pw_set(settings.mqtt_username, settings.mqtt_password)

    client.will_set(Topics.health(SERVICE), "offline", retain=True)
    client.connect(settings.mqtt_host, settings.mqtt_port, keepalive=60)
    client.loop_start()
    client.publish(Topics.health(SERVICE), "online", retain=True)
    return client
