"""Aforo por zona: lee los topics MQTT nativos de Frigate
`frigate/<zona>/<objeto>/active` (conteo de objetos activos en esa zona,
publicado como entero plano — no JSON, ver docs.frigate.video/integrations/mqtt/)
para las zonas configuradas en OCCUPANCY_ZONES, las persiste en
`zone_occupancy_log`, y publica una alerta propia si se supera el umbral de
capacidad configurado para esa zona.

No inventa nada nuevo sobre Frigate: solo consume topics que Frigate ya
publica para consumo de Home Assistant, orquestándolos hacia nuestro propio
pipeline de alertas — mismo principio rector que el resto del proyecto."""

from __future__ import annotations

import time
import uuid
from datetime import datetime, timezone

import paho.mqtt.client as mqtt
from vigilancia_common import OccupancyAlert, Topics
from vigilancia_common.logging_setup import setup_logging

from .config import Settings
from .db import ZoneOccupancyLog, get_or_create_zone_pseudo_camera, get_session, init_engine
from .queue_monitor import QueueMonitor, count_topic

logger = setup_logging("occupancy-monitor")


class OccupancyMonitor:
    def __init__(self, settings: Settings):
        self._settings = settings
        self._zones = {(zone, obj): threshold for zone, obj, threshold in settings.zones}
        self._topics = {count_topic(zone, obj, settings.occupancy_count_topic): (zone, obj) for zone, obj in self._zones}
        self._last_alert: dict[str, float] = {}
        self._mqtt: mqtt.Client | None = None

    def attach(self, client: mqtt.Client) -> None:
        self._mqtt = client

    def topics_to_subscribe(self) -> list[str]:
        return list(self._topics)

    def handle_message(self, topic: str, raw_payload: bytes) -> None:
        if topic not in self._topics:
            return
        zone, object_label = self._topics[topic]

        try:
            count = int(raw_payload.decode("utf-8").strip())
        except ValueError:
            logger.warning("Payload no-entero ignorado en %s: %r", topic, raw_payload)
            return

        threshold = self._zones[(zone, object_label)]
        self._persist(zone, object_label, count, threshold)

        if count > threshold:
            self._maybe_alert(zone, object_label, count, threshold)

    def _persist(self, zone: str, object_label: str, count: int, threshold: int) -> None:
        session = get_session()
        try:
            camera_id = get_or_create_zone_pseudo_camera(session, zone)
            session.add(
                ZoneOccupancyLog(
                    zone_name=zone,
                    camera_id=camera_id,
                    object_label=object_label,
                    count=count,
                    capacity_threshold=threshold,
                    recorded_at=datetime.now(timezone.utc),
                )
            )
            session.commit()
        finally:
            session.close()

    def _maybe_alert(self, zone: str, object_label: str, count: int, threshold: int) -> None:
        key = f"{zone}:{object_label}"
        now = time.monotonic()
        last = self._last_alert.get(key)
        if last is not None and (now - last) < self._settings.occupancy_alert_cooldown_seconds:
            return
        self._last_alert[key] = now

        alert = OccupancyAlert(
            zone=zone,
            object_label=object_label,
            count=count,
            threshold=threshold,
            timestamp=datetime.now(timezone.utc),
        )
        if self._mqtt is not None:
            self._mqtt.publish(Topics.occupancy_alert(zone), alert.model_dump_json(), qos=1)
        logger.warning("Aforo excedido en '%s': %d %s (umbral=%d)", zone, count, object_label, threshold)


def build_mqtt_client(settings: Settings, monitor: OccupancyMonitor, queue: QueueMonitor) -> mqtt.Client:
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"occupancy-monitor-{uuid.uuid4().hex[:8]}")
    monitor.attach(client)
    queue.attach(client)

    if settings.mqtt_username:
        client.username_pw_set(settings.mqtt_username, settings.mqtt_password)

    def on_connect(c, userdata, flags, reason_code, properties=None):
        topics = sorted(set(monitor.topics_to_subscribe()) | set(queue.topics_to_subscribe()))
        logger.info("Conectado a MQTT (%s), suscribiendo %d tópico(s)", reason_code, len(topics))
        for topic in topics:
            c.subscribe(topic)
        c.publish(Topics.health("occupancy-monitor"), "online", retain=True)

    def on_message(c, userdata, msg):
        monitor.handle_message(msg.topic, msg.payload)
        queue.handle_message(msg.topic, msg.payload)

    client.on_connect = on_connect
    client.on_message = on_message
    client.will_set(Topics.health("occupancy-monitor"), "offline", retain=True)
    client.connect(settings.mqtt_host, settings.mqtt_port, keepalive=60)
    return client


def main() -> None:
    settings = Settings()
    if not settings.zones and not settings.queue_zone_configs:
        raise SystemExit(
            "OCCUPANCY_ZONES y QUEUE_ZONES están vacíos — configura al menos uno: aforo "
            "'zona:objeto:umbral' (ej. sala_espera:person:80) o cola 'zona:max_largo:max_espera_min' "
            "(ej. caja_1:8:10). Ver services/occupancy-monitor/README.md."
        )

    logger.info("Aforo: %s | Colas: %s", settings.zones, settings.queue_zone_configs)
    init_engine(settings.database_url)

    monitor = OccupancyMonitor(settings)
    queue = QueueMonitor(settings)
    client = build_mqtt_client(settings, monitor, queue)
    queue.start()
    try:
        client.loop_forever()
    except KeyboardInterrupt:
        client.disconnect()


if __name__ == "__main__":
    main()
