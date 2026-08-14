from __future__ import annotations

import smtplib
from email.message import EmailMessage

from vigilancia_common import UnifiedAlert

from ..config import Settings
from .base import Notifier


class EmailNotifier(Notifier):
    channel_name = "email"

    def __init__(self, settings: Settings):
        self._settings = settings

    def is_configured(self) -> bool:
        s = self._settings
        return bool(s.smtp_host and s.smtp_user and s.smtp_password and s.smtp_from)

    def send(self, alert: UnifiedAlert) -> tuple[bool, str | None]:
        if not self.is_configured():
            return False, "Configuración SMTP incompleta"

        s = self._settings
        msg = EmailMessage()
        msg["Subject"] = f"[{alert.severity.value.upper()}] {alert.description} ({alert.camera})"
        msg["From"] = s.smtp_from
        msg["To"] = s.smtp_from  # destinatario por defecto: se puede extender a lista de usuarios/rol
        msg.set_content(
            f"Alerta: {alert.description}\n"
            f"Cámara: {alert.camera}\n"
            f"Severidad: {alert.severity.value}\n"
            f"Regla: {alert.rule_triggered}\n"
            f"Hora: {alert.timestamp.isoformat()}\n"
            f"Clip: {alert.clip_url or 'N/D'}\n"
            f"Snapshot: {alert.snapshot_url or 'N/D'}\n"
        )
        try:
            with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=10) as smtp:
                smtp.starttls()
                smtp.login(s.smtp_user, s.smtp_password)
                smtp.send_message(msg)
            return True, None
        except (smtplib.SMTPException, OSError) as exc:
            return False, str(exc)
