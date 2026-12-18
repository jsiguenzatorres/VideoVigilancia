"""Foto y clip de una alerta, sacados de Frigate (o de la captura que dejó un detector propio).

Endpoints de Frigate 0.17.2 verificados contra el OpenAPI de una instancia real:
  GET /api/events/{id}/snapshot.jpg
  GET /api/{camara}/recordings/{ts}/snapshot.jpg   (fotograma de la grabación en ese instante)
  GET /api/{camara}/latest.jpg                      (fotograma en vivo)
  GET /api/{camara}/start/{ts}/end/{ts}/clip.mp4    (tramo de las grabaciones; ts = segundos unix)
Nada de aquí debe tumbar el envío de la alerta: todo devuelve None / motivo en vez de lanzar."""

from __future__ import annotations

import logging
import time
from pathlib import Path

import httpx

logger = logging.getLogger(__name__)

DOWN_SECONDS = 30.0
NO_CAMERA = {"unknown", "_system", "_general", ""}


class FrigateMedia:
    def __init__(self, frigate_url: str, media_dir: str = "/media/frigate", client: httpx.Client | None = None):
        self._base = frigate_url.rstrip("/") + "/api"
        self._media_dir = Path(media_dir)
        self._client = client
        self._cameras: set[str] | None = None
        self._cameras_at = 0.0
        self._down_until = 0.0  # Frigate caído: hasta este instante no se vuelve a intentar (solo para fotos)

    # --- utilidades -----------------------------------------------------------------------------------
    def _get(self, path: str, timeout: float, params: dict | None = None,
             fast_fail: bool = False) -> httpx.Response | None:
        """GET a Frigate. Con `fast_fail` (fotos, lista de cámaras) un fallo de conexión se recuerda DOWN_SECONDS y,
        mientras tanto, no se reintenta: así una alerta no espera ~10 s por Frigate caído. El clip no lo usa."""
        if fast_fail and time.monotonic() < self._down_until:
            return None
        try:
            if self._client is not None:
                return self._client.get(self._base + path, params=params, timeout=timeout)
            return httpx.get(self._base + path, params=params, timeout=timeout)
        except httpx.HTTPError as exc:
            if fast_fail:
                self._down_until = time.monotonic() + DOWN_SECONDS
            logger.warning("Frigate no respondió en %s (%s)", path, type(exc).__name__)
            return None

    def is_frigate_camera(self, camera: str) -> bool:
        """True si Frigate conoce esa cámara. Si no se puede consultar, se asume que sí (no se esconde el botón)."""
        if camera in NO_CAMERA:
            return False
        if self._cameras is None or time.monotonic() - self._cameras_at > 60:
            resp = self._get("/config", timeout=3, fast_fail=True)
            if resp is not None and resp.status_code == 200:
                try:
                    self._cameras = set((resp.json().get("cameras") or {}).keys())
                    self._cameras_at = time.monotonic()
                except ValueError:
                    pass
        return True if self._cameras is None else camera in self._cameras

    # --- foto -----------------------------------------------------------------------------------------
    def read_detector_snapshot(self, snapshot_path: str | None) -> bytes | None:
        """Lee la captura de un detector propio, solo si está dentro del volumen de medios (el path llega por MQTT)."""
        if not snapshot_path:
            return None
        try:
            path = Path(snapshot_path).resolve()
            if not path.is_relative_to(self._media_dir.resolve()):
                logger.warning("snapshot_path fuera del volumen de medios; se ignora")
                return None
            data = path.read_bytes()
            return data or None
        except OSError:
            return None

    def snapshot(self, camera: str, event_time_ts: float | None, frigate_event_id: str | None,
                 snapshot_path: str | None) -> tuple[bytes | None, str]:
        """Devuelve (jpeg, origen). Orden: captura del detector, snapshot del evento de Frigate, fotograma de la
        grabación en el instante, fotograma en vivo."""
        data = self.read_detector_snapshot(snapshot_path)
        if data:
            return data, "detector"
        if camera in NO_CAMERA:
            return None, "sin cámara"
        candidates: list[tuple[str, str, dict | None]] = []
        if frigate_event_id:
            candidates.append(("evento", f"/events/{frigate_event_id}/snapshot.jpg", None))
        if event_time_ts:
            candidates.append(("grabación", f"/{camera}/recordings/{event_time_ts:.3f}/snapshot.jpg", None))
        candidates.append(("en vivo", f"/{camera}/latest.jpg", None))
        for origen, path, params in candidates:
            resp = self._get(path, timeout=5, params=params, fast_fail=True)
            if resp is None:
                break  # Frigate no responde: probar otro origen daría lo mismo
            if resp is not None and resp.status_code == 200 and resp.content[:2] == b"\xff\xd8":
                return resp.content, origen
        return None, "ninguno"

    # --- clip -----------------------------------------------------------------------------------------
    def clip(self, camera: str, event_ts: float, before: float, after: float,
             wait_seconds: float = 20.0, poll_seconds: float = 4.0, now=time.time, sleep=time.sleep
             ) -> tuple[bytes | None, str | None]:
        """Corta [event_ts - before, event_ts + after]. Frigate escribe los segmentos con retraso: si el final del
        tramo es muy reciente o la respuesta llega vacía, se reintenta hasta `wait_seconds`. Devuelve (mp4, motivo)."""
        if camera in NO_CAMERA:
            return None, "esta alerta no viene de una cámara con grabación"
        start, end = event_ts - before, event_ts + after
        path = f"/{camera}/start/{start:.3f}/end/{end:.3f}/clip.mp4"
        deadline = now() + wait_seconds
        ultimo = "Frigate no tiene grabación de ese momento"
        while True:
            # El fin del tramo aún no ocurrió o es tan reciente que Frigate no cerró el segmento: esperar.
            listo = now() >= end + 4
            if listo:
                resp = self._get(path, timeout=30)
                if resp is None:
                    ultimo = "no se pudo hablar con Frigate"
                elif resp.status_code == 200 and len(resp.content) > 1024:
                    return resp.content, None
                elif resp.status_code in (404, 400):
                    ultimo = "Frigate no tiene grabación de esa cámara en ese momento (¿la grabación está activa?)"
                else:
                    ultimo = f"Frigate respondió {resp.status_code}"
            if now() >= deadline:
                return None, ultimo
            sleep(poll_seconds)
