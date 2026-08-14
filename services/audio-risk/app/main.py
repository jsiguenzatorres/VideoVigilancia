from __future__ import annotations

import threading
from datetime import datetime, timezone

from vigilancia_common import AudioRiskAlert, Topics
from vigilancia_common.logging_setup import setup_logging

from .config import Settings
from .frigate_client import FrigateClient
from .keyword_matcher import KeywordMatcher
from .mqtt_publisher import build_mqtt_client
from .mqtt_subscriber import attach_handlers

logger = setup_logging("audio-risk")


class AudioRiskService:
    def __init__(self, settings: Settings, frigate_client: FrigateClient, matcher: KeywordMatcher):
        self._settings = settings
        self._frigate_client = frigate_client
        self._matcher = matcher
        self._mqtt: object | None = None

        # Correlación de transcripciones pendientes: frigate_event_id -> (Event, dict con resultado)
        self._pending: dict[str, threading.Event] = {}
        self._results: dict[str, str] = {}
        self._lock = threading.Lock()

    def attach(self, client) -> None:
        self._mqtt = client

    def on_frigate_event(self, payload: dict) -> None:
        after = payload.get("after") or {}
        label = after.get("label")
        camera = after.get("camera")
        event_id = after.get("id")
        if not label or not camera:
            return

        weights = self._settings.HIGH_RISK_AUDIO_WEIGHTS
        if label in weights:
            self._publish_alert(camera, event_id, trigger_label=label, transcript=None, matched=[], score=weights[label])
            return

        if label == "speech" and event_id:
            threading.Thread(
                target=self._handle_speech_event, args=(camera, event_id), daemon=True
            ).start()

    def _handle_speech_event(self, camera: str, event_id: str) -> None:
        wait_event = threading.Event()
        with self._lock:
            self._pending[event_id] = wait_event

        self._frigate_client.trigger_transcription(event_id)
        got_result = wait_event.wait(timeout=self._settings.audio_transcription_timeout_seconds)

        with self._lock:
            self._pending.pop(event_id, None)
            transcript = self._results.pop(event_id, None)

        if not got_result or not transcript:
            logger.info("Sin transcripción para evento %s (timeout o vacío)", event_id)
            return

        matched, score = self._matcher.match(transcript)
        if not matched:
            return  # habla normal, sin palabras de riesgo

        self._publish_alert(
            camera, event_id, trigger_label="speech", transcript=transcript, matched=matched, score=score
        )

    def on_transcription(self, camera: str, payload: dict) -> None:
        event_id = payload.get("id") or payload.get("event_id")
        text = payload.get("text") or payload.get("transcript")
        if not event_id or not text:
            return

        with self._lock:
            self._results[event_id] = text
            wait_event = self._pending.get(event_id)
        if wait_event:
            wait_event.set()

    def _publish_alert(
        self,
        camera: str,
        frigate_event_id: str | None,
        trigger_label: str,
        transcript: str | None,
        matched: list[str],
        score: float,
    ) -> None:
        if score < self._settings.audio_risk_min_keyword_score and trigger_label == "speech":
            return

        alert = AudioRiskAlert(
            camera=camera,
            frigate_event_id=frigate_event_id,
            trigger_label=trigger_label,
            transcript_excerpt=transcript[:280] if transcript else None,
            matched_keywords=matched,
            risk_score=score,
            timestamp=datetime.now(timezone.utc),
        )
        self._mqtt.publish(Topics.audio_risk_alert(camera), alert.model_dump_json(), qos=1)
        logger.warning("Alerta de audio en '%s': %s (score=%.2f)", camera, trigger_label, score)


def main() -> None:
    settings = Settings()
    frigate_client = FrigateClient(settings.frigate_api_url)
    matcher = KeywordMatcher(settings.keywords_path)

    service = AudioRiskService(settings, frigate_client, matcher)
    client = build_mqtt_client(settings)
    service.attach(client)
    attach_handlers(client, service.on_frigate_event, service.on_transcription)

    client.connect(settings.mqtt_host, settings.mqtt_port, keepalive=60)
    try:
        client.loop_forever()
    except KeyboardInterrupt:
        client.disconnect()


if __name__ == "__main__":
    main()
