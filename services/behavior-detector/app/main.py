from __future__ import annotations

import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import cv2
from vigilancia_common import BehaviorDetection, Topics
from vigilancia_common.logging_setup import setup_logging

from .analysis import FIGHT, BehaviorAnalyzer, BehaviorEvent
from .config import Settings
from .gate import PresenceGate
from .inference import PersonDetector
from .mqtt_client import build_mqtt_client
from .stream_reader import StreamReader

logger = setup_logging("behavior-detector")

SNAPSHOT_CLEANUP_INTERVAL_SECONDS = 3600
LABELS = {"fight": "posible pelea", "person_down": "persona en el suelo", "close_pair": "dos personas juntas"}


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


def _save_snapshot(directory: Path, camera: str, event: BehaviorEvent, frame, people) -> str | None:
    try:
        annotated = frame.copy()
        for box in people:
            cv2.rectangle(annotated, box[:2], box[2:], (200, 200, 200), 1)
        x1, y1, x2, y2 = event.bbox
        color = (0, 0, 255) if event.kind == FIGHT else (0, 165, 255)
        cv2.rectangle(annotated, (x1, y1), (x2, y2), color, 3)
        cv2.putText(annotated, LABELS.get(event.kind, event.kind), (x1, max(20, y1 - 8)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.8, color, 2)
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"{camera}_{event.kind}_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}.jpg"
        cv2.imwrite(str(path), annotated)
        return str(path)
    except OSError:
        logger.exception("No se pudo guardar el snapshot de '%s' (la alerta se publica sin él)", camera)
        return None


def publish(camera: str, event: BehaviorEvent, frame, people, settings: Settings, mqtt_client) -> None:
    if settings.behavior_dry_run:
        logger.warning("[PRUEBA EN SECO] '%s' alertaría: %s (%d personas, métricas %s)",
                       camera, event.kind, event.people, event.metrics)
        return
    payload = BehaviorDetection(
        camera=camera,
        kind=event.kind,
        people=event.people,
        duration_seconds=round(event.duration_seconds, 1),
        bbox=tuple(int(v) for v in event.bbox),
        frame_ts=datetime.now(timezone.utc),
        metrics=event.metrics,
        snapshot_path=_save_snapshot(Path(settings.behavior_snapshot_dir), camera, event, frame, people),
    )
    mqtt_client.publish(Topics.behavior_detection(camera), payload.model_dump_json(), qos=1)
    logger.warning("%s en '%s' (%d personas, %.0f s, métricas %s)",
                   LABELS.get(event.kind, event.kind), camera, event.people, event.duration_seconds, event.metrics)


def camera_loop(camera: str, settings: Settings, detector: PersonDetector, gate: PresenceGate | None, mqtt_client) -> None:
    url = f"{settings.frigate_go2rtc_base_url}/{camera}"
    reader = StreamReader(url, target_fps=settings.behavior_fps)
    features = settings.features(camera)
    analyzer = BehaviorAnalyzer(settings.analyzer_config(), **features)
    logger.info("Analizando comportamiento en '%s' (%s): %s%s", camera, url,
                ", ".join(k for k, v in features.items() if v), " [prueba en seco]" if settings.behavior_dry_run else "")

    next_log = time.monotonic() + settings.behavior_log_metrics_seconds
    for frame in reader.frames():
        now = time.monotonic()
        if gate is not None and not gate.is_open(now):
            continue
        try:
            people = detector.detect_people(frame)
            for event in analyzer.update(people, now):
                publish(camera, event, frame, people, settings, mqtt_client)
        except Exception:
            logger.exception("Fallo procesando la cámara '%s'", camera)
            continue
        if settings.behavior_log_metrics_seconds > 0 and now >= next_log and analyzer.last_pair_metrics:
            next_log = now + settings.behavior_log_metrics_seconds
            logger.info("Métricas del par más reciente en '%s': %s", camera, analyzer.last_pair_metrics)


def main() -> None:
    settings = Settings()
    if not settings.cameras:
        raise SystemExit(
            "BEHAVIOR_CAMERAS y BEHAVIOR_CLOSE_PAIR_CAMERAS están vacíos — configura al menos una cámara. "
            "Ver services/behavior-detector/README.md."
        )
    if settings.behavior_gate not in {"frigate", "off"}:
        raise SystemExit(f"BEHAVIOR_GATE={settings.behavior_gate!r}: usa 'frigate' u 'off'.")
    logger.info("Cámaras: %s", {c: settings.features(c) for c in settings.cameras})

    detector = PersonDetector(
        settings.behavior_model_path, settings.behavior_provider, settings.behavior_confidence,
        settings.behavior_iou_threshold,
    )
    started = time.monotonic()
    gates = {}
    if settings.behavior_gate == "frigate":
        # Pelea y "juntas" necesitan 2 personas; "en el suelo", 1.
        gates = {c: PresenceGate(c, 1 if settings.features(c)["person_down"] else 2, started) for c in settings.cameras}
    mqtt_client = build_mqtt_client(settings, gates, time.monotonic)

    snapshot_dir = Path(settings.behavior_snapshot_dir)
    snapshot_dir.mkdir(parents=True, exist_ok=True)
    threading.Thread(
        target=snapshot_cleanup_loop, args=(snapshot_dir, settings.behavior_snapshot_retention_days), daemon=True
    ).start()

    threads = [
        threading.Thread(target=camera_loop, args=(c, settings, detector, gates.get(c), mqtt_client), daemon=True)
        for c in settings.cameras
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()


if __name__ == "__main__":
    main()
