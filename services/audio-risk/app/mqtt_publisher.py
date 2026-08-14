from __future__ import annotations

import uuid

import paho.mqtt.client as mqtt
from vigilancia_common import Topics

from .config import Settings


def build_mqtt_client(settings: Settings) -> mqtt.Client:
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"audio-risk-{uuid.uuid4().hex[:8]}")
    if settings.mqtt_username:
        client.username_pw_set(settings.mqtt_username, settings.mqtt_password)

    client.will_set(Topics.health("audio-risk"), "offline", retain=True)
    return client
