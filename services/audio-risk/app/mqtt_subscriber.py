from __future__ import annotations

import json
import logging

import paho.mqtt.client as mqtt
from vigilancia_common import Topics

logger = logging.getLogger(__name__)

TRANSCRIPTION_TOPIC_FILTER = "frigate/+/audio/transcription"


def attach_handlers(client: mqtt.Client, on_frigate_event, on_transcription) -> None:
    def on_connect(c, userdata, flags, reason_code, properties=None):
        logger.info("Conectado a MQTT (%s)", reason_code)
        c.subscribe(Topics.FRIGATE_EVENTS)
        c.subscribe(TRANSCRIPTION_TOPIC_FILTER)
        c.publish(Topics.health("audio-risk"), "online", retain=True)

    def on_message(c, userdata, msg):
        try:
            payload = json.loads(msg.payload.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            logger.warning("Payload no-JSON ignorado en %s", msg.topic)
            return

        if msg.topic == Topics.FRIGATE_EVENTS:
            on_frigate_event(payload)
        elif msg.topic.endswith("/audio/transcription"):
            camera = msg.topic.split("/")[1]
            on_transcription(camera, payload)

    client.on_connect = on_connect
    client.on_message = on_message
