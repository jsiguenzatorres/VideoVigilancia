"""Dispara la transcripción bajo demanda de un evento "speech" de Frigate.

NOTA: la investigación confirmó que audio_transcription es bajo demanda
(no automática) y que se puede disparar "vía API o MQTT", pero el endpoint
HTTP exacto no fue verificado byte-a-byte contra una instancia real (no
documentado explícitamente en las fuentes revisadas más allá de mencionarlo
como posible). Se asume aquí `POST /api/events/<id>/transcribe` por
consistencia con el resto de la API de eventos de Frigate
(docs.frigate.video/integrations/api/). Verifica y ajusta este método
contra tu versión real de Frigate antes de confiar en producción — revisa
también si en tu versión es más fiable disparar la transcripción publicando
en un topic MQTT de comando en vez de por HTTP."""

from __future__ import annotations

import logging

import httpx

logger = logging.getLogger(__name__)


class FrigateClient:
    def __init__(self, base_url: str):
        self._base_url = base_url.rstrip("/")

    def trigger_transcription(self, event_id: str) -> None:
        url = f"{self._base_url}/events/{event_id}/transcribe"
        try:
            resp = httpx.post(url, timeout=10)
            resp.raise_for_status()
        except httpx.HTTPError as exc:
            logger.warning("No se pudo disparar transcripción para evento %s: %s", event_id, exc)
