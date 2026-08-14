"""Cliente MQTT: se suscribe a los eventos de Frigate y de los microservicios
propios, los normaliza a UnifiedEvent, evalúa el motor de reglas y despacha
notificaciones + persistencia.

NOTA sobre el parseo de frigate/events y frigate/reviews: la estructura
general (before/after, campos label/sub_label/data) está documentada
públicamente por Frigate, pero no fue verificada byte-a-byte contra un
payload real en esta investigación (no había una instancia corriendo).
Antes de confiar en producción, compara contra la salida real de:
  mosquitto_sub -h localhost -p 1883 -t "frigate/events" -v
  mosquitto_sub -h localhost -p 1883 -t "frigate/reviews" -v
y ajusta las funciones parse_frigate_event / parse_frigate_review si el
path de algún campo difiere (ej. dónde queda potential_threat_level)."""

from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timezone

import paho.mqtt.client as mqtt
from vigilancia_common import AudioRiskAlert, EventSource, Topics, UnifiedAlert, UnifiedEvent, WeaponDetection

from .config import Settings
from .db import Alert, Event, NotificationLog, get_session
from .notifiers import build_notifiers
from .rules.engine import Rule, RuleEngine
from .rules.watchlist import check_watchlist_match

logger = logging.getLogger(__name__)


def parse_frigate_event(payload: dict) -> UnifiedEvent | None:
    after = payload.get("after") or {}
    if not after:
        return None

    label = after.get("label")
    sub_label = after.get("sub_label")
    if isinstance(sub_label, list):  # Frigate a veces manda [nombre, score]
        sub_label = sub_label[0] if sub_label else None

    data = after.get("data") or {}
    recognized_plate = data.get("recognized_license_plate") or data.get("plate")

    if label == "car" and (sub_label or recognized_plate):
        event_type = "plate"
        sub_label = sub_label or recognized_plate
    elif label == "person" and sub_label and sub_label != "unknown":
        event_type = "face"
    elif label in {"scream", "yell", "gunshot", "explosion", "glass", "alarm", "siren", "speech"}:
        event_type = label
    else:
        event_type = label or "unknown"

    started = after.get("start_time")
    started_at = (
        datetime.fromtimestamp(started, tz=timezone.utc) if started else datetime.now(timezone.utc)
    )

    return UnifiedEvent(
        source=EventSource.FRIGATE_EVENT,
        camera=after.get("camera", "unknown"),
        event_type=event_type,
        label=label,
        sub_label=sub_label,
        confidence=after.get("top_score") or after.get("score"),
        frigate_event_id=after.get("id"),
        payload=after,
        started_at=started_at,
    )


def parse_frigate_review(payload: dict) -> UnifiedEvent | None:
    after = payload.get("after") or {}
    if not after:
        return None

    severity = after.get("severity", "detection")
    metadata = after.get("metadata") or {}
    threat_level = metadata.get("potential_threat_level")

    started = after.get("start_time")
    started_at = (
        datetime.fromtimestamp(started, tz=timezone.utc) if started else datetime.now(timezone.utc)
    )

    data = after.get("data") or {}
    cameras = data.get("cameras") or []
    camera = cameras[0] if cameras else after.get("camera", "unknown")

    return UnifiedEvent(
        source=EventSource.FRIGATE_REVIEW,
        camera=camera,
        event_type="review",
        label=severity,
        threat_level=threat_level,
        payload=after,
        started_at=started_at,
    )


def parse_weapon_detection(payload: dict) -> UnifiedEvent:
    wd = WeaponDetection.model_validate(payload)
    return UnifiedEvent(
        source=EventSource.WEAPON_DETECTOR,
        camera=wd.camera,
        event_type="weapon",
        label=wd.label,
        confidence=wd.confidence,
        payload=wd.model_dump(mode="json"),
        started_at=wd.frame_ts,
    )


def parse_audio_risk(payload: dict) -> UnifiedEvent:
    alert = AudioRiskAlert.model_validate(payload)
    return UnifiedEvent(
        source=EventSource.AUDIO_RISK,
        camera=alert.camera,
        event_type=alert.trigger_label,
        confidence=alert.risk_score,
        frigate_event_id=alert.frigate_event_id,
        payload=alert.model_dump(mode="json"),
        started_at=alert.timestamp,
    )


class OrchestratorHandler:
    def __init__(self, settings: Settings, engine: RuleEngine):
        self._settings = settings
        self._engine = engine
        self._notifiers = build_notifiers(settings)
        self._mqtt: mqtt.Client | None = None

    def attach(self, client: mqtt.Client) -> None:
        self._mqtt = client

    def handle_message(self, topic: str, raw_payload: bytes) -> None:
        try:
            payload = json.loads(raw_payload.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            logger.warning("Payload no-JSON ignorado en topic %s", topic)
            return

        event: UnifiedEvent | None
        if topic == Topics.FRIGATE_EVENTS:
            event = parse_frigate_event(payload)
        elif topic == Topics.FRIGATE_REVIEWS:
            event = parse_frigate_review(payload)
        elif topic.startswith("vigilancia/weapon-detector/") and topic.endswith("/detection"):
            event = parse_weapon_detection(payload)
        elif topic.startswith("vigilancia/audio-risk/") and topic.endswith("/alert"):
            event = parse_audio_risk(payload)
        else:
            return

        if event is None:
            return

        self._process(event)

    def _process(self, event: UnifiedEvent) -> None:
        session = get_session()
        try:
            context = {"watchlist_match": check_watchlist_match(session, event)}
            rule = self._engine.evaluate(event, context)
            if rule is None:
                return

            self._dispatch(session, event, rule)
        finally:
            session.close()

    def _dispatch(self, session, event: UnifiedEvent, rule: Rule) -> None:
        db_event = Event(
            source=event.source.value,
            event_type=event.event_type,
            label=event.label,
            sub_label=event.sub_label,
            confidence=event.confidence,
            severity=rule.severity,
            threat_level=event.threat_level,
            payload=event.payload,
            started_at=event.started_at,
            frigate_event_id=event.frigate_event_id,
        )
        session.add(db_event)
        session.flush()

        db_alert = Alert(
            event_id=db_event.id,
            rule_triggered=rule.name,
            severity=rule.severity,
        )
        session.add(db_alert)
        session.flush()

        unified_alert = UnifiedAlert(
            alert_id=str(db_alert.id),
            event_id=str(db_event.id),
            rule_triggered=rule.name,
            source=event.source,
            camera=event.camera,
            severity=rule.severity,  # type: ignore[arg-type]
            event_type=event.event_type,
            threat_level=event.threat_level,
            description=rule.description,
            timestamp=datetime.now(timezone.utc),
        )

        channels_notified: list[str] = []
        for channel in self._settings.channels_for(rule.severity):
            notifier = self._notifiers.get(channel)
            if notifier is None:
                logger.warning("Canal desconocido en config: %s", channel)
                continue
            if not notifier.is_configured():
                logger.info("Canal %s no configurado, se omite", channel)
                continue

            ok, error = notifier.send(unified_alert)
            session.add(
                NotificationLog(
                    alert_id=db_alert.id,
                    channel=channel,
                    status="sent" if ok else "failed",
                    error=error,
                )
            )
            if ok:
                channels_notified.append(channel)

        db_alert.channels_notified = channels_notified
        db_alert.status = "sent" if channels_notified else "failed"
        session.commit()

        if self._mqtt is not None:
            self._mqtt.publish(Topics.ALERTS, unified_alert.model_dump_json(), qos=1)

        logger.info(
            "Alerta '%s' (severidad=%s, cámara=%s) despachada a %s",
            rule.name,
            rule.severity,
            event.camera,
            channels_notified or "ningún canal (sin configurar)",
        )


def build_mqtt_client(settings: Settings, engine: RuleEngine) -> mqtt.Client:
    handler = OrchestratorHandler(settings, engine)
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"alert-orchestrator-{uuid.uuid4().hex[:8]}")
    handler.attach(client)

    if settings.mqtt_username:
        client.username_pw_set(settings.mqtt_username, settings.mqtt_password)

    def on_connect(c, userdata, flags, reason_code, properties=None):
        logger.info("Conectado a MQTT (%s), suscribiendo topics", reason_code)
        c.subscribe(Topics.FRIGATE_EVENTS)
        c.subscribe(Topics.FRIGATE_REVIEWS)
        c.subscribe(Topics.WEAPON_DETECTION_WILDCARD)
        c.subscribe(Topics.AUDIO_RISK_ALERT_WILDCARD)
        c.publish(Topics.health("alert-orchestrator"), "online", retain=True)

    def on_message(c, userdata, msg):
        handler.handle_message(msg.topic, msg.payload)

    client.on_connect = on_connect
    client.on_message = on_message
    client.will_set(Topics.health("alert-orchestrator"), "offline", retain=True)

    client.connect(settings.mqtt_host, settings.mqtt_port, keepalive=60)
    return client
