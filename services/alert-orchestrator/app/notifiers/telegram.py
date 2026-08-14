from __future__ import annotations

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

        text = (
            f"🚨 *{alert.severity.value.upper()}* — {alert.description}\n"
            f"Cámara: {alert.camera}\n"
            f"Regla: {alert.rule_triggered}\n"
            f"Hora: {alert.timestamp.isoformat()}"
        )
        url = f"https://api.telegram.org/bot{self._token}/sendMessage"
        try:
            resp = httpx.post(
                url,
                json={"chat_id": self._chat_id, "text": text, "parse_mode": "Markdown"},
                timeout=10,
            )
            resp.raise_for_status()
            return True, None
        except httpx.HTTPError as exc:
            return False, str(exc)
