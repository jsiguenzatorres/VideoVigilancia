from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from vigilancia_common import UnifiedAlert
from vigilancia_common.logging_setup import setup_logging

from .config import Settings
from .db import BackupLog, Event, get_session, init_engine
from .frigate_client import FrigateClient
from .gdrive_client import GoogleDriveClient
from .mqtt_subscriber import build_mqtt_client

logger = setup_logging("gdrive-backup")

# Si el evento no tiene ended_at (aún abierto), se usa este margen tras el
# timestamp de la alerta para cerrar la ventana del clip a exportar.
FALLBACK_CLIP_PADDING_SECONDS = 15
CLIP_LEAD_SECONDS = 5  # margen antes del inicio del evento


def resolve_export_window(session, alert: UnifiedAlert) -> tuple[float, float]:
    if alert.event_id:
        event = session.get(Event, uuid.UUID(alert.event_id))
        if event:
            start = event.started_at - timedelta(seconds=CLIP_LEAD_SECONDS)
            end = event.ended_at or (event.started_at + timedelta(seconds=FALLBACK_CLIP_PADDING_SECONDS))
            return start.timestamp(), end.timestamp()

    # Fallback: no se pudo resolver el evento en BD, se usa el timestamp de la alerta.
    ts = alert.timestamp.timestamp()
    return ts - CLIP_LEAD_SECONDS, ts + FALLBACK_CLIP_PADDING_SECONDS


def handle_alert(
    alert: UnifiedAlert,
    settings: Settings,
    frigate_client: FrigateClient,
    gdrive_client: GoogleDriveClient,
) -> None:
    session = get_session()
    log = BackupLog(
        event_id=uuid.UUID(alert.event_id) if alert.event_id else None,
        status="queued",
        started_at=datetime.now(timezone.utc),
    )
    session.add(log)
    session.commit()

    attempt = 0
    while attempt < settings.max_upload_retries:
        attempt += 1
        try:
            start_ts, end_ts = resolve_export_window(session, alert)

            log.status = "exporting"
            session.commit()
            export_id = frigate_client.start_export(alert.camera, start_ts, end_ts)
            log.frigate_export_id = export_id
            session.commit()

            video_path = frigate_client.poll_export_ready(export_id)

            log.status = "uploading"
            session.commit()
            date_str = alert.timestamp.strftime("%Y-%m-%d")
            file_id, folder_path, size_bytes = gdrive_client.upload_clip(video_path, alert.camera, date_str)

            log.status = "completed"
            log.gdrive_file_id = file_id
            log.gdrive_folder_path = folder_path
            log.size_bytes = size_bytes
            log.completed_at = datetime.now(timezone.utc)
            session.commit()
            logger.info("Backup completado: alerta %s -> %s", alert.alert_id, folder_path)
            return

        except Exception as exc:  # noqa: BLE001 - se registra y se reintenta
            logger.warning("Intento %d/%d falló para alerta %s: %s", attempt, settings.max_upload_retries, alert.alert_id, exc)
            log.retries = attempt
            log.error = str(exc)
            session.commit()

    log.status = "failed"
    session.commit()
    session.close()
    logger.error("Backup fallido tras %d intentos: alerta %s", settings.max_upload_retries, alert.alert_id)


def main() -> None:
    settings = Settings()
    logger.info("Iniciando gdrive-backup (severidad mínima: %s)", settings.gdrive_backup_min_severity)

    init_engine(settings.database_url)
    frigate_client = FrigateClient(
        settings.frigate_api_url,
        poll_interval=settings.export_poll_interval_seconds,
        poll_timeout=settings.export_poll_timeout_seconds,
    )
    gdrive_client = GoogleDriveClient(settings.gdrive_service_account_file, settings.gdrive_root_folder_name)

    def on_alert(alert: UnifiedAlert) -> None:
        handle_alert(alert, settings, frigate_client, gdrive_client)

    client = build_mqtt_client(settings, on_alert)
    try:
        client.loop_forever()
    except KeyboardInterrupt:
        client.disconnect()


if __name__ == "__main__":
    main()
