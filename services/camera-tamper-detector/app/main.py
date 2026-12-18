from __future__ import annotations

import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import cv2
from vigilancia_common import CameraTamperDetection, Topics
from vigilancia_common.logging_setup import setup_logging

from .analyzer import StepResult, TamperAnalyzer
from .config import Settings
from .mqtt_publisher import build_mqtt_client
from .stream_reader import LatestFrame

logger = setup_logging("camera-tamper-detector")

# Sin fotogramas nuevos durante tanto tiempo el stream se considera caído (el lector va a ~1 fps).
STALE_SECONDS = 10.0
SNAPSHOT_CLEANUP_INTERVAL_SECONDS = 3600


def cleanup_old_snapshots(snapshot_dir: Path, retention_days: int) -> None:
    if retention_days <= 0:
        return
    cutoff = time.time() - retention_days * 86400
    removed = 0
    for path in snapshot_dir.glob("*.jpg"):
        try:
            if path.stat().st_mtime < cutoff:
                path.unlink()
                removed += 1
        except OSError:
            continue
    if removed:
        logger.info("Limpieza de snapshots: %d archivo(s) más viejos que %dd eliminados", removed, retention_days)


def snapshot_cleanup_loop(snapshot_dir: Path, retention_days: int) -> None:
    while True:
        try:
            cleanup_old_snapshots(snapshot_dir, retention_days)
        except Exception:
            logger.exception("Fallo en la limpieza periódica de snapshots")
        time.sleep(SNAPSHOT_CLEANUP_INTERVAL_SECONDS)


def _save_snapshot(directory: Path, camera: str, kind: str, frame) -> str | None:
    if frame is None:
        return None
    try:
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"{camera}_{kind}_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}.jpg"
        cv2.imwrite(str(path), frame)
        return str(path)
    except OSError:
        logger.exception("No se pudo guardar el snapshot de '%s' (la alerta se publica sin él)", camera)
        return None


def _handle(result: StepResult, camera: str, frame, settings: Settings, mqtt_client) -> None:
    if result.recovered:
        logger.info("Cámara '%s': %s normalizado", camera, result.recovered)
    if result.adopted:
        logger.warning(
            "Cámara '%s' lleva %.0f s con otra escena: se adopta como la nueva referencia (si no fue intencional, revísala)",
            camera, settings.tamper_moved_adopt_seconds,
        )
    alert = result.alert
    if alert is None:
        return

    if settings.tamper_dry_run:
        logger.warning("[PRUEBA EN SECO] '%s' alertaría: %s tras %.0f s (métricas %s)", camera, alert.kind, alert.duration_seconds, alert.metrics)
        return

    payload = CameraTamperDetection(
        camera=camera,
        tamper_type=alert.kind,
        duration_seconds=alert.duration_seconds,
        frame_ts=datetime.now(timezone.utc),
        metrics=alert.metrics,
        snapshot_path=_save_snapshot(Path(settings.tamper_snapshot_dir), camera, alert.kind, frame),
    )
    mqtt_client.publish(Topics.camera_tamper_detection(camera), payload.model_dump_json(), qos=1)
    logger.warning("Sabotaje en '%s': %s durante %.0f s", camera, alert.kind, alert.duration_seconds)


def camera_loop(camera: str, settings: Settings, mqtt_client) -> None:
    url = f"{settings.frigate_go2rtc_base_url}/{settings.tamper_stream_template.format(camera=camera)}"
    analyzer = TamperAnalyzer(settings.analyzer_config(), label=camera)
    reader = LatestFrame(url, target_fps=1)
    reader.start()
    logger.info("Vigilando sabotaje en cámara '%s' (%s)%s", camera, url, " [prueba en seco]" if settings.tamper_dry_run else "")

    last_seq, next_log = -1, time.monotonic() + settings.tamper_log_metrics_seconds
    while True:
        time.sleep(settings.tamper_sample_interval_seconds)
        now = time.monotonic()
        frame, seq, last_frame_at = reader.latest()

        try:
            if now - last_frame_at >= STALE_SECONDS:
                result = analyzer.step_no_signal(now, since=last_frame_at)
            elif frame is not None and seq != last_seq:
                last_seq = seq
                result = analyzer.analyze(frame, now)
            else:
                continue
            _handle(result, camera, frame, settings, mqtt_client)
        except Exception:
            logger.exception("Fallo analizando la cámara '%s'", camera)
            continue

        if settings.tamper_log_metrics_seconds > 0 and now >= next_log and analyzer.last_metrics:
            next_log = now + settings.tamper_log_metrics_seconds
            logger.info("Métricas '%s': %s", camera, analyzer.last_metrics)


def main() -> None:
    settings = Settings()
    if not settings.cameras:
        raise SystemExit("TAMPER_CAMERAS está vacío — configura al menos una cámara antes de arrancar.")
    logger.info("Cámaras configuradas: %s", settings.cameras)

    mqtt_client = build_mqtt_client(settings)

    snapshot_dir = Path(settings.tamper_snapshot_dir)
    snapshot_dir.mkdir(parents=True, exist_ok=True)
    threading.Thread(
        target=snapshot_cleanup_loop, args=(snapshot_dir, settings.tamper_snapshot_retention_days), daemon=True
    ).start()

    threads = [
        threading.Thread(target=camera_loop, args=(camera, settings, mqtt_client), daemon=True)
        for camera in settings.cameras
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()


if __name__ == "__main__":
    main()
