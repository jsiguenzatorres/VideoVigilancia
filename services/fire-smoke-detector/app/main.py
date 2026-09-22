from __future__ import annotations

import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import cv2
from vigilancia_common import FireSmokeDetection, Topics
from vigilancia_common.logging_setup import setup_logging

from .confirmer import Confirmation, HazardConfirmer, qualifying
from .config import Settings
from .inference import FireSmokeDetector
from .mqtt_publisher import build_mqtt_client
from .stream_reader import StreamReader

logger = setup_logging("fire-smoke-detector")

SNAPSHOT_CLEANUP_INTERVAL_SECONDS = 3600
COLORS = {"fire": (0, 0, 255), "smoke": (160, 160, 160)}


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


def _save_snapshot(directory: Path, camera: str, confirmation: Confirmation, frame) -> str | None:
    try:
        annotated = frame.copy()
        x1, y1, x2, y2 = confirmation.bbox
        cv2.rectangle(annotated, (x1, y1), (x2, y2), COLORS.get(confirmation.label, (0, 255, 255)), 3)
        cv2.putText(annotated, f"{confirmation.label} {confirmation.confidence:.2f}", (x1, max(20, y1 - 8)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.8, COLORS.get(confirmation.label, (0, 255, 255)), 2)
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"{camera}_{confirmation.label}_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}.jpg"
        cv2.imwrite(str(path), annotated)
        return str(path)
    except OSError:
        logger.exception("No se pudo guardar el snapshot de '%s' (la alerta se publica sin él)", camera)
        return None


def _publish(camera: str, confirmation: Confirmation, frame, settings: Settings, mqtt_client) -> None:
    if settings.fire_smoke_dry_run:
        logger.warning(
            "[PRUEBA EN SECO] '%s' alertaría: %s (%d detecciones en %.0f s, confianza %.2f)",
            camera, confirmation.label, confirmation.hits, confirmation.window_seconds, confirmation.confidence,
        )
        return
    payload = FireSmokeDetection(
        camera=camera,
        label=confirmation.label,
        confidence=min(1.0, confirmation.confidence),
        bbox=confirmation.bbox,
        hits=confirmation.hits,
        window_seconds=confirmation.window_seconds,
        frame_ts=datetime.now(timezone.utc),
        snapshot_path=_save_snapshot(Path(settings.fire_smoke_snapshot_dir), camera, confirmation, frame),
    )
    mqtt_client.publish(Topics.fire_smoke_detection(camera), payload.model_dump_json(), qos=1)
    logger.warning("%s confirmado en '%s' (%d detecciones en %.0f s, confianza %.2f)",
                   confirmation.label, camera, confirmation.hits, confirmation.window_seconds, confirmation.confidence)


def camera_loop(camera: str, settings: Settings, detector: FireSmokeDetector, mqtt_client) -> None:
    rtsp_url = f"{settings.frigate_go2rtc_base_url}/{camera}"
    reader = StreamReader(rtsp_url, target_fps=settings.fire_smoke_fps)
    rules = settings.rules
    confirmer = HazardConfirmer(rules, settings.fire_smoke_cooldown_seconds)
    logger.info("Iniciando detección de fuego/humo para cámara '%s' (%s)%s", camera, rtsp_url,
                " [prueba en seco]" if settings.fire_smoke_dry_run else "")

    for frame in reader.frames():
        try:
            detections = detector.detect(frame)
            h, w = frame.shape[:2]
            hits = qualifying(detections, rules, h * w, settings.fire_smoke_min_area_fraction)
            for confirmation in confirmer.update(hits, time.monotonic()):
                _publish(camera, confirmation, frame, settings, mqtt_client)
        except Exception:
            logger.exception("Fallo procesando la cámara '%s'", camera)


def main() -> None:
    settings = Settings()
    if not settings.cameras:
        raise SystemExit("FIRE_SMOKE_CAMERAS está vacío — configura al menos una cámara antes de arrancar.")
    if not settings.rules:
        raise SystemExit(
            f"FIRE_SMOKE_LABELS={settings.labels} no contiene 'fire' ni 'smoke': debe ser el orden de "
            "clases del entrenamiento (D-Fire: smoke,fire)."
        )
    logger.info("Cámaras: %s | clases con regla de confirmación: %s", settings.cameras, sorted(settings.rules))

    detector = FireSmokeDetector(
        model_path=settings.fire_smoke_model_path,
        provider=settings.fire_smoke_provider,
        confidence_threshold=min(r.min_confidence for r in settings.rules.values()),
        iou_threshold=settings.fire_smoke_iou_threshold,
        labels=settings.labels,
    )
    mqtt_client = build_mqtt_client(settings)

    snapshot_dir = Path(settings.fire_smoke_snapshot_dir)
    snapshot_dir.mkdir(parents=True, exist_ok=True)
    threading.Thread(
        target=snapshot_cleanup_loop, args=(snapshot_dir, settings.fire_smoke_snapshot_retention_days), daemon=True
    ).start()

    threads = [
        threading.Thread(target=camera_loop, args=(camera, settings, detector, mqtt_client), daemon=True)
        for camera in settings.cameras
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()


if __name__ == "__main__":
    main()
