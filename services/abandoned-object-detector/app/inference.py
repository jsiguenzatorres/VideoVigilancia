"""Inferencia YOLOX-ONNX para detección de personas y bultos (backpack/
handbag/suitcase), sobre un modelo COCO estándar pre-entrenado — a
diferencia de weapon-detector, aquí NO hace falta entrenar nada propio: esas
3 clases ya existen en el dataset COCO con el que se entrena cualquier
YOLOX/YOLOv8 "de fábrica".

El pre/postprocesamiento es idéntico al modo "yolox" de
services/weapon-detector/app/inference.py (mismo origen: demo oficial
ONNXRuntime de YOLOX, Apache-2.0, Megvii-BaseDetection/YOLOX) — se duplica
aquí en vez de compartir código entre servicios porque cada microservicio de
este proyecto es autocontenido (build context propio en su Dockerfile). Si
corriges un bug en esta lógica, corrígelo también allá."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort

logger = logging.getLogger(__name__)

# Labelmap COCO-80 estándar, en el orden exacto de
# yolox.data.datasets.COCO_CLASSES (Apache-2.0) — es el orden con el que se
# entrena cualquier checkpoint COCO oficial de YOLOX. NO reordenar.
COCO_CLASSES = (
    "person", "bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck", "boat",
    "traffic light", "fire hydrant", "stop sign", "parking meter", "bench", "bird", "cat", "dog",
    "horse", "sheep", "cow", "elephant", "bear", "zebra", "giraffe", "backpack", "umbrella",
    "handbag", "tie", "suitcase", "frisbee", "skis", "snowboard", "sports ball", "kite",
    "baseball bat", "baseball glove", "skateboard", "surfboard", "tennis racket", "bottle",
    "wine glass", "cup", "fork", "knife", "spoon", "bowl", "banana", "apple", "sandwich",
    "orange", "broccoli", "carrot", "hot dog", "pizza", "donut", "cake", "chair", "couch",
    "potted plant", "bed", "dining table", "toilet", "tv", "laptop", "mouse", "remote",
    "keyboard", "cell phone", "microwave", "oven", "toaster", "sink", "refrigerator", "book",
    "clock", "vase", "scissors", "teddy bear", "hair drier", "toothbrush",
)


@dataclass
class Detection:
    label: str
    confidence: float
    bbox: tuple[int, int, int, int]  # x1, y1, x2, y2 en coordenadas del frame original


def preprocess_yolox(frame: np.ndarray, input_size: int) -> tuple[np.ndarray, float]:
    """Letterbox alineado arriba-izquierda, SIN convertir a RGB ni normalizar
    a [0,1] (adaptado de yolox.data.data_augment.preproc, Apache-2.0)."""
    h, w = frame.shape[:2]
    padded = np.full((input_size, input_size, 3), 114, dtype=np.uint8)
    ratio = min(input_size / h, input_size / w)
    nh, nw = int(h * ratio), int(w * ratio)
    resized = cv2.resize(frame, (nw, nh), interpolation=cv2.INTER_LINEAR)
    padded[:nh, :nw] = resized

    blob = padded.transpose(2, 0, 1).astype(np.float32)[None, ...]
    return np.ascontiguousarray(blob), ratio


def decode_yolox_grids(outputs: np.ndarray, input_size: int) -> np.ndarray:
    """Adaptado de yolox.utils.demo_utils.demo_postprocess (Apache-2.0)."""
    grids: list[np.ndarray] = []
    expanded_strides: list[np.ndarray] = []
    for stride in (8, 16, 32):
        hsize, wsize = input_size // stride, input_size // stride
        xv, yv = np.meshgrid(np.arange(wsize), np.arange(hsize))
        grid = np.stack((xv, yv), 2).reshape(1, -1, 2)
        grids.append(grid)
        expanded_strides.append(np.full((*grid.shape[:2], 1), stride))

    grids_arr = np.concatenate(grids, 1)
    strides_arr = np.concatenate(expanded_strides, 1)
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
    scores = predictions[:, 4:5] * predictions[:, 5:]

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
    boxes_xyxy = np.stack([x1, y1, x2, y2], axis=1)

    # cv2.dnn.NMSBoxes espera cajas (x, y, ancho, alto), no (x1, y1, x2, y2): con esquinas
    # fusionaba objetos distintos y cercanos (dos armas, dos maletas) en uno solo.
    boxes_xywh = np.stack(
        [boxes_xyxy[:, 0], boxes_xyxy[:, 1], boxes_xyxy[:, 2] - boxes_xyxy[:, 0], boxes_xyxy[:, 3] - boxes_xyxy[:, 1]], axis=1
    )
    indices = cv2.dnn.NMSBoxes(boxes_xywh.tolist(), confidences.tolist(), confidence_threshold, iou_threshold)
    if len(indices) == 0:
        return []
    indices = np.array(indices).flatten()

    detections = []
    for i in indices:
        x1_, y1_, x2_, y2_ = boxes_xyxy[i]
        class_id = int(class_ids[i])
        label = labels[class_id] if class_id < len(labels) else f"clase_{class_id}"
        detections.append(
            Detection(label=label, confidence=float(confidences[i]), bbox=(int(x1_), int(y1_), int(x2_), int(y2_)))
        )
    return detections


class ObjectDetector:
    def __init__(
        self,
        model_path: str,
        provider: str = "CPUExecutionProvider",
        confidence_threshold: float = 0.5,
        iou_threshold: float = 0.45,
        input_size: int = 640,
        labels: tuple[str, ...] = COCO_CLASSES,
    ):
        if not Path(model_path).is_file():
            raise FileNotFoundError(
                f"No se encontró el modelo en {model_path}. Coloca un checkpoint YOLOX-ONNX "
                "pre-entrenado en COCO ahí (ver services/abandoned-object-detector/README.md)."
            )
        self._session = ort.InferenceSession(model_path, providers=[provider])
        model_input = self._session.get_inputs()[0]
        self._input_name = model_input.name
        # scripts/export_stock_coco_model.py exporta nano/tiny a 416 px y s/m a 640: se respeta el del modelo.
        side = model_input.shape[-1]
        self._input_size = side if isinstance(side, int) else input_size
        self._confidence_threshold = confidence_threshold
        self._iou_threshold = iou_threshold
        self._labels = labels

    def detect(self, frame: np.ndarray) -> list[Detection]:
        blob, ratio = preprocess_yolox(frame, self._input_size)
        outputs = self._session.run(None, {self._input_name: blob})
        return postprocess_yolox(
            outputs[0], ratio, self._input_size, self._labels, self._confidence_threshold, self._iou_threshold
        )
