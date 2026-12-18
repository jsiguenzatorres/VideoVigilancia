from __future__ import annotations

import html
from datetime import timezone
from zoneinfo import ZoneInfo

import httpx

from vigilancia_common import UnifiedAlert

from ..config import Settings
from ..media import FrigateMedia
from .base import Notifier

CAPTION_MAX = 1024  # límite de Telegram para el pie de una foto
CLIP_CALLBACK_PREFIX = "clip:"


def format_local_time(alert: UnifiedAlert, tz: ZoneInfo | None) -> str:
    """Hora del EVENTO (no la del despacho) con segundos, en hora local del sitio; sin horario configurado, UTC."""
    moment = alert.event_time or alert.timestamp
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    if tz is not None:
        return moment.astimezone(tz).strftime("%d/%m/%Y %H:%M:%S") + f" ({tz.key})"
    return moment.astimezone(timezone.utc).strftime("%d/%m/%Y %H:%M:%S") + " UTC"


def format_text(alert: UnifiedAlert, tz: ZoneInfo | None = None) -> str:
    # HTML y no Markdown: nombres como "panic_button" o "camera_covered"
    # llevan guion bajo y Telegram rechaza el mensaje entero (400) al no
    # poder cerrar la entidad. Con html.escape cualquier texto es seguro.
    e = html.escape
    return (
        f"🚨 <b>{e(alert.severity.value.upper())}</b> — {e(alert.description)}\n"
        f"Cámara: {e(alert.camera_label or alert.camera)}\n"
        f"Regla: {e(alert.rule_triggered)}\n"
        f"Hora: {e(format_local_time(alert, tz))}"
    )


class TelegramNotifier(Notifier):
    channel_name = "telegram"

    def __init__(self, settings: Settings, media: FrigateMedia | None = None):
        self._token = settings.telegram_bot_token
        self._chat_id = settings.telegram_default_chat_id
        self._send_snapshot = settings.telegram_send_snapshot
        self._clip_button = settings.telegram_clip_button
        self._media = media or FrigateMedia(settings.frigate_url, settings.frigate_media_dir)
        self.site_tz: ZoneInfo | None = None  # lo fija el orquestador desde el horario de operación

    def is_configured(self) -> bool:
        return bool(self._token and self._chat_id)

    def _api(self, method: str) -> str:
        return f"https://api.telegram.org/bot{self._token}/{method}"

    @staticmethod
    def _error(exc: Exception) -> str:
        # str(exc) lleva la URL con el token: se devuelve solo el motivo.
        if isinstance(exc, httpx.HTTPStatusError):
            return f"Telegram respondió {exc.response.status_code}: {exc.response.text[:200]}"
        return f"Error de red hacia Telegram ({type(exc).__name__})"

    def _keyboard(self, alert: UnifiedAlert) -> dict | None:
        if not (self._clip_button and alert.clip_available):
            return None
        return {"inline_keyboard": [[{"text": "🎬 Ver clip 5 s", "callback_data": f"{CLIP_CALLBACK_PREFIX}{alert.alert_id}"}]]}

    def send(self, alert: UnifiedAlert) -> tuple[bool, str | None]:
        if not self.is_configured():
            return False, "TELEGRAM_BOT_TOKEN o TELEGRAM_DEFAULT_CHAT_ID no configurados"

        text = format_text(alert, self.site_tz)
        markup = self._keyboard(alert)

        # La foto nunca bloquea la alerta: si no hay imagen o falla su envío, sale el texto.
        if self._send_snapshot:
            photo = None
            try:
                ts = alert.event_time.timestamp() if alert.event_time else None
                photo, _origen = self._media.snapshot(alert.camera, ts, alert.frigate_event_id, alert.snapshot_path)
            except Exception:  # noqa: BLE001
                photo = None
            if photo:
                ok, _err = self._send_photo(photo, text, markup)
                if ok:
                    return True, None

        return self._send_text(text, markup)

    def _send_photo(self, photo: bytes, caption: str, markup: dict | None) -> tuple[bool, str | None]:
        import json

        data = {"chat_id": self._chat_id, "caption": caption[:CAPTION_MAX], "parse_mode": "HTML"}
        if markup:
            data["reply_markup"] = json.dumps(markup)
        try:
            resp = httpx.post(self._api("sendPhoto"), data=data, files={"photo": ("alerta.jpg", photo, "image/jpeg")},
                              timeout=20)
            resp.raise_for_status()
            return True, None
        except httpx.HTTPError as exc:
            return False, self._error(exc)

    def _send_text(self, text: str, markup: dict | None) -> tuple[bool, str | None]:
        body: dict = {"chat_id": self._chat_id, "text": text, "parse_mode": "HTML"}
        if markup:
            body["reply_markup"] = markup
        try:
            resp = httpx.post(self._api("sendMessage"), json=body, timeout=10)
            resp.raise_for_status()
            return True, None
        except httpx.HTTPError as exc:
            return False, self._error(exc)
