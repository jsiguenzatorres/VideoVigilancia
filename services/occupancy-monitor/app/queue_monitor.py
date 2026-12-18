"""Cola y tiempo de espera: consume frigate/events, evalúa límites de largo y de espera,
publica alertas y guarda una muestra periódica para el dashboard."""

from __future__ import annotations

import json
import logging
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone

from vigilancia_common import QueueAlert, Topics

from .config import Settings
from .db import QueueStatsLog, get_or_create_zone_pseudo_camera, get_session
from .queue_tracker import QueueSnapshot, QueueTracker

logger = logging.getLogger("occupancy-monitor")


def count_topic(zone: str, object_label: str, mode: str) -> str:
    return f"frigate/{zone}/{object_label}/active" if mode == "active" else f"frigate/{zone}/{object_label}"


class QueueMonitor:
    def __init__(self, settings: Settings, clock=time.time):
        self._settings = settings
        self._clock = clock
        self._zones = {z.zone: z for z in settings.queue_zone_configs}
        self._tracker = QueueTracker(
            set(self._zones),
            object_label=settings.queue_object,
            loitering_offset_seconds=settings.queue_loitering_offset_seconds,
            stats_window_seconds=settings.queue_stats_window_minutes * 60,
        )
        self._over_length_since: dict[str, float] = {}
        self._last_alert: dict[tuple[str, str], float] = {}
        self._last_sample: dict[str, float] = {}
        self._mqtt = None

    @property
    def enabled(self) -> bool:
        return bool(self._zones)

    def attach(self, client) -> None:
        self._mqtt = client

    def topics_to_subscribe(self) -> list[str]:
        if not self._zones:
            return []
        # Para saber si alguien espera hace falta el conteo TOTAL, no el de objetos en movimiento.
        return ["frigate/events"] + [count_topic(z, self._settings.queue_object, "all") for z in self._zones]

    def handle_message(self, topic: str, raw_payload: bytes) -> None:
        if not self._zones:
            return
        if topic == "frigate/events":
            try:
                self._tracker.on_event(json.loads(raw_payload.decode("utf-8")))
            except (ValueError, UnicodeDecodeError):
                logger.warning("Payload de frigate/events no es JSON, se ignora")
            return
        for zone in self._zones:
            if topic == count_topic(zone, self._settings.queue_object, "all"):
                try:
                    self._tracker.on_zone_count(zone, int(raw_payload.decode("utf-8").strip()), self._clock())
                except ValueError:
                    logger.warning("Payload no-entero ignorado en %s: %r", topic, raw_payload)

    def tick(self, now: float | None = None) -> None:
        """Evalúa alertas y guarda muestras. Se llama cada QUEUE_TICK_SECONDS: la espera más larga
        crece con el tiempo aunque no llegue ningún mensaje."""
        now = self._clock() if now is None else now
        for zone, cfg in self._zones.items():
            snap = self._tracker.snapshot(zone, now)

            if cfg.max_length > 0:
                if snap.length > cfg.max_length:
                    since = self._over_length_since.setdefault(zone, now)
                    if now - since >= self._settings.queue_length_sustain_seconds:
                        self._alert(zone, "length", snap, cfg.max_length, now)
                else:
                    self._over_length_since.pop(zone, None)

            if cfg.max_wait_seconds > 0 and snap.oldest_wait_seconds >= cfg.max_wait_seconds:
                self._alert(zone, "wait", snap, round(cfg.max_wait_seconds), now)

            if now - self._last_sample.get(zone, float("-inf")) >= self._settings.queue_sample_seconds:
                self._last_sample[zone] = now
                self._persist(zone, cfg, snap, now)

    def run_forever(self) -> None:
        while True:
            try:
                self.tick()
            except Exception:
                logger.exception("Fallo en el ciclo de colas")
            time.sleep(self._settings.queue_tick_seconds)

    def _fetch_in_progress(self, zone: str) -> list[dict]:
        query = urllib.parse.urlencode(
            {"in_progress": 1, "labels": self._settings.queue_object, "zones": zone, "limit": 100}
        )
        url = f"{self._settings.frigate_api_url.rstrip('/')}/events?{query}"
        with urllib.request.urlopen(url, timeout=5) as resp:  # noqa: S310 (URL de configuración propia)
            data = json.loads(resp.read().decode("utf-8"))
        if not isinstance(data, list):
            raise ValueError("respuesta inesperada de /api/events")
        return data

    def seed_from_frigate(self, now: float | None = None) -> bool:
        """Siembra la cola con los eventos en curso de Frigate. Falla de forma segura: devuelve False y
        avisa en el log (el servicio sigue y el conteo MQTT rellena después)."""
        now = self._clock() if now is None else now
        try:
            total = 0
            for zone in self._zones:
                entries = {}
                for e in self._fetch_in_progress(zone):
                    start = e.get("start_time")
                    if (
                        e.get("id") and e.get("label") == self._settings.queue_object and e.get("end_time") is None
                        and zone in (e.get("zones") or []) and isinstance(start, (int, float))
                    ):
                        entries[e["id"]] = min(float(start), now)
                total += self._tracker.seed(zone, entries)
            logger.info("Cola sembrada desde Frigate: %d persona(s) ya esperando", total)
            return True
        except Exception as exc:  # red, JSON, HTTP: nada de esto debe impedir el arranque
            logger.warning("No se pudo sembrar la cola desde Frigate (%s); se arranca vacío y se usa el conteo MQTT", exc)
            return False

    def _seed_with_retries(self) -> None:
        for attempt in range(self._settings.queue_seed_attempts):
            if self.seed_from_frigate():
                return
            if attempt + 1 < self._settings.queue_seed_attempts:
                time.sleep(self._settings.queue_seed_retry_seconds)

    def start(self) -> None:
        if self.enabled:
            if self._settings.queue_seed_from_frigate:
                threading.Thread(target=self._seed_with_retries, daemon=True).start()
            threading.Thread(target=self.run_forever, daemon=True).start()

    def _alert(self, zone: str, kind: str, snap: QueueSnapshot, threshold: int, now: float) -> None:
        last = self._last_alert.get((zone, kind))
        if last is not None and now - last < self._settings.queue_alert_cooldown_seconds:
            return
        self._last_alert[(zone, kind)] = now
        alert = QueueAlert(
            zone=zone,
            kind=kind,
            length=snap.length,
            oldest_wait_seconds=snap.oldest_wait_seconds,
            avg_wait_seconds=snap.avg_wait_seconds,
            threshold=threshold,
            timestamp=datetime.now(timezone.utc),
        )
        if self._mqtt is not None:
            self._mqtt.publish(Topics.queue_alert(zone), alert.model_dump_json(), qos=1)
        logger.warning(
            "Cola en '%s': %s (en cola=%d, espera más larga=%ds, umbral=%d)",
            zone, "demasiado larga" if kind == "length" else "espera excedida", snap.length, snap.oldest_wait_seconds, threshold,
        )

    def _persist(self, zone: str, cfg, snap: QueueSnapshot, now: float) -> None:
        session = get_session()
        try:
            session.add(
                QueueStatsLog(
                    zone_name=zone,
                    camera_id=get_or_create_zone_pseudo_camera(session, zone),
                    length=snap.length,
                    oldest_wait_seconds=snap.oldest_wait_seconds,
                    avg_wait_seconds=snap.avg_wait_seconds,
                    served_recent=snap.served_recent,
                    max_length=cfg.max_length or None,
                    max_wait_seconds=round(cfg.max_wait_seconds) or None,
                    recorded_at=datetime.fromtimestamp(now, tz=timezone.utc),
                )
            )
            session.commit()
        except Exception:
            session.rollback()
            logger.exception(
                "No se pudo guardar la muestra de cola de '%s' (¿aplicaste postgres/init/007_queue_stats.sql?)", zone
            )
        finally:
            session.close()
