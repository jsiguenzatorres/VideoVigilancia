"""Self-test de la decodificación YOLOX de este servicio, con un tensor sintético (sin
modelo ONNX). Regresión: dos bultos separados y cercanos no deben fusionarse en uno.
    python services/abandoned-object-detector/app/selftest_inference.py
"""

from __future__ import annotations

import math

import numpy as np

from inference import COCO_CLASSES, postprocess_yolox

INPUT = 640
BACKPACK = COCO_CLASSES.index("backpack")


def raw_output(boxes: list[tuple[float, float, float, float]]) -> np.ndarray:
    """Tensor (1, 8400, 85) sin decodificar con una detección "backpack" por caja (cx, cy, w, h en px, stride 8)."""
    out = np.zeros((1, 80 * 80 + 40 * 40 + 20 * 20, 85), dtype=np.float32)
    for cx, cy, w, h in boxes:
        gx, gy = int(cx / 8), int(cy / 8)
        idx = gy * 80 + gx
        out[0, idx, 0], out[0, idx, 1] = cx / 8 - gx, cy / 8 - gy
        out[0, idx, 2], out[0, idx, 3] = math.log(w / 8), math.log(h / 8)
        out[0, idx, 4] = 0.9
        out[0, idx, 5 + BACKPACK] = 0.9
    return out


def test_two_nearby_bags_are_kept() -> None:
    # Dos mochilas de 40x40 px separadas 10 px (no se tocan): son dos objetos.
    dets = postprocess_yolox(raw_output([(120, 120, 40, 40), (170, 120, 40, 40)]), 1.0, INPUT, COCO_CLASSES, 0.5, 0.45)
    assert len(dets) == 2 and {d.label for d in dets} == {"backpack"}, dets
    print("OK: dos mochilas cercanas y separadas siguen siendo dos detecciones")


def test_duplicate_is_merged() -> None:
    dets = postprocess_yolox(raw_output([(120, 120, 40, 40), (124, 121, 40, 40)]), 1.0, INPUT, COCO_CLASSES, 0.5, 0.45)
    assert len(dets) == 1, dets
    print("OK: la misma mochila detectada dos veces se fusiona en una")


if __name__ == "__main__":
    test_two_nearby_bags_are_kept()
    test_duplicate_is_merged()
    print("\nTodos los self-tests pasaron.")
