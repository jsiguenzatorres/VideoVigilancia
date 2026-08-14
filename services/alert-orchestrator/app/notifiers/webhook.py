from __future__ import annotations

import httpx

from vigilancia_common import UnifiedAlert

from ..config import Settings
from .base import Notifier


class WebhookNotifier(Notifier):
    """POST genérico configurable, para integrar con n8n/Node-RED/Zapier/lo que sea."""

    channel_name = "webhook"

    def __init__(self, settings: Settings):
        self._url = settings.alert_webhook_url

    def is_configured(self) -> bool:
        return bool(self._url)

    def send(self, alert: UnifiedAlert) -> tuple[bool, str | None]:
        if not self.is_configured():
            return False, "ALERT_WEBHOOK_URL no configurado"
        try:
            resp = httpx.post(self._url, json=alert.model_dump(mode="json"), timeout=10)
            resp.raise_for_status()
            return True, None
        except httpx.HTTPError as exc:
            return False, str(exc)
