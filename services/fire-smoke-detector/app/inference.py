"""Inferencia YOLOX-ONNX para fuego y humo.

El pre/postprocesamiento sale del demo oficial ONNXRuntime de YOLOX (Apache-2.0,
Megvii-BaseDetection/YOLOX), igual que el modo "yolox" de
services/weapon-detector/app/inference.py, con dos diferencias deliberadas:

  - SOLO YOLOX: no se trae la ruta yolov8 (Ultralytics, AGPL-3.0); ver
    docs/decisiones-tecnicas.md punto 7.
  - NMS POR CLASE: en un incendio real la caja de humo y la de fuego se solapan
    mucho, y una NMS entre clases descartaría la de menor confianza.

Se duplica en vez de compartirse porque cada microservicio es autocontenido. Si
corriges un bug en la decodificación, corrígelo también en weapon-detector y
abandoned-object-detector."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort

# Orden de clases de D-Fire (según la config de sus propios autores): 0 = smoke, 1 = fire.
# Debe coincidir EXACTAMENTE con el orden de entrenamiento (ver FIRE_SMOKE_LABELS).
DEFAULT_LABELS = ("smoke", "fire")


@dataclass
class Detection:
    label: str
    confidence: float
    bbox: tuple[int, int, int, int]  # x1, y1, x2, y2 en coordenadas del frame original


def preprocess_yolox(frame: np.ndarray, input_size: int) -> tuple[np.ndarray, float]:
    """Letterbox arriba-izquierda, SIN RGB ni normalización a [0,1] (como
    yolox.data.data_augment.preproc)."""
    h, w = frame.shape[:2]
    padded = np.full((input_size, input_size, 3), 114, dtype=np.uint8)
    ratio = min(input_size / h, input_size / w)
    nh, nw = int(h * ratio), int(w * ratio)
    padded[:nh, :nw] = cv2.resize(frame, (nw, nh), interpolation=cv2.INTER_LINEAR)
    blob = padded.transpose(2, 0, 1).astype(np.float32)[None, ...]
    return np.ascontiguousarray(blob), ratio


def decode_yolox_grids(outputs: np.ndarray, input_size: int) -> np.ndarray:
    """Adaptado de yolox.utils.demo_utils.demo_postprocess (Apache-2.0). Asume una
    exportación SIN --decode_in_inference (el default de tools/export_onnx.py)."""
    grids: list[np.ndarray] = []
    strides: list[np.ndarray] = []
    for stride in (8, 16, 32):
        hsize = wsize = input_size // stride
        xv, yv = np.meshgrid(np.arange(wsize), np.arange(hsize))
        grid = np.stack((xv, yv), 2).reshape(1, -1, 2)
        grids.append(grid)
        strides.append(np.full((*grid.shape[:2], 1), stride))
    grids_arr, strides_arr = np.concatenate(grids, 1), np.concatenate(strides, 1)
    outputs[..., :2] = (outputs[..., :2] + grids_arr) * strides_arr
    outputs[..., 2:4] = np.exp(outputs[..., 2:4]) * strides_arr
    return outputs


def postprocess_yolox(
    output: np.ndarray,
    ratio: float,
    input_size: int,
    labels: tuple[str, ...],
    confidence_threshold: float,
    iou_threshold: float,
) -> list[Detection]:
    predictions = decode_yolox_grids(output.copy(), input_size)[0]
    boxes = predictions[:, :4]
    scores = predictions[:, 4:5] * predictions[:, 5:]  # obj_conf * cls_conf

    class_ids = np.argmax(scores, axis=1)
    confidences = scores[np.arange(len(scores)), class_ids]
    keep = confidences >= confidence_threshold
    boxes, class_ids, confidences = boxes[keep], class_ids[keep], confidences[keep]
    if len(boxes) == 0:
        return []

    x1 = (boxes[:, 0] - boxes[:, 2] / 2) / ratio
    y1 = (boxes[:, 1] - boxes[:, 3] / 2) / ratio
    x2 = (boxes[:, 0] + boxes[:, 2] / 2) / ratio
    y2 = (boxes[:, 1] + boxes[:, 3] / 2) / ratio

    # NMSBoxesBatched espera (x, y, ancho, alto) — no esquinas — y aplica la NMS dentro de cada clase.
    xywh = np.stack([x1, y1, x2 - x1, y2 - y1], axis=1)
    indices = cv2.dnn.NMSBoxesBatched(
        xywh.tolist(), confidences.tolist(), class_ids.tolist(), confidence_threshold, iou_threshold
    )
    if len(indices) == 0:
        return []

    detections = []
    for i in np.array(indices).flatten():
        class_id = int(class_ids[i])
        label = labels[class_id] if class_id < len(labels) else f"clase_{class_id}"
        detections.append(
            Detection(label, float(confidences[i]), (int(x1[i]), int(y1[i]), int(x2[i]), int(y2[i])))
        )
    return detections


class FireSmokeDetector:
    def __init__(
        self,
        model_path: str,
        provider: str = "CPUExecutionProvider",
        confidence_threshold: float = 0.5,
        iou_threshold: float = 0.45,
        input_size: int = 640,
        labels: tuple[str, ...] = DEFAULT_LABELS,
    ):
        if not Path(model_path).is_file():
            raise FileNotFoundError(
                f"No se encontró el modelo en {model_path}. Entrena el tuyo con scripts/fire_model/ "
                "(ver services/fire-smoke-detector/README.md): sin modelo el servicio no arranca, a propósito."
            )
        self._session = ort.InferenceSession(model_path, providers=[provider])
        self._input_name = self._session.get_inputs()[0].name
        self._input_size = input_size
        self._confidence_threshold = confidence_threshold
        self._iou_threshold = iou_threshold
        self._labels = tuple(labels)

    def detect(self, frame: np.ndarray) -> list[Detection]:
        blob, ratio = preprocess_yolox(frame, self._input_size)
        outputs = self._session.run(None, {self._input_name: blob})
        return postprocess_yolox(
            outputs[0], ratio, self._input_size, self._labels, self._confidence_threshold, self._iou_threshold
        )
