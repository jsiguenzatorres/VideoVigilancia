from __future__ import annotations

import httpx

from vigilancia_common import UnifiedAlert

from ..config import Settings
from .base import Notifier


class HomeAssistantNotifier(Notifier):
    """Llama al servicio notify.notify de Home Assistant vía su REST API.
    Implementación básica: si tu instancia usa un servicio de notify distinto
    (ej. notify.mobile_app_xxx), ajusta `_SERVICE` o hazlo configurable por env.
    No verificado contra una instancia real de Home Assistant en este scaffold."""

    channel_name = "home_assistant"
    _SERVICE = "notify/notify"

    def __init__(self, settings: Settings):
        self._base_url = settings.home_assistant_url
        self._token = settings.home_assistant_token

    def is_configured(self) -> bool:
        return bool(self._base_url and self._token)

    def send(self, alert: UnifiedAlert) -> tuple[bool, str | None]:
        if not self.is_configured():
            return False, "HOME_ASSISTANT_URL o HOME_ASSISTANT_TOKEN no configurados"

        url = f"{self._base_url.rstrip('/')}/api/services/{self._SERVICE}"
        headers = {"Authorization": f"Bearer {self._token}", "Content-Type": "application/json"}
        body = {
            "title": f"[{alert.severity.value.upper()}] {alert.description}",
            "message": f"Cámara {alert.camera} — regla {alert.rule_triggered}",
        }
        try:
            resp = httpx.post(url, json=body, headers=headers, timeout=10)
            resp.raise_for_status()
            return True, None
        except httpx.HTTPError as exc:
            return False, str(exc)
