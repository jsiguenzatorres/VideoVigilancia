from __future__ import annotations

import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import cv2
from vigilancia_common import Topics, WeaponDetection
from vigilancia_common.logging_setup import setup_logging

from .config import Settings
from .inference import WeaponDetector
from .mqtt_publisher import build_mqtt_client
from .stream_reader import StreamReader

logger = setup_logging("weapon-detector")

# Evita publicar una detección por frame si el arma sigue en cuadro; espera
# este tiempo antes de volver a alertar para la misma cámara.
PER_CAMERA_COOLDOWN_SECONDS = 15


def camera_loop(camera: str, settings: Settings, detector: WeaponDetector, mqtt_client) -> None:
    rtsp_url = f"{settings.frigate_go2rtc_base_url}/{camera}"
    reader = StreamReader(rtsp_url, target_fps=settings.weapon_detector_fps)
    snapshot_dir = Path(settings.snapshot_dir)
    snapshot_dir.mkdir(parents=True, exist_ok=True)

    last_alert = 0.0
    logger.info("Iniciando detección de armas para cámara '%s' (%s)", camera, rtsp_url)

    for frame in reader.frames():
        try:
            detections = detector.detect(frame)
        except Exception:
            logger.exception("Fallo de inferencia en cámara '%s'", camera)
            continue

        if not detections:
            continue

        now = time.monotonic()
        if now - last_alert < PER_CAMERA_COOLDOWN_SECONDS:
            continue

        best = max(detections, key=lambda d: d.confidence)
        ts = datetime.now(timezone.utc)
        snapshot_path = snapshot_dir / f"{camera}_{ts.strftime('%Y%m%d_%H%M%S')}.jpg"
        cv2.imwrite(str(snapshot_path), frame)

        payload = WeaponDetection(
            camera=camera,
            label=best.label,
            confidence=best.confidence,
            bbox=best.bbox,
            frame_ts=ts,
            snapshot_path=str(snapshot_path),
        )
        mqtt_client.publish(Topics.weapon_detection(camera), payload.model_dump_json(), qos=1)
        logger.warning(
            "Arma detectada en '%s': %s (confianza=%.2f)", camera, best.label, best.confidence
        )
        last_alert = now


def main() -> None:
    settings = Settings()
    logger.info("Cámaras configuradas: %s", settings.cameras)

    detector = WeaponDetector(
        model_path=settings.weapon_detector_model_path,
        provider=settings.weapon_detector_provider,
        confidence_threshold=settings.weapon_detector_confidence_threshold,
        iou_threshold=settings.weapon_detector_iou_threshold,
    )
    mqtt_client = build_mqtt_client(settings)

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
