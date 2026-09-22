from __future__ import annotations

import logging
import uuid

import paho.mqtt.client as mqtt
from vigilancia_common import Topics

from .config import Settings
from .gate import PresenceGate

SERVICE = "behavior-detector"
logger = logging.getLogger(SERVICE)


def count_topic(camera: str) -> str:
    return f"frigate/{camera}/person"


def handle_count(gates: dict[str, PresenceGate], topic: str, payload: bytes, now: float) -> None:
    for camera, gate in gates.items():
        if topic == count_topic(camera):
            try:
                gate.on_count(int(payload.decode("utf-8").strip()), now)
            except ValueError:
                logger.warning("Conteo no numérico ignorado en %s: %r", topic, payload)


def build_mqtt_client(settings: Settings, gates: dict[str, PresenceGate], clock) -> mqtt.Client:
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"{SERVICE}-{uuid.uuid4().hex[:8]}")
    if settings.mqtt_username:
        client.username_pw_set(settings.mqtt_username, settings.mqtt_password)

    def on_connect(c, userdata, flags, reason_code, properties=None):
        for camera in gates:
            c.subscribe(count_topic(camera))
        c.publish(Topics.health(SERVICE), "online", retain=True)

    client.on_connect = on_connect
    client.on_message = lambda c, userdata, msg: handle_count(gates, msg.topic, msg.payload, clock())
    client.will_set(Topics.health(SERVICE), "offline", retain=True)
    client.connect(settings.mqtt_host, settings.mqtt_port, keepalive=60)
    client.loop_start()
    return client
