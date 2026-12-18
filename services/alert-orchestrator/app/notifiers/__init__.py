from __future__ import annotations

from ..config import Settings
from ..media import FrigateMedia
from .base import Notifier
from .email_smtp import EmailNotifier
from .home_assistant import HomeAssistantNotifier
from .telegram import TelegramNotifier
from .webhook import WebhookNotifier
from .webpush import WebPushNotifier


def build_notifiers(settings: Settings, media: FrigateMedia | None = None) -> dict[str, Notifier]:
    """Instancia todos los notificadores disponibles, indexados por nombre de canal
    (el usado en rules.yml / SEVERITY_*_CHANNELS). Un canal sin credenciales
    configuradas queda instanciado pero `send()` lo ignora con un warning."""
    return {
        "telegram": TelegramNotifier(settings, media),
        "email": EmailNotifier(settings),
        "webhook": WebhookNotifier(settings),
        "home_assistant": HomeAssistantNotifier(settings),
        "webpush": WebPushNotifier(settings),
    }
