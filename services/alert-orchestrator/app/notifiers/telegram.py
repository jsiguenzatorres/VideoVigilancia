from __future__ import annotations

import html

import httpx

from vigilancia_common import UnifiedAlert

from ..config import Settings
from .base import Notifier


class TelegramNotifier(Notifier):
    channel_name = "telegram"

    def __init__(self, settings: Settings):
        self._token = settings.telegram_bot_token
        self._chat_id = settings.telegram_default_chat_id

    def is_configured(self) -> bool:
        return bool(self._token and self._chat_id)

    def send(self, alert: UnifiedAlert) -> tuple[bool, str | None]:
        if not self.is_configured():
            return False, "TELEGRAM_BOT_TOKEN o TELEGRAM_DEFAULT_CHAT_ID no configurados"

        # HTML y no Markdown: nombres como "panic_button" o "camera_covered"
        # llevan guion bajo y Telegram rechaza el mensaje entero (400) al no
        # poder cerrar la entidad. Con html.escape cualquier texto es seguro.
        e = html.escape
        text = (
            f"🚨 <b>{e(alert.severity.value.upper())}</b> — {e(alert.description)}\n"
            f"Cámara: {e(alert.camera)}\n"
            f"Regla: {e(alert.rule_triggered)}\n"
            f"Hora: {e(alert.timestamp.isoformat())}"
        )
        url = f"https://api.telegram.org/bot{self._token}/sendMessage"
        try:
            resp = httpx.post(
                url,
                json={"chat_id": self._chat_id, "text": text, "parse_mode": "HTML"},
                timeout=10,
            )
            resp.raise_for_status()
            return True, None
        except httpx.HTTPStatusError as exc:
            # str(exc) lleva la URL con el token: se devuelve solo el motivo.
            motivo = exc.response.text[:200]
            return False, f"Telegram respondió {exc.response.status_code}: {motivo}"
        except httpx.HTTPError as exc:
            return False, f"Error de red hacia Telegram ({type(exc).__name__})"
