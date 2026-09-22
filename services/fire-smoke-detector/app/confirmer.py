"""Confirmación temporal de fuego/humo. Un solo fotograma con "fuego" no es un
incendio: reflejos, luces rojas, atardeceres, vapor y humo de cigarrillo dan falsos
positivos sueltos. Se alerta cuando una clase acumula `min_hits` fotogramas con
detección dentro de `window_seconds`. Lógica pura (recibe el tiempo), probable sin
cámara ni modelo — ver selftest_service.py."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

from .inference import Detection

FIRE = "fire"
SMOKE = "smoke"


@dataclass(frozen=True)
class ClassRule:
    min_hits: int
    window_seconds: float
    min_confidence: float


@dataclass(frozen=True)
class Confirmation:
    label: str
    hits: int
    window_seconds: float
    confidence: float  # la más alta de la ventana
    bbox: tuple[int, int, int, int]  # de esa misma detección


def qualifying(
    detections: list[Detection], rules: dict[str, ClassRule], frame_area: int, min_area_fraction: float
) -> list[Detection]:
    """Detecciones que cuentan: solo fuego/humo, sobre el umbral de SU clase y no diminutas
    (una caja de unos pocos píxeles suele ser una lucecita lejana)."""
    kept = []
    for d in detections:
        rule = rules.get(d.label)
        if rule is None or d.confidence < rule.min_confidence:
            continue
        x1, y1, x2, y2 = d.bbox
        if (max(0, x2 - x1) * max(0, y2 - y1)) < min_area_fraction * frame_area:
            continue
        kept.append(d)
    return kept


class HazardConfirmer:
    def __init__(self, rules: dict[str, ClassRule], cooldown_seconds: float):
        self._rules = rules
        self._cooldown = cooldown_seconds
        self._hits: dict[str, deque[tuple[float, float, tuple[int, int, int, int]]]] = {k: deque() for k in rules}
        self._last_alert: dict[str, float] = {}

    def update(self, detections: list[Detection], now: float) -> list[Confirmation]:
        """`detections` ya filtradas con qualifying(). Un fotograma cuenta una vez por clase."""
        best: dict[str, Detection] = {}
        for d in detections:
            if d.label in self._rules and (d.label not in best or d.confidence > best[d.label].confidence):
                best[d.label] = d

        confirmed = []
        for label, rule in self._rules.items():
            window = self._hits[label]
            if label in best:
                window.append((now, best[label].confidence, best[label].bbox))
            while window and now - window[0][0] > rule.window_seconds:
                window.popleft()

            in_cooldown = label in self._last_alert and now - self._last_alert[label] < self._cooldown
            if len(window) >= rule.min_hits and not in_cooldown:
                _, confidence, bbox = max(window, key=lambda h: h[1])
                confirmed.append(Confirmation(label, len(window), rule.window_seconds, confidence, bbox))
                self._last_alert[label] = now
                window.clear()  # tras el aviso se exigen detecciones nuevas
        return confirmed
