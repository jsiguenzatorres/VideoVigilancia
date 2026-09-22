"""Inferencia sobre modelos de detección de armas exportados a ONNX.

Soporta dos formatos de salida, seleccionables con `WEAPON_DETECTOR_MODEL_FORMAT`:

- "yolov8" (por defecto, retrocompatible con el scaffold original): salida
  `(1, 4+num_clases, N)` del exportador oficial de `ultralytics`
  (`yolo export format=onnx`).
  ADVERTENCIA DE LICENCIA: el paquete `ultralytics` (y por tanto cualquier
  modelo entrenado/exportado con `yolo train` / `yolo export`) está bajo
  AGPL-3.0. Ultralytics declara explícitamente que esto aplica incluso a uso
  puramente interno/privado (no solo si se distribuye o se vende el
  producto) — la alternativa sin abrir todo el código fuente del proyecto es
  pagar una licencia Enterprise. Ver docs/decisiones-tecnicas.md punto 3 y
  services/weapon-detector/README.md antes de reentrenar por este camino.
- "yolox" (recomendado, sin ataduras de licencia): salida cruda sin decodificar
  de YOLOX (Megvii-BaseDetection/YOLOX, Apache-2.0 — código y pesos
  pre-entrenados libres para uso comercial/privado sin licencia adicional).
  El pre/postprocesamiento de este modo está adaptado del demo oficial
  ONNXRuntime de YOLOX (`demo/ONNXRuntime/onnx_inference.py`,
  `yolox/utils/demo_utils.py`, `yolox/data/data_augment.py` — todos
  Apache-2.0, Copyright Megvii Inc.). Ver scripts/weapon_model/ para
  entrenar uno propio sin depender de Ultralytics.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort

logger = logging.getLogger(__name__)

# Ajusta este labelmap para que coincida EXACTAMENTE con el orden de clases
# con el que se entrenó tu modelo (ver labelmap del propio entrenamiento/dataset).
DEFAULT_LABELS = ["knife", "pistol", "rifle"]

MODEL_FORMATS = ("yolov8", "yolox")


@dataclass
class Detection:
    label: str
    confidence: float
    bbox: tuple[int, int, int, int]  # x1, y1, x2, y2 en coordenadas del frame original


# ---------------------------------------------------------------------------
# Preprocesamiento
# ---------------------------------------------------------------------------


def letterbox_centered(frame: np.ndarray, input_size: int) -> tuple[np.ndarray, float, tuple[int, int]]:
    """Letterbox centrado (formato yolov8/ultralytics): escala manteniendo
    proporción y centra el padding en los 4 lados."""
    h, w = frame.shape[:2]
    scale = input_size / max(h, w)
    nh, nw = int(round(h * scale)), int(round(w * scale))
    resized = cv2.resize(frame, (nw, nh))

    canvas = np.full((input_size, input_size, 3), 114, dtype=np.uint8)
    pad_x = (input_size - nw) // 2
    pad_y = (input_size - nh) // 2
    canvas[pad_y : pad_y + nh, pad_x : pad_x + nw] = resized
    return canvas, scale, (pad_x, pad_y)


def preprocess_yolov8(frame: np.ndarray, input_size: int) -> tuple[np.ndarray, float, tuple[int, int]]:
    canvas, scale, pad = letterbox_centered(frame, input_size)
    blob = canvas[:, :, ::-1].astype(np.float32) / 255.0  # BGR -> RGB, normalizado a [0,1]
    blob = blob.transpose(2, 0, 1)[None, ...]  # HWC -> NCHW
    return np.ascontiguousarray(blob), scale, pad


def preprocess_yolox(frame: np.ndarray, input_size: int) -> tuple[np.ndarray, float]:
    """Letterbox alineado arriba-izquierda, SIN convertir a RGB ni normalizar
    a [0,1] — así es como YOLOX espera su input (adaptado literalmente de
    `yolox.data.data_augment.preproc`, Apache-2.0). Usar el preprocesamiento
    de yolov8 aquí produciría detecciones silenciosamente incorrectas."""
    h, w = frame.shape[:2]
    padded = np.full((input_size, input_size, 3), 114, dtype=np.uint8)
    ratio = min(input_size / h, input_size / w)
    nh, nw = int(h * ratio), int(w * ratio)
    resized = cv2.resize(frame, (nw, nh), interpolation=cv2.INTER_LINEAR)
    padded[:nh, :nw] = resized

    blob = padded.transpose(2, 0, 1).astype(np.float32)[None, ...]
    return np.ascontiguousarray(blob), ratio


# ---------------------------------------------------------------------------
# Postprocesamiento
# ---------------------------------------------------------------------------


def _nms_and_pack(
    boxes_xyxy: np.ndarray,
    class_ids: np.ndarray,
    confidences: np.ndarray,
    labels: list[str],
    confidence_threshold: float,
    iou_threshold: float,
) -> list[Detection]:
    if len(boxes_xyxy) == 0:
        return []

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
        x1, y1, x2, y2 = boxes_xyxy[i]
        class_id = int(class_ids[i])
        label = labels[class_id] if class_id < len(labels) else f"clase_{class_id}"
        detections.append(
            Detection(label=label, confidence=float(confidences[i]), bbox=(int(x1), int(y1), int(x2), int(y2)))
        )
    return detections


def postprocess_yolov8(
    output: np.ndarray,
    scale: float,
    pad: tuple[int, int],
    labels: list[str],
    confidence_threshold: float,
    iou_threshold: float,
) -> list[Detection]:
    # output esperado: (1, 4 + num_clases, N) -> transponer a (N, 4 + num_clases)
    preds = output[0].T
    boxes_xywh = preds[:, :4]
    class_scores = preds[:, 4:]

    class_ids = np.argmax(class_scores, axis=1)
    confidences = class_scores[np.arange(len(class_scores)), class_ids]

    keep = confidences >= confidence_threshold
    boxes_xywh, class_ids, confidences = boxes_xywh[keep], class_ids[keep], confidences[keep]
    if len(boxes_xywh) == 0:
        return []

    # cx,cy,w,h -> x1,y1,x2,y2 (en espacio del input con letterbox)
    x1 = boxes_xywh[:, 0] - boxes_xywh[:, 2] / 2
    y1 = boxes_xywh[:, 1] - boxes_xywh[:, 3] / 2
    x2 = boxes_xywh[:, 0] + boxes_xywh[:, 2] / 2
    y2 = boxes_xywh[:, 1] + boxes_xywh[:, 3] / 2
    boxes_xyxy = np.stack([x1, y1, x2, y2], axis=1)

    # deshacer letterbox: quitar padding y reescalar al frame original. La
    # transformación es la misma para todas las cajas, así que hacerlo antes
    # o después del NMS no cambia qué sobrevive (el IoU es invariante a un
    # reescalado/traslación uniforme).
    pad_x, pad_y = pad
    boxes_xyxy[:, [0, 2]] = (boxes_xyxy[:, [0, 2]] - pad_x) / scale
    boxes_xyxy[:, [1, 3]] = (boxes_xyxy[:, [1, 3]] - pad_y) / scale

    return _nms_and_pack(boxes_xyxy, class_ids, confidences, labels, confidence_threshold, iou_threshold)


def decode_yolox_grids(outputs: np.ndarray, input_size: int) -> np.ndarray:
    """Adaptado literalmente de `yolox.utils.demo_utils.demo_postprocess`
    (Apache-2.0, Copyright Megvii Inc.): decodifica cx,cy,w,h a partir de las
    celdas de grilla + stride de cada una de las 3 cabezas (8/16/32).
    Asume exportación SIN `--decode_in_inference` (el default de
    `tools/export_onnx.py` de YOLOX), que es lo que produce
    scripts/weapon_model/export_onnx.sh."""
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
    labels: list[str],
    confidence_threshold: float,
    iou_threshold: float,
) -> list[Detection]:
    # output esperado: (1, N, 5 + num_clases) sin decodificar -> (N, 5 + num_clases)
    predictions = decode_yolox_grids(output.copy(), input_size)[0]
    boxes = predictions[:, :4]
    # obj_conf * cls_conf, igual que demo/ONNXRuntime/onnx_inference.py oficial
    # (el grafo ONNX ya incluye el sigmoid de obj/cls; no se vuelve a aplicar aquí)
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

    return _nms_and_pack(boxes_xyxy, class_ids, confidences, labels, confidence_threshold, iou_threshold)


class WeaponDetector:
    def __init__(
        self,
        model_path: str,
        provider: str = "CPUExecutionProvider",
        confidence_threshold: float = 0.55,
        iou_threshold: float = 0.45,
        input_size: int = 640,
        labels: list[str] | None = None,
        model_format: str = "yolov8",
    ):
        if not Path(model_path).is_file():
            raise FileNotFoundError(
                f"No se encontró el modelo en {model_path}. "
                "Coloca tu modelo ONNX ahí (ver services/weapon-detector/README.md)."
            )
        if model_format not in MODEL_FORMATS:
            raise ValueError(f"model_format desconocido: {model_format!r} (usa {MODEL_FORMATS!r})")

        self._session = ort.InferenceSession(model_path, providers=[provider])
        self._input_name = self._session.get_inputs()[0].name
        self._input_size = input_size
        self._confidence_threshold = confidence_threshold
        self._iou_threshold = iou_threshold
        self._labels = labels or DEFAULT_LABELS
        self._model_format = model_format

    def detect(self, frame: np.ndarray) -> list[Detection]:
        if self._model_format == "yolox":
            blob, ratio = preprocess_yolox(frame, self._input_size)
            outputs = self._session.run(None, {self._input_name: blob})
            return postprocess_yolox(
                outputs[0], ratio, self._input_size, self._labels, self._confidence_threshold, self._iou_threshold
            )

        blob, scale, pad = preprocess_yolov8(frame, self._input_size)
        outputs = self._session.run(None, {self._input_name: blob})
        return postprocess_yolov8(
            outputs[0], scale, pad, self._labels, self._confidence_threshold, self._iou_threshold
        )
