"""Atiende el botón «Ver clip 5 s» de las alertas de Telegram.

No hay URL pública, así que se usa long polling de getUpdates (no webhook), en un hilo aparte. Solo atiende a chats
autorizados: es acceso a video de personas. El token va en la URL de Telegram: nunca se registra ni se devuelve
(los errores llevan solo el motivo)."""

from __future__ import annotations

import logging
import threading
import time
import uuid
from collections import deque

import httpx
from sqlalchemy import select

from .config import Settings
from .db import Alert, Camera, ClipRequest, Event, get_session
from .media import FrigateMedia
from .notifiers.telegram import CLIP_CALLBACK_PREFIX

logger = logging.getLogger(__name__)

MAX_CLIP_BYTES = 49 * 1024 * 1024  # sendVideo admite 50 MB


def parse_callback(data: str | None) -> uuid.UUID | None:
    """`clip:<alert_id>` -> UUID, o None si no es nuestro botón / está mal formado."""
    if not data or not data.startswith(CLIP_CALLBACK_PREFIX):
        return None
    try:
        return uuid.UUID(data[len(CLIP_CALLBACK_PREFIX):])
    except ValueError:
        return None


class RateLimiter:
    """Un mismo clip no se reenvía antes de `cooldown` s y hay un tope global por minuto."""

    def __init__(self, cooldown: float, per_minute: int, now=time.monotonic):
        self._cooldown, self._per_minute, self._now = cooldown, per_minute, now
        self._last: dict[str, float] = {}
        self._recent: deque[float] = deque()

    def allow(self, key: str) -> str | None:
        """None si se permite (y lo registra); si no, el motivo."""
        t = self._now()
        while self._recent and t - self._recent[0] > 60:
            self._recent.popleft()
        if key in self._last and t - self._last[key] < self._cooldown:
            return f"Ese clip se acaba de pedir; espera {int(self._cooldown - (t - self._last[key])) + 1} s."
        if len(self._recent) >= self._per_minute:
            return "Demasiados clips por minuto; intenta de nuevo en un momento."
        self._last[key] = t
        self._recent.append(t)
        return None


class ClipBot:
    def __init__(self, settings: Settings, media: FrigateMedia, api_base: str = "https://api.telegram.org"):
        self._token = settings.telegram_bot_token
        self._media = media
        self._before = settings.clip_seconds_before
        self._after = settings.clip_seconds_after
        self._api_base = api_base
        self._limiter = RateLimiter(settings.clip_cooldown_seconds, settings.clip_max_per_minute)
        self.allowed: set[str] = {c.strip() for c in settings.telegram_allowed_chat_ids.split(",") if c.strip()}
        if settings.telegram_default_chat_id:
            self.allowed.add(str(settings.telegram_default_chat_id).strip())
        self._stop = threading.Event()
        self._offset: int | None = None

    # --- Telegram -------------------------------------------------------------------------------------
    def _call(self, method: str, timeout: float, **kwargs) -> dict | None:
        try:
            resp = httpx.post(f"{self._api_base}/bot{self._token}/{method}", timeout=timeout, **kwargs)
            resp.raise_for_status()
            return resp.json()
        except httpx.HTTPStatusError as exc:
            logger.warning("Telegram %s respondió %s", method, exc.response.status_code)
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("Telegram %s falló (%s)", method, type(exc).__name__)
        return None

    def _answer(self, callback_id: str, text: str) -> None:
        self._call("answerCallbackQuery", 10, json={"callback_query_id": callback_id, "text": text[:190]})

    def _say(self, chat_id, text: str) -> None:
        self._call("sendMessage", 10, json={"chat_id": chat_id, "text": text})

    # --- lógica ---------------------------------------------------------------------------------------
    def authorized(self, chat_id) -> bool:
        return str(chat_id) in self.allowed

    def _lookup(self, alert_id: uuid.UUID) -> tuple[str, float] | None:
        session = get_session()
        try:
            row = session.execute(
                select(Event.started_at, Camera.frigate_name, Event.payload)
                .join(Alert, Alert.event_id == Event.id)
                .outerjoin(Camera, Camera.id == Event.camera_id)
                .where(Alert.id == alert_id)
            ).first()
        finally:
            session.close()
        if row is None or not row.frigate_name:
            return None
        return row.frigate_name, row.started_at.timestamp()

    def _audit(self, cb: dict, alert_id: uuid.UUID, camera: str | None, outcome: str, detail: str | None = None) -> None:
        """Deja constancia del pedido (quién, cuándo, qué alerta, qué resultado). Si no se puede escribir, se avisa
        con un error en el log pero no se corta la atención: el clip lo pidió un chat ya autorizado."""
        chat_id = (cb.get("message") or {}).get("chat", {}).get("id")
        sender = cb.get("from") or {}
        try:
            session = get_session()
            try:
                session.add(ClipRequest(
                    alert_id=alert_id, camera=camera, chat_id=str(chat_id),
                    telegram_user_id=str(sender["id"]) if sender.get("id") is not None else None,
                    telegram_username=(sender.get("username") or sender.get("first_name") or None),
                    outcome=outcome, detail=(detail or None),
                ))
                session.commit()
            finally:
                session.close()
        except Exception:  # noqa: BLE001
            logger.exception("No se pudo registrar el pedido de clip (¿aplicaste postgres/init/015_clip_requests.sql?)")

    def handle_callback(self, cb: dict) -> None:
        cb_id = cb.get("id", "")
        chat_id = (cb.get("message") or {}).get("chat", {}).get("id")
        alert_id = parse_callback(cb.get("data"))
        if alert_id is None:
            return
        if not self.authorized(chat_id):
            # Ni se responde con detalles: solo se registra quién intentó (id de chat y de usuario).
            logger.warning("Clip pedido desde un chat NO autorizado (chat=%s, usuario=%s); ignorado",
                           chat_id, (cb.get("from") or {}).get("id"))
            self._audit(cb, alert_id, None, "chat_no_autorizado")
            return
        motivo = self._limiter.allow(str(alert_id))
        if motivo:
            self._answer(cb_id, motivo)
            self._audit(cb, alert_id, None, "limitado", motivo)
            return
        found = self._lookup(alert_id)
        if found is None:
            self._answer(cb_id, "No encuentro esa alerta o no tiene cámara con grabación.")
            self._audit(cb, alert_id, None, "alerta_no_encontrada")
            return
        camera, event_ts = found
        self._answer(cb_id, "Preparando el clip…")
        logger.info("Clip pedido: alerta %s, cámara %s, %s s antes / %s s después", alert_id, camera, self._before, self._after)
        video, motivo = self._media.clip(camera, event_ts, self._before, self._after)
        if video is None:
            self._say(chat_id, f"No pude sacar el clip: {motivo}.")
            self._audit(cb, alert_id, camera, "sin_clip", motivo)
            return
        if len(video) > MAX_CLIP_BYTES:
            self._say(chat_id, "El clip pesa más de lo que admite Telegram (50 MB).")
            self._audit(cb, alert_id, camera, "demasiado_grande", f"{len(video)} bytes")
            return
        sent = self._call("sendVideo", 60, data={"chat_id": chat_id, "supports_streaming": "true",
                          "caption": f"🎬 {camera}: {self._before:g} s antes y {self._after:g} s después"},
                          files={"video": ("clip.mp4", video, "video/mp4")})
        if sent is None:
            self._say(chat_id, "No pude enviar el clip por Telegram.")
            self._audit(cb, alert_id, camera, "envio_fallido")
        else:
            self._audit(cb, alert_id, camera, "enviado", f"{len(video)} bytes")

    def process_updates(self, updates: list[dict]) -> None:
        for upd in updates:
            self._offset = max(self._offset or 0, upd.get("update_id", 0) + 1)
            cb = upd.get("callback_query")
            if cb:
                try:
                    self.handle_callback(cb)
                except Exception:  # noqa: BLE001
                    logger.exception("Falló la atención de un clip; se sigue")

    # --- hilo -----------------------------------------------------------------------------------------
    def run(self) -> None:
        logger.info("Atención de clips por Telegram activa (chats autorizados: %d)", len(self.allowed))
        backoff = 2.0
        while not self._stop.is_set():
            params = {"timeout": 25, "allowed_updates": ["callback_query"]}
            if self._offset is not None:
                params["offset"] = self._offset
            data = self._call("getUpdates", 40, json=params)
            if data is None or not data.get("ok"):
                # 409 = otro consumidor de getUpdates (p. ej. scripts/configurar_telegram.py): esperar y reintentar.
                self._stop.wait(backoff)
                backoff = min(backoff * 2, 60)
                continue
            backoff = 2.0
            self.process_updates(data.get("result") or [])

    def start(self) -> threading.Thread:
        thread = threading.Thread(target=self.run, name="telegram-clips", daemon=True)
        thread.start()
        return thread

    def stop(self) -> None:
        self._stop.set()
