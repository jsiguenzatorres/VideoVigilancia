"""Self-test del postprocesamiento del modo "yolox" de
services/weapon-detector/app/inference.py.

No requiere un modelo ONNX real: construye a mano un tensor de salida "crudo"
(sin decodificar) con una única detección conocida, codificada exactamente
como lo haría YOLOX (grilla + stride, ver `decode_yolox_grids`), y verifica
que `postprocess_yolox` la recupera con las coordenadas/score esperados.

Esto valida la lógica de decodificación (adaptada del demo oficial Apache-2.0
de YOLOX) sin depender de descargar un dataset ni entrenar nada — sirve para
confiar en el código de services/weapon-detector/app/inference.py antes de
conectarlo a un modelo real entrenado con scripts/weapon_model/train.sh.

Uso:
    python scripts/weapon_model/selftest_yolox_postprocess.py
"""

from __future__ import annotations

import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "services", "weapon-detector"))

from app.inference import DEFAULT_LABELS, _nms_and_pack, postprocess_yolox  # noqa: E402

INPUT_SIZE = 640
STRIDES = (8, 16, 32)


def _num_cells(input_size: int) -> int:
    return sum((input_size // s) ** 2 for s in STRIDES)


def build_synthetic_output(
    *,
    target_cx_px: float,
    target_cy_px: float,
    target_w_px: float,
    target_h_px: float,
    stride: int,
    class_id: int,
    obj_conf: float,
    class_confs: list[float],
) -> np.ndarray:
    """Construye un tensor (1, N, 5+num_clases) todo-ceros salvo una celda de
    grilla en la cabeza `stride`, codificada para que `decode_yolox_grids`
    recupere exactamente (target_cx_px, target_cy_px, target_w_px, target_h_px)."""
    num_classes = len(class_confs)
    n_cells = _num_cells(INPUT_SIZE)
    output = np.zeros((1, n_cells, 5 + num_classes), dtype=np.float32)

    # offset del primer índice de la cabeza `stride` dentro del tensor concatenado
    # (el orden de concatenación en decode_yolox_grids es (8, 16, 32))
    offset = 0
    for s in STRIDES:
        wsize = INPUT_SIZE // s
        hsize = INPUT_SIZE // s
        if s == stride:
            break
        offset += wsize * hsize

    wsize = INPUT_SIZE // stride
    gx = int(target_cx_px / stride)
    gy = int(target_cy_px / stride)
    idx = offset + gy * wsize + gx

    # Invertir la codificación de decode_yolox_grids:
    #   cx_px = (raw_cx + gx) * stride  =>  raw_cx = cx_px/stride - gx
    #   w_px  = exp(raw_w) * stride     =>  raw_w  = ln(w_px/stride)
    output[0, idx, 0] = target_cx_px / stride - gx
    output[0, idx, 1] = target_cy_px / stride - gy
    output[0, idx, 2] = math.log(target_w_px / stride)
    output[0, idx, 3] = math.log(target_h_px / stride)
    output[0, idx, 4] = obj_conf
    output[0, idx, 5:] = class_confs

    return output


def main() -> None:
    labels = DEFAULT_LABELS  # ["knife", "pistol", "rifle"]
    ratio = 0.5  # simula un frame original 2x más grande que el input 640x640

    raw = build_synthetic_output(
        target_cx_px=100,
        target_cy_px=80,
        target_w_px=40,
        target_h_px=30,
        stride=8,
        class_id=1,
        obj_conf=0.95,
        class_confs=[0.05, 0.9, 0.05],
    )

    detections = postprocess_yolox(
        raw,
        ratio=ratio,
        input_size=INPUT_SIZE,
        labels=labels,
        confidence_threshold=0.55,
        iou_threshold=0.45,
    )

    assert len(detections) == 1, f"esperaba 1 detección, salieron {len(detections)}: {detections}"
    det = detections[0]

    assert det.label == "pistol", f"label incorrecto: {det.label}"

    expected_conf = 0.95 * 0.9
    assert abs(det.confidence - expected_conf) < 1e-4, f"confidence incorrecta: {det.confidence}"

    # Caja en espacio 640: (80, 65, 120, 95) -> dividida por ratio=0.5 -> (160, 130, 240, 190)
    expected_bbox = (160, 130, 240, 190)
    for got, exp in zip(det.bbox, expected_bbox):
        assert abs(got - exp) <= 1, f"bbox incorrecto: {det.bbox}, esperaba ~{expected_bbox}"

    print("OK: decode_yolox_grids + postprocess_yolox recuperan correctamente una detección sintética.")
    print(f"  -> {det}")


def test_nms_keeps_distinct_nearby_objects() -> None:
    """Regresión: NMSBoxes espera (x, y, ancho, alto); con esquinas (x1, y1, x2, y2)
    fusionaba dos objetos separados que estaban cerca."""
    labels = ["knife", "pistol", "rifle"]
    apart = np.array([[100, 100, 140, 140], [150, 100, 190, 140]], dtype=float)  # no se tocan
    kept = _nms_and_pack(apart, np.array([1, 1]), np.array([0.9, 0.8]), labels, 0.1, 0.3)
    assert len(kept) == 2, f"dos objetos separados deben conservarse, salieron {len(kept)}"

    twins = np.array([[100, 100, 140, 140], [102, 101, 142, 141]], dtype=float)  # el mismo objeto dos veces
    merged = _nms_and_pack(twins, np.array([1, 1]), np.array([0.9, 0.8]), labels, 0.1, 0.3)
    assert len(merged) == 1 and abs(merged[0].confidence - 0.9) < 1e-6, merged
    print("OK: NMS conserva objetos distintos cercanos y sigue fusionando duplicados.")


if __name__ == "__main__":
    main()
    test_nms_keeps_distinct_nearby_objects()
