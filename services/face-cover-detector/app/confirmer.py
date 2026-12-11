"""Confirmación temporal de rostro cubierto. Un solo fotograma con "casco" o "pasamontañas" no basta:
una mano en la cara, un gorro o un mal ángulo dan detecciones sueltas. Se alerta cuando se acumulan
`min_hits` fotogramas con detección dentro de `window_seconds`. Las clases que alertan cuentan JUNTAS
(para la política "rostro cubierto" da igual que el modelo alterne entre balaclava y casco entre un
fotograma y otro). Lógica pura (recibe el tiempo): ver selftest_service.py."""

from __future__ import annotations

import re
from collections import deque
from dataclasses import dataclass

from .inference import Detection


def norm_label(label: str) -> str:
    """'Full-Face_Helmet', 'full face helmet' y 'full-face-helmet' son la misma clase."""
    return re.sub(r"[\s_\-]+", "-", label.strip().lower())


@dataclass(frozen=True)
class Confirmation:
    label: str  # clase de la mejor detección de la ventana, tal como la entrenó el modelo
    hits: int
    window_seconds: float
    confidence: float
    bbox: tuple[int, int, int, int]


def qualifying(
    detections: list[Detection], alert_labels: frozenset[str], min_confidence: float, frame_area: int,
    min_area_fraction: float,
) -> list[Detection]:
    """Solo clases que alertan, sobre el umbral y no diminutas (ruido a lo lejos)."""
    kept = []
    for d in detections:
        if norm_label(d.label) not in alert_labels or d.confidence < min_confidence:
            continue
        x1, y1, x2, y2 = d.bbox
        if max(0, x2 - x1) * max(0, y2 - y1) < min_area_fraction * frame_area:
            continue
        kept.append(d)
    return kept


class Confirmer:
    def __init__(self, min_hits: int, window_seconds: float, cooldown_seconds: float):
        self._min_hits = min_hits
        self._window = window_seconds
        self._cooldown = cooldown_seconds
        self._hits: deque[tuple[float, Detection]] = deque()
        self._last_alert: float | None = None

    def update(self, detections: list[Detection], now: float) -> Confirmation | None:
        """`detections` ya filtradas con qualifying(). Un fotograma cuenta una vez."""
        if detections:
            self._hits.append((now, max(detections, key=lambda d: d.confidence)))
        while self._hits and now - self._hits[0][0] > self._window:
            self._hits.popleft()

        in_cooldown = self._last_alert is not None and now - self._last_alert < self._cooldown
        if len(self._hits) < self._min_hits or in_cooldown:
            return None
        best = max((d for _, d in self._hits), key=lambda d: d.confidence)
        confirmation = Confirmation(best.label, len(self._hits), self._window, best.confidence, best.bbox)
        self._last_alert = now
        self._hits.clear()  # tras el aviso se exigen detecciones nuevas
        return confirmation
