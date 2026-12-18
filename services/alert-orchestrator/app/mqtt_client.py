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
from vigilancia_common import (
    AbandonedObjectDetection,
    AudioRiskAlert,
    BehaviorDetection,
    CameraTamperDetection,
    EventSource,
    FaceCoverDetection,
    FireSmokeDetection,
    OccupancyAlert,
    PhysicalEvent,
    QueueAlert,
    Topics,
    UnifiedAlert,
    UnifiedEvent,
    WeaponDetection,
)

from .config import Settings
from .db import Alert, Camera, Event, NotificationLog, get_or_create_camera_id, get_session
from .media import FrigateMedia
from .notifiers import build_notifiers
from .rules.catalog import SiteState
from .rules.engine import Rule, RuleEngine
from .rules.fleet import check_unauthorized_fleet_plate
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
    # Frigate puede dejar la placa leída en `data` o, según la versión, como campo de primer nivel del objeto
    # (sub_label solo se llena si la placa coincide con una conocida en su config). No está verificado contra
    # una instancia real: se aceptan las tres formas.
    recognized_plate = (data.get("recognized_license_plate") or data.get("plate")
                        or after.get("recognized_license_plate"))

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
        zones=sorted(set(after.get("current_zones") or []) | set(after.get("entered_zones") or [])),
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
        zones=list(data.get("zones") or []),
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


def parse_service_offline(topic: str, service_hint: str | None = None) -> UnifiedEvent:
    """Construye un evento sintético cuando un LWT de MQTT anuncia "offline"
    para un detector/servicio — reutiliza el mismo pipeline de reglas +
    notificadores que cualquier otro evento, en vez de un camino aparte."""
    parts = topic.split("/")
    camera = "_system"
    service = service_hint or (parts[1] if len(parts) > 1 else topic)
    if topic.startswith("vigilancia/") and topic.endswith("/status") and len(parts) == 4:
        service, camera = parts[1], parts[2]

    return UnifiedEvent(
        source=EventSource.SYSTEM,
        camera=camera,
        event_type="service_offline",
        label=service,
        payload={"service": service, "topic": topic},
        started_at=datetime.now(timezone.utc),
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


def parse_occupancy_alert(payload: dict) -> UnifiedEvent:
    alert = OccupancyAlert.model_validate(payload)
    return UnifiedEvent(
        source=EventSource.OCCUPANCY_MONITOR,
        camera=alert.zone,
        event_type="capacity_exceeded",
        label=alert.object_label,
        confidence=None,
        payload=alert.model_dump(mode="json"),
        started_at=alert.timestamp,
    )


def parse_queue_alert(payload: dict) -> UnifiedEvent:
    alert = QueueAlert.model_validate(payload)
    return UnifiedEvent(
        source=EventSource.OCCUPANCY_MONITOR,
        camera=alert.zone,
        event_type=f"queue_{alert.kind}",  # queue_length | queue_wait: cada uno con su regla
        label="person",
        payload=alert.model_dump(mode="json"),
        started_at=alert.timestamp,
    )


def parse_abandoned_object(payload: dict) -> UnifiedEvent:
    detection = AbandonedObjectDetection.model_validate(payload)
    return UnifiedEvent(
        source=EventSource.ABANDONED_OBJECT,
        camera=detection.camera,
        event_type="abandoned_object",
        label=detection.label,
        confidence=detection.confidence,
        payload=detection.model_dump(mode="json"),
        started_at=detection.frame_ts,
    )


def parse_camera_tamper(payload: dict) -> UnifiedEvent:
    # event_type = camera_<tipo>: cada tipo tiene su propia regla (y su propio texto de alerta).
    detection = CameraTamperDetection.model_validate(payload)
    return UnifiedEvent(
        source=EventSource.CAMERA_TAMPER,
        camera=detection.camera,
        event_type=f"camera_{detection.tamper_type}",
        label=detection.tamper_type,
        payload=detection.model_dump(mode="json"),
        started_at=detection.frame_ts,
    )


def parse_physical(payload: dict) -> UnifiedEvent:
    # camera = el dispositivo (no la cámara que lo cubre): así el cooldown es por puerta/sensor y no se
    # mezclan dos puertas frente a la misma cámara. La cámara asociada viaja en el payload.
    event = PhysicalEvent.model_validate(payload)
    return UnifiedEvent(
        source=EventSource.PHYSICAL,
        camera=event.device,
        event_type=event.kind,
        label=event.location,
        payload=event.model_dump(mode="json"),
        started_at=event.timestamp,
    )


def parse_behavior(payload: dict) -> UnifiedEvent:
    detection = BehaviorDetection.model_validate(payload)
    return UnifiedEvent(
        source=EventSource.BEHAVIOR,
        camera=detection.camera,
        event_type=detection.kind,  # fight | person_down | close_pair
        label="person",
        payload=detection.model_dump(mode="json"),
        started_at=detection.frame_ts,
    )


def parse_face_cover(payload: dict) -> UnifiedEvent:
    detection = FaceCoverDetection.model_validate(payload)
    return UnifiedEvent(
        source=EventSource.FACE_COVER,
        camera=detection.camera,
        event_type="face_covered",
        label=detection.label,
        confidence=detection.confidence,
        payload=detection.model_dump(mode="json"),
        started_at=detection.frame_ts,
    )


def parse_fire_smoke(payload: dict) -> UnifiedEvent:
    detection = FireSmokeDetection.model_validate(payload)
    return UnifiedEvent(
        source=EventSource.FIRE_SMOKE,
        camera=detection.camera,
        event_type=detection.label,  # fire | smoke: cada uno con su regla
        label=detection.label,
        confidence=detection.confidence,
        payload=detection.model_dump(mode="json"),
        started_at=detection.frame_ts,
    )


def parse_manual_panic(payload: dict) -> UnifiedEvent:
    """vigilancia/manual/panic — publicado por api-backend cuando un usuario
    autenticado activa el botón de pánico (POST /api/incidents/panic)."""
    return UnifiedEvent(
        source=EventSource.MANUAL,
        camera=payload.get("camera") or "_general",
        event_type="panic_button",
        payload=payload,
        started_at=datetime.now(timezone.utc),
    )


def build_media_fields(event: UnifiedEvent, camera, is_frigate_camera: bool) -> dict:
    """Campos de UnifiedAlert sobre cámara, instante y medios. `camera` es la fila de `cameras` (o None).
    El instante del evento es `started_at` de cada fuente (ver UnifiedAlert.event_time). Las zonas de aforo/cola
    llegan con el nombre de la zona en vez de una cámara: no tienen grabación propia, no ofrecen clip."""
    label = None
    if camera is not None:
        nombre = (camera.display_name or "").strip()
        lugar = (camera.location or "").strip()
        if nombre and nombre != camera.frigate_name:
            label = f"{nombre} — {lugar}" if lugar else nombre
        elif lugar:
            label = f"{camera.frigate_name} — {lugar}"
    snapshot_path = event.payload.get("snapshot_path") if isinstance(event.payload, dict) else None
    return {
        "event_time": event.started_at,
        "camera_label": label,
        "frigate_event_id": event.frigate_event_id,
        "snapshot_path": snapshot_path if isinstance(snapshot_path, str) else None,
        "clip_available": bool(is_frigate_camera),
    }


class OrchestratorHandler:
    def __init__(self, settings: Settings, engine: RuleEngine):
        self._settings = settings
        self._engine = engine
        self.media = FrigateMedia(settings.frigate_url, settings.frigate_media_dir)
        self._notifiers = build_notifiers(settings, self.media)
        self._site_state = SiteState()
        self._mqtt: mqtt.Client | None = None

    def attach(self, client: mqtt.Client) -> None:
        self._mqtt = client

    def handle_message(self, topic: str, raw_payload: bytes) -> None:
        # Los topics de status/salud/LWT llevan un payload de texto plano
        # ("online"/"offline"), no JSON — se resuelven aparte, antes de
        # intentar decodificar JSON (que fallaría y se descartaría con un
        # warning si se colara por el camino de abajo).
        if self._is_status_topic(topic):
            text = raw_payload.decode("utf-8", errors="replace").strip().lower()
            if text == "offline":
                hint = "frigate" if topic == Topics.FRIGATE_AVAILABLE else None
                self._process(parse_service_offline(topic, service_hint=hint))
            return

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
        elif topic == Topics.MANUAL_PANIC:
            event = parse_manual_panic(payload)
        elif topic.startswith("vigilancia/occupancy-monitor/") and topic.endswith("/alert"):
            event = parse_occupancy_alert(payload)
        elif topic.startswith("vigilancia/occupancy-monitor/") and topic.endswith("/queue-alert"):
            event = parse_queue_alert(payload)
        elif topic.startswith("vigilancia/abandoned-object-detector/") and topic.endswith("/detection"):
            event = parse_abandoned_object(payload)
        elif topic.startswith("vigilancia/camera-tamper-detector/") and topic.endswith("/detection"):
            event = parse_camera_tamper(payload)
        elif topic.startswith("vigilancia/fire-smoke-detector/") and topic.endswith("/detection"):
            event = parse_fire_smoke(payload)
        elif topic.startswith("vigilancia/face-cover-detector/") and topic.endswith("/detection"):
            event = parse_face_cover(payload)
        elif topic.startswith("vigilancia/behavior-detector/") and topic.endswith("/detection"):
            event = parse_behavior(payload)
        elif topic.startswith("vigilancia/physical/") and topic.endswith("/event"):
            event = parse_physical(payload)
        else:
            return

        if event is None:
            return

        self._process(event)

    @staticmethod
    def _is_status_topic(topic: str) -> bool:
        return topic == Topics.FRIGATE_AVAILABLE or (
            topic.startswith("vigilancia/") and (topic.endswith("/status") or topic.startswith("vigilancia/system/health/"))
        )

    def _process(self, event: UnifiedEvent) -> None:
        session = get_session()
        try:
            snapshot = self._site_state.snapshot(session)  # antes de escribir nada en la sesión
            camera_id = get_or_create_camera_id(
                session, event.camera, is_zone=event.source == EventSource.OCCUPANCY_MONITOR)
            context = {
                "watchlist_match": check_watchlist_match(session, event),
                "unauthorized_fleet_plate": check_unauthorized_fleet_plate(session, event, camera_id),
                "after_hours_camera": event.camera not in snapshot.silent_cameras,
            }
            rule = self._engine.evaluate(
                event, context, disabled=snapshot.disabled, site_hours=snapshot.hours
            )
            if rule is None:
                return

            self._dispatch(session, event, rule, camera_id, snapshot.hours.tz if snapshot.hours else None)
        finally:
            session.close()

    def _media_fields(self, session, event: UnifiedEvent, camera_id: int | None) -> dict:
        """Nombre visible de la cámara, instante del evento y datos para la foto/clip."""
        return build_media_fields(
            event,
            camera=session.get(Camera, camera_id) if camera_id else None,
            is_frigate_camera=self.media.is_frigate_camera(event.camera) and event.source != EventSource.OCCUPANCY_MONITOR,
        )

    def _dispatch(self, session, event: UnifiedEvent, rule: Rule, camera_id: int | None, site_tz=None) -> None:
        db_event = Event(
            source=event.source.value,
            camera_id=camera_id,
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
            **self._media_fields(session, event, camera_id),
        )
        telegram = self._notifiers.get("telegram")
        if telegram is not None:
            telegram.site_tz = site_tz  # hora local del sitio en el mensaje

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
    client.handler = handler  # type: ignore[attr-defined]  # main.py lo usa para compartir el acceso a Frigate

    if settings.mqtt_username:
        client.username_pw_set(settings.mqtt_username, settings.mqtt_password)

    def on_connect(c, userdata, flags, reason_code, properties=None):
        logger.info("Conectado a MQTT (%s), suscribiendo topics", reason_code)
        c.subscribe(Topics.FRIGATE_EVENTS)
        c.subscribe(Topics.FRIGATE_REVIEWS)
        c.subscribe(Topics.WEAPON_DETECTION_WILDCARD)
        c.subscribe(Topics.AUDIO_RISK_ALERT_WILDCARD)
        c.subscribe(Topics.MANUAL_PANIC)
        c.subscribe(Topics.OCCUPANCY_ALERT_WILDCARD)
        c.subscribe(Topics.QUEUE_ALERT_WILDCARD)
        c.subscribe(Topics.ABANDONED_OBJECT_WILDCARD)
        c.subscribe(Topics.CAMERA_TAMPER_WILDCARD)
        c.subscribe(Topics.FIRE_SMOKE_WILDCARD)
        c.subscribe(Topics.FACE_COVER_WILDCARD)
        c.subscribe(Topics.BEHAVIOR_WILDCARD)
        c.subscribe(Topics.PHYSICAL_WILDCARD)
        # Watchdog: LWT/heartbeat de cada detector + disponibilidad de Frigate.
        # Publicados desde hace tiempo por cada servicio (ver mqtt_topics.py),
        # pero nadie los escuchaba — sin esto, un detector caído es un punto
        # ciego silencioso.
        c.subscribe(Topics.SERVICE_STATUS_WILDCARD)
        c.subscribe(Topics.HEALTH_WILDCARD)
        c.subscribe(Topics.FRIGATE_AVAILABLE)
        c.publish(Topics.health("alert-orchestrator"), "online", retain=True)

    def on_message(c, userdata, msg):
        # Un mensaje malo (payload que no valida, error momentáneo de la base) no debe tumbar el servicio:
        # paho relanza la excepción desde loop_forever() y el proceso moría, perdiendo las alertas que
        # llegaran mientras Docker lo reiniciaba.
        try:
            handler.handle_message(msg.topic, msg.payload)
        except Exception:  # noqa: BLE001
            logger.exception("No se pudo procesar el mensaje de %s; se descarta y se sigue", msg.topic)

    client.on_connect = on_connect
    client.on_message = on_message
    client.will_set(Topics.health("alert-orchestrator"), "offline", retain=True)

    client.connect(settings.mqtt_host, settings.mqtt_port, keepalive=60)
    return client
