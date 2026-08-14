from __future__ import annotations

import json
import logging
import uuid

import paho.mqtt.client as mqtt
from vigilancia_common import Topics, UnifiedAlert

from .config import Settings

logger = logging.getLogger(__name__)


def build_mqtt_client(settings: Settings, on_alert) -> mqtt.Client:
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"gdrive-backup-{uuid.uuid4().hex[:8]}")
    if settings.mqtt_username:
        client.username_pw_set(settings.mqtt_username, settings.mqtt_password)

    def on_connect(c, userdata, flags, reason_code, properties=None):
        logger.info("Conectado a MQTT (%s), suscribiendo a %s", reason_code, Topics.ALERTS)
        c.subscribe(Topics.ALERTS)
        c.publish(Topics.GDRIVE_BACKUP_STATUS, "online", retain=True)

    def on_message(c, userdata, msg):
        try:
            payload = json.loads(msg.payload.decode("utf-8"))
            alert = UnifiedAlert.model_validate(payload)
        except Exception:
            logger.exception("Payload inválido en %s", msg.topic)
            return

        if not settings.meets_min_severity(alert.severity.value):
            return

        on_alert(alert)

    client.on_connect = on_connect
    client.on_message = on_message
    client.connect(settings.mqtt_host, settings.mqtt_port, keepalive=60)
    return client
