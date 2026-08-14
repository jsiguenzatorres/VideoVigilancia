"""Cliente mínimo contra la API REST de Frigate para exportar el clip de un
evento. NOTA: el endpoint de export (`POST /api/export/...`) está documentado
públicamente por Frigate, pero el polling de estado (`GET /api/exports`) no
fue verificado byte-a-byte contra una instancia real en esta investigación.
Antes de confiar en producción, prueba manualmente:
  curl -X POST http://localhost:8971/api/export/<camera>/start/<t1>/end/<t2>
  curl http://localhost:8971/api/exports
y ajusta `poll_export_ready` si el shape de la respuesta difiere."""

from __future__ import annotations

import logging
import time

import httpx

logger = logging.getLogger(__name__)


class FrigateClient:
    def __init__(self, base_url: str, poll_interval: int = 5, poll_timeout: int = 300):
        self._base_url = base_url.rstrip("/")
        self._poll_interval = poll_interval
        self._poll_timeout = poll_timeout

    def start_export(self, camera: str, start_ts: float, end_ts: float) -> str:
        url = f"{self._base_url}/export/{camera}/start/{int(start_ts)}/end/{int(end_ts)}"
        resp = httpx.post(url, timeout=30)
        resp.raise_for_status()
        data = resp.json()
        export_id = data.get("export_id") or data.get("id")
        if not export_id:
            raise RuntimeError(f"Respuesta de export sin export_id: {data}")
        return export_id

    def poll_export_ready(self, export_id: str) -> str:
        """Espera a que el export termine y devuelve la ruta del archivo
        dentro de /media/frigate/exports (ruta compartida como volumen)."""
        deadline = time.monotonic() + self._poll_timeout
        while time.monotonic() < deadline:
            resp = httpx.get(f"{self._base_url}/exports", timeout=15)
            resp.raise_for_status()
            exports = resp.json()
            match = next((e for e in exports if e.get("id") == export_id), None)
            if match and match.get("status") == "complete" and match.get("video_path"):
                return match["video_path"]
            time.sleep(self._poll_interval)
        raise TimeoutError(f"Export {export_id} no completó en {self._poll_timeout}s")
