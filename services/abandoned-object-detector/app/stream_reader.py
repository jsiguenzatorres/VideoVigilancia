"""Lector de stream RTSP (vía go2rtc de Frigate) a FPS reducido. Idéntico a
services/weapon-detector/app/stream_reader.py — ver ese archivo, se duplica
aquí porque cada microservicio de este proyecto es autocontenido."""

from __future__ import annotations

import logging
import time
from collections.abc import Iterator

import cv2
import numpy as np

logger = logging.getLogger(__name__)


class StreamReader:
    def __init__(self, rtsp_url: str, target_fps: int = 2):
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
