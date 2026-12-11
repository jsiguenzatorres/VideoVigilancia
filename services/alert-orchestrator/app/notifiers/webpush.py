from __future__ import annotations

import json
import logging

from pywebpush import WebPushException, webpush
from sqlalchemy import select
from vigilancia_common import UnifiedAlert

from ..config import Settings
from ..db import User, get_session
from .base import Notifier

logger = logging.getLogger(__name__)


class WebPushNotifier(Notifier):
    """Notificaciones push del navegador (Web Push, estándar W3C/RFC 8030) a
    cada usuario activo con una suscripción guardada. No depende de ningún
    servicio de terceros de pago (a diferencia de, por ejemplo, Firebase Cloud
    Messaging): usa las claves VAPID propias (scripts/generate_vapid_keys.py)
    y el protocolo Web Push nativo, entregado por el propio proveedor del
    navegador del usuario (Chrome/Firefox/Edge) sin intermediario nuestro.

    Las suscripciones se registran desde el frontend (frontend/src/push.js)
    vía POST /api/push/subscribe y se guardan en users.push_subscription."""

    channel_name = "webpush"

    def __init__(self, settings: Settings):
        self._settings = settings

    def is_configured(self) -> bool:
        s = self._settings
        return bool(s.vapid_private_key and s.vapid_public_key)

    def _active_subscriptions(self) -> list[dict]:
        session = get_session()
        try:
            stmt = select(User.push_subscription).where(
                User.is_active.is_(True), User.push_subscription.is_not(None)
            )
            return [row for row in session.scalars(stmt) if row]
        finally:
            session.close()

    def send(self, alert: UnifiedAlert) -> tuple[bool, str | None]:
        if not self.is_configured():
            return False, "VAPID_PRIVATE_KEY/VAPID_PUBLIC_KEY no configurados"

        subscriptions = self._active_subscriptions()
        if not subscriptions:
            return False, "Ningún usuario tiene una suscripción push activa"

        payload = json.dumps(
            {
                "title": f"[{alert.severity.value.upper()}] {alert.description}",
                "body": f"Cámara {alert.camera} — {alert.rule_triggered}",
                "url": alert.clip_url or alert.snapshot_url or "/",
            }
        )

        sent_ok = 0
        last_error: str | None = None
        for subscription in subscriptions:
            try:
                webpush(
                    subscription_info=subscription,
                    data=payload,
                    vapid_private_key=self._settings.vapid_private_key,
                    vapid_claims={"sub": self._settings.vapid_claim_email},
                )
                sent_ok += 1
            except WebPushException as exc:
                last_error = str(exc)
                logger.warning("Fallo enviando web push a una suscripción: %s", exc)

        if sent_ok == 0:
            return False, last_error or "No se pudo enviar a ninguna suscripción"
        return True, None
