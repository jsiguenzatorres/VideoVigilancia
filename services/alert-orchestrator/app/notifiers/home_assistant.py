from __future__ import annotations

import httpx

from vigilancia_common import UnifiedAlert

from ..config import Settings
from .base import Notifier


class HomeAssistantNotifier(Notifier):
    """Llama a un servicio de notify de Home Assistant vía su REST API
    (long-lived access token). El nombre del servicio es configurable con
    HOME_ASSISTANT_NOTIFY_SERVICE (por defecto "notify/notify"; para enviar a
    un teléfono específico suele ser "notify/mobile_app_<nombre>" — revisa
    Configuración > Automatizaciones > Servicios en tu instancia).

    Ver docs/home-assistant.md para la alternativa recomendada (suscribir HA
    directamente al topic MQTT vigilancia/alert-orchestrator/alerts en vez de
    depender de este endpoint REST), que evita tener que adivinar el shape
    exacto de la API de HA."""

    channel_name = "home_assistant"

    def __init__(self, settings: Settings):
        self._base_url = settings.home_assistant_url
        self._token = settings.home_assistant_token
        self._service = settings.home_assistant_notify_service

    def is_configured(self) -> bool:
        return bool(self._base_url and self._token)

    def send(self, alert: UnifiedAlert) -> tuple[bool, str | None]:
        if not self.is_configured():
            return False, "HOME_ASSISTANT_URL o HOME_ASSISTANT_TOKEN no configurados"

        url = f"{self._base_url.rstrip('/')}/api/services/{self._service}"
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
