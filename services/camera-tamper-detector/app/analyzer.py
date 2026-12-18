"""Detección de sabotaje de cámara con visión clásica (OpenCV), sin modelos de IA.

Por cada muestra (~1/s, en gris y reducida a `width` px) se miden tres cosas:
  - nitidez: varianza del Laplaciano (cae si el lente se tapa o desenfoca),
  - contraste: desviación estándar de la imagen (cae a ~0 si algo la tapa),
  - retención de bordes: qué parte de los bordes de una imagen de REFERENCIA sigue
    presente (cae si la cámara se movió o la redirigieron). Se normaliza contra el
    azar (la densidad de bordes de la imagen actual): una escena cargada de bordes
    "retiene" algo aunque sea otra escena.

Todo se compara contra una línea base que se aprende sola (media móvil) y que solo se
actualiza mientras la cámara se ve normal, así que un cambio lento (anochecer) se
absorbe y uno brusco y sostenido (tapar el lente) no. Una condición debe mantenerse
`*_seconds` antes de alertar, y se repite cada `repeat_seconds` mientras siga.

La función es pura: recibe (frame, now) y devuelve qué pasó, para poder probarla con
imágenes sintéticas y tiempo simulado (ver selftest_analyzer.py)."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

import cv2
import numpy as np

logger = logging.getLogger("camera-tamper-detector")

COVERED = "covered"
DEFOCUSED = "defocused"
MOVED = "moved"
NO_SIGNAL = "no_signal"


@dataclass(frozen=True)
class TamperConfig:
    width: int = 320
    covered_seconds: float = 20.0
    defocused_seconds: float = 30.0
    moved_seconds: float = 45.0
    no_signal_seconds: float = 60.0
    repeat_seconds: float = 600.0
    # Una cámara "movida" durante tanto tiempo se da por reubicada a propósito: la escena
    # nueva pasa a ser la referencia (0 = nunca). No aplica a tapada/desenfocada.
    moved_adopt_seconds: float = 1800.0
    reference_refresh_seconds: float = 600.0
    warmup_samples: int = 30
    baseline_alpha: float = 0.02
    # Escenas sin detalle de base (muy oscuras/planas) no se vigilan: no hay nada que perder.
    min_baseline_sharpness: float = 15.0
    covered_max_std: float = 12.0
    covered_ratio: float = 0.2
    blur_ratio: float = 0.25
    moved_max_retention: float = 0.3
    moved_min_edge_ratio: float = 0.5
    dilate_px: int = 2
    # Un fotograma solo sirve de referencia/línea base si tiene bordes suficientes (misma cota que
    # `_retention`), contraste (std >= covered_max_std) y nitidez (>= min_baseline_sharpness).
    min_reference_edge_density: float = 0.005

    def min_seconds(self, kind: str) -> float:
        return {
            COVERED: self.covered_seconds,
            DEFOCUSED: self.defocused_seconds,
            MOVED: self.moved_seconds,
            NO_SIGNAL: self.no_signal_seconds,
        }[kind]


@dataclass(frozen=True)
class _Measure:
    std: float
    sharpness: float
    edge_density: float
    edges: np.ndarray = field(repr=False, compare=False)


@dataclass(frozen=True)
class TamperAlert:
    kind: str
    duration_seconds: float
    metrics: dict[str, float]


@dataclass
class StepResult:
    alert: TamperAlert | None = None
    recovered: str | None = None  # tipo que estaba alertado y ya se normalizó
    adopted: bool = False  # la escena "movida" se adoptó como nueva referencia


class TamperAnalyzer:
    def __init__(self, config: TamperConfig | None = None, label: str = ""):
        self._label = label
        self._waiting_logged = False
        self._cfg = config or TamperConfig()
        self._kernel = np.ones((2 * self._cfg.dilate_px + 1,) * 2, np.uint8)
        self._samples = 0
        self._base_sharp = 0.0
        self._base_edges = 0.0
        self._base_ready = False
        self._ref_edges: np.ndarray | None = None
        self._ref_at = 0.0
        self._kind: str | None = None
        self._since = 0.0
        self._alerted_at: float | None = None
        self.last_metrics: dict[str, float] = {}

    def analyze(self, frame: np.ndarray, now: float) -> StepResult:
        """Procesa un fotograma (BGR o gris). `now` en segundos monotónicos."""
        if frame is None or frame.size == 0:
            return StepResult()
        measure = self._measure(self._prepare(frame))
        valid = self._is_valid(measure)
        if self._ref_edges is None:
            # Arranque: no se acepta como referencia un fotograma tapado, borroso o sin bordes
            # (si no, `moved` queda ciego hasta el refresco de la referencia). Se espera uno válido.
            if not valid:
                if not self._waiting_logged:
                    self._waiting_logged = True
                    logger.warning(
                        "Cámara %s: fotograma sin detalle (tapado, desenfocado o sin bordes; std=%.1f nitidez=%.1f bordes=%.4f); "
                        "espero uno válido para fijar la referencia", self._label or "?", measure.std, measure.sharpness, measure.edge_density)
                return StepResult()
            self._ref_edges, self._ref_at = measure.edges, now
            logger.info("Cámara %s: referencia fijada con un fotograma válido", self._label or "?")

        if self._samples < self._cfg.warmup_samples:
            if valid:
                self._update_baseline(measure)
                self._samples += 1
                return StepResult()
            # Fotograma malo durante el calentamiento: no ensucia la línea base, pero la cámara
            # sigue vigilada contra lo aprendido hasta ahora (tapada/desenfocada; `moved` no, la
            # línea base aún es provisional).
            retention = self._retention(measure.edges)
            kind = self._classify(measure, retention)
            self.last_metrics = self._metrics(measure, retention)
            return self._advance(kind if kind in (COVERED, DEFOCUSED) else None, now)

        retention = self._retention(measure.edges)
        kind = self._classify(measure, retention)
        self.last_metrics = self._metrics(measure, retention)
        if kind is None and valid:
            self._update_baseline(measure)
            if now - self._ref_at >= self._cfg.reference_refresh_seconds:
                self._ref_edges, self._ref_at = measure.edges, now

        result = self._advance(kind, now)
        adopt = self._cfg.moved_adopt_seconds
        if kind == MOVED and adopt > 0 and now - self._since >= adopt:
            self._ref_edges, self._ref_at = measure.edges, now
            self._kind, self._alerted_at = None, None
            result.adopted = True
        return result

    def step_no_signal(self, now: float, since: float | None = None) -> StepResult:
        """El lector no entrega fotogramas. `since` = instante del último fotograma bueno."""
        return self._advance(NO_SIGNAL, now, since=since)

    # ------------------------------------------------------------------ internals

    def _advance(self, kind: str | None, now: float, since: float | None = None) -> StepResult:
        if kind is None:
            recovered = self._kind if self._alerted_at is not None else None
            self._kind, self._alerted_at = None, None
            return StepResult(recovered=recovered)

        if kind != self._kind:
            self._kind, self._since, self._alerted_at = kind, since if since is not None else now, None
        duration = now - self._since

        result = StepResult()
        due = self._alerted_at is None or now - self._alerted_at >= self._cfg.repeat_seconds
        if duration >= self._cfg.min_seconds(kind) and due:
            self._alerted_at = now
            result.alert = TamperAlert(kind, duration, dict(self.last_metrics) if kind != NO_SIGNAL else {})
        return result

    def _classify(self, m: _Measure, retention: float | None) -> str | None:
        cfg = self._cfg
        if self._base_sharp < cfg.min_baseline_sharpness:
            return None
        if m.std < cfg.covered_max_std and m.sharpness < cfg.covered_ratio * self._base_sharp:
            return COVERED
        if m.sharpness < cfg.blur_ratio * self._base_sharp:
            return DEFOCUSED
        if (
            retention is not None
            and retention < cfg.moved_max_retention
            and m.edge_density >= cfg.moved_min_edge_ratio * self._base_edges
        ):
            return MOVED
        return None

    def _is_valid(self, m: _Measure) -> bool:
        cfg = self._cfg
        return (
            m.std >= cfg.covered_max_std
            and m.sharpness >= cfg.min_baseline_sharpness
            and m.edge_density >= cfg.min_reference_edge_density
        )

    def _prepare(self, frame: np.ndarray) -> np.ndarray:
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY) if frame.ndim == 3 else frame
        h, w = gray.shape[:2]
        if w != self._cfg.width:
            gray = cv2.resize(gray, (self._cfg.width, max(1, round(h * self._cfg.width / w))), interpolation=cv2.INTER_AREA)
        return gray

    @staticmethod
    def _measure(gray: np.ndarray) -> _Measure:
        blurred = cv2.GaussianBlur(gray, (3, 3), 0)  # el ruido del sensor no debe contar como "nitidez"
        edges = cv2.Canny(blurred, 50, 150)
        return _Measure(
            std=float(gray.std()),
            sharpness=float(cv2.Laplacian(blurred, cv2.CV_64F).var()),
            edge_density=float(np.count_nonzero(edges)) / edges.size,
            edges=edges,
        )

    def _retention(self, edges: np.ndarray) -> float | None:
        ref = self._ref_edges
        ref_count = int(np.count_nonzero(ref))
        if ref_count < 0.005 * ref.size:  # referencia sin bordes: nada con qué comparar
            return None
        current = cv2.dilate(edges, self._kernel)
        kept = np.count_nonzero(cv2.bitwise_and(ref, current)) / ref_count
        chance = np.count_nonzero(current) / current.size
        return float(np.clip((kept - chance) / max(1.0 - chance, 1e-6), -1.0, 1.0))

    def _update_baseline(self, m: _Measure) -> None:
        if not self._base_ready:
            self._base_sharp, self._base_edges, self._base_ready = m.sharpness, m.edge_density, True
            return
        # Durante el arranque la tasa 1/(n+1) equivale a un promedio simple.
        warming = self._samples < self._cfg.warmup_samples
        alpha = 1.0 / (self._samples + 1) if warming else self._cfg.baseline_alpha
        self._base_sharp += alpha * (m.sharpness - self._base_sharp)
        self._base_edges += alpha * (m.edge_density - self._base_edges)

    def _metrics(self, m: _Measure, retention: float | None) -> dict[str, float]:
        metrics = {
            "std": m.std,
            "sharpness": m.sharpness,
            "baseline_sharpness": self._base_sharp,
            "edge_density": m.edge_density,
            "baseline_edge_density": self._base_edges,
        }
        if retention is not None:
            metrics["edge_retention"] = retention
        return {k: round(v, 4) for k, v in metrics.items()}
