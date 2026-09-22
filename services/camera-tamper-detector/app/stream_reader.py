"""Lector de stream RTSP (vía go2rtc de Frigate). Mismo StreamReader que
services/abandoned-object-detector/app/stream_reader.py (cada microservicio es
autocontenido), más LatestFrame: un hilo que conserva el último fotograma y cuándo
llegó, para poder detectar "sin señal" aunque cap.read() se quede bloqueado."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Iterator

import cv2
import numpy as np

logger = logging.getLogger(__name__)


class StreamReader:
    def __init__(self, rtsp_url: str, target_fps: int = 1):
        self._rtsp_url = rtsp_url
        self._min_interval = 1.0 / max(target_fps, 1)

    def frames(self) -> Iterator[np.ndarray]:
        backoff = 1.0
        while True:
            cap = cv2.VideoCapture(self._rtsp_url)
            if not cap.isOpened():
                logger.warning("No se pudo abrir el stream %s, reintentando en %.0fs", self._rtsp_url, backoff)
                time.sleep(backoff)
                backoff = min(backoff * 2, 30)
                continue

            backoff = 1.0
            last_read = 0.0
            try:
                while True:
                    ok, frame = cap.read()
                    if not ok:
                        logger.warning("Stream %s interrumpido, reconectando", self._rtsp_url)
                        break

                    now = time.monotonic()
                    if now - last_read < self._min_interval:
                        continue
                    last_read = now
                    yield frame
            finally:
                cap.release()


class LatestFrame:
    """Lee el stream en un hilo aparte. `latest()` -> (fotograma o None, secuencia,
    instante monotónico del último fotograma; antes del primero, el del arranque)."""

    def __init__(self, rtsp_url: str, target_fps: int = 1):
        self._reader = StreamReader(rtsp_url, target_fps)
        self._lock = threading.Lock()
        self._frame: np.ndarray | None = None
        self._seq = 0
        self._ts = time.monotonic()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def _run(self) -> None:
        for frame in self._reader.frames():
            with self._lock:
                self._frame, self._seq, self._ts = frame, self._seq + 1, time.monotonic()

    def latest(self) -> tuple[np.ndarray | None, int, float]:
        with self._lock:
            return self._frame, self._seq, self._ts
