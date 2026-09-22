from __future__ import annotations

import logging
import time
import uuid

import paho.mqtt.client as mqtt
from vigilancia_common import Topics

from .bridge import ZigbeeBridge
from .config import Settings

SERVICE = "zigbee-bridge"
logger = logging.getLogger(SERVICE)


def build_mqtt_client(settings: Settings, bridge_factory) -> mqtt.Client:
    """`bridge_factory(publish)` crea el ZigbeeBridge con la función de publicación de ESTE cliente."""
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"{SERVICE}-{uuid.uuid4().hex[:8]}")
    if settings.mqtt_username:
        client.username_pw_set(settings.mqtt_username, settings.mqtt_password)

    def publish(topic: str, payload: str, qos: int) -> None:
        info = client.publish(topic, payload, qos=qos)
        if info.rc != mqtt.MQTT_ERR_SUCCESS:
            logger.error("No se pudo publicar en %s (rc=%s): el evento se pierde", topic, info.rc)

    bridge: ZigbeeBridge = bridge_factory(publish)

    def on_connect(c, userdata, flags, reason_code, properties=None):
        for topic in bridge.topics():
            c.subscribe(topic, qos=1)
        c.publish(Topics.health(SERVICE), "online", retain=True)
        logger.info("Conectado a MQTT; %d tópicos suscritos", len(bridge.topics()))

    client.on_connect = on_connect
    client.on_message = lambda c, userdata, msg: bridge.handle_message(msg.topic, msg.payload, bool(msg.retain), time.monotonic())
    client.will_set(Topics.health(SERVICE), "offline", retain=True)
    client.connect(settings.mqtt_host, settings.mqtt_port, keepalive=60)
    client.bridge = bridge  # type: ignore[attr-defined]
    return client
