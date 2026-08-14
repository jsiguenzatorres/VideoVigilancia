from __future__ import annotations

from abc import ABC, abstractmethod

from vigilancia_common import UnifiedAlert


class Notifier(ABC):
    channel_name: str

    @abstractmethod
    def is_configured(self) -> bool:
        """True si hay credenciales suficientes para intentar el envío."""

    @abstractmethod
    def send(self, alert: UnifiedAlert) -> tuple[bool, str | None]:
        """Envía la alerta. Devuelve (ok, error_message)."""
