from __future__ import annotations

import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import cv2
from vigilancia_common import AbandonedObjectDetection, Topics
from vigilancia_common.logging_setup import setup_logging

from .config import Settings
from .inference import ObjectDetector
from .mqtt_publisher import build_mqtt_client
from .stream_reader import StreamReader
from .tracker import BagTracker, centroid, distance

logger = setup_logging("abandoned-object-detector")

BAG_LABELS = {"backpack", "handbag", "suitcase"}


def camera_loop(camera: str, settings: Settings, detector: ObjectDetector, mqtt_client) -> None:
    rtsp_url = f"{settings.frigate_go2rtc_base_url}/{camera}"
    reader = StreamReader(rtsp_url, target_fps=settings.abandoned_object_fps)
    tracker = BagTracker(track_timeout_seconds=max(settings.abandoned_object_stationary_seconds, 30.0))
    snapshot_dir = Path(settings.snapshot_dir)
    snapshot_dir.mkdir(parents=True, exist_ok=True)

    logger.info("Iniciando detección de objetos abandonados para cámara '%s' (%s)", camera, rtsp_url)

    for frame in reader.frames():
        now = time.monotonic()
        try:
            detections = detector.detect(frame)
        except Exception:
            logger.exception("Fallo de inferencia en cámara '%s'", camera)
            continue

        persons = [d for d in detections if d.label == "person"]
        bags = [(d.label, d.bbox) for d in detections if d.label in BAG_LABELS]

        tracks = tracker.update(bags, now)

        for track in tracks:
            if track.alerted:
                continue
            if not tracker.is_stationary(track, settings.abandoned_object_stationary_seconds):
                continue

            bag_centroid = centroid(track.bbox)
            accompanied = any(
                distance(bag_centroid, centroid(p.bbox)) <= settings.abandoned_object_person_distance_px
                for p in persons
            )
            if accompanied:
                continue

            ts = datetime.now(timezone.utc)
            snapshot_path = snapshot_dir / f"{camera}_{ts.strftime('%Y%m%d_%H%M%S')}.jpg"
            cv2.imwrite(str(snapshot_path), frame)

            stationary_seconds = track.last_seen - track.first_seen
            payload = AbandonedObjectDetection(
                camera=camera,
                label=track.label,
                confidence=1.0,  # confianza de detección puntual se descarta al promediar tracks; no crítico aquí
                bbox=track.bbox,
                stationary_seconds=stationary_seconds,
                frame_ts=ts,
                snapshot_path=str(snapshot_path),
            )
            mqtt_client.publish(Topics.abandoned_object_detection(camera), payload.model_dump_json(), qos=1)
            logger.warning(
                "Objeto abandonado en '%s': %s inmóvil %.0fs sin persona cerca",
                camera,
                track.label,
                stationary_seconds,
            )
            track.alerted = True


def main() -> None:
    settings = Settings()
    if not settings.cameras:
        raise SystemExit(
            "ABANDONED_OBJECT_CAMERAS está vacío — configura al menos una cámara antes de arrancar."
        )
    logger.info("Cámaras configuradas: %s", settings.cameras)

    detector = ObjectDetector(
        model_path=settings.abandoned_object_model_path,
        provider=settings.abandoned_object_provider,
        confidence_threshold=settings.abandoned_object_confidence_threshold,
        iou_threshold=settings.abandoned_object_iou_threshold,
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
