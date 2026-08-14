"""Inferencia con un modelo YOLOv8 exportado a ONNX (formato estándar de
`ultralytics export format=onnx`, salida (1, 4+num_clases, N)).

Si tu modelo de armas tiene otra arquitectura/formato de salida, ajusta
`_postprocess`. Ver services/weapon-detector/README.md para dónde conseguir
o entrenar un modelo (dataset Roboflow, proyectos de referencia investigados)."""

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


@dataclass
class Detection:
    label: str
    confidence: float
    bbox: tuple[int, int, int, int]  # x1, y1, x2, y2 en coordenadas del frame original


class WeaponDetector:
    def __init__(
        self,
        model_path: str,
        provider: str = "CPUExecutionProvider",
        confidence_threshold: float = 0.55,
        iou_threshold: float = 0.45,
        input_size: int = 640,
        labels: list[str] | None = None,
    ):
        if not Path(model_path).is_file():
            raise FileNotFoundError(
                f"No se encontró el modelo en {model_path}. "
                "Coloca tu modelo ONNX ahí (ver services/weapon-detector/README.md)."
            )

        self._session = ort.InferenceSession(model_path, providers=[provider])
        self._input_name = self._session.get_inputs()[0].name
        self._input_size = input_size
        self._confidence_threshold = confidence_threshold
        self._iou_threshold = iou_threshold
        self._labels = labels or DEFAULT_LABELS

    def _letterbox(self, frame: np.ndarray) -> tuple[np.ndarray, float, tuple[int, int]]:
        h, w = frame.shape[:2]
        scale = self._input_size / max(h, w)
        nh, nw = int(round(h * scale)), int(round(w * scale))
        resized = cv2.resize(frame, (nw, nh))

        canvas = np.full((self._input_size, self._input_size, 3), 114, dtype=np.uint8)
        pad_x = (self._input_size - nw) // 2
        pad_y = (self._input_size - nh) // 2
        canvas[pad_y : pad_y + nh, pad_x : pad_x + nw] = resized
        return canvas, scale, (pad_x, pad_y)

    def _preprocess(self, frame: np.ndarray) -> tuple[np.ndarray, float, tuple[int, int]]:
        canvas, scale, pad = self._letterbox(frame)
        blob = canvas[:, :, ::-1].astype(np.float32) / 255.0  # BGR -> RGB, normalizado
        blob = blob.transpose(2, 0, 1)[None, ...]  # HWC -> NCHW
        return np.ascontiguousarray(blob), scale, pad

    def _postprocess(
        self, output: np.ndarray, scale: float, pad: tuple[int, int]
    ) -> list[Detection]:
        # output esperado: (1, 4 + num_clases, N) -> transponer a (N, 4 + num_clases)
        preds = output[0].T
        boxes_xywh = preds[:, :4]
        class_scores = preds[:, 4:]

        class_ids = np.argmax(class_scores, axis=1)
        confidences = class_scores[np.arange(len(class_scores)), class_ids]

        keep = confidences >= self._confidence_threshold
        boxes_xywh, class_ids, confidences = boxes_xywh[keep], class_ids[keep], confidences[keep]
        if len(boxes_xywh) == 0:
            return []

        # cx,cy,w,h -> x1,y1,x2,y2 (en espacio del input 640x640 con letterbox)
        x1 = boxes_xywh[:, 0] - boxes_xywh[:, 2] / 2
        y1 = boxes_xywh[:, 1] - boxes_xywh[:, 3] / 2
        x2 = boxes_xywh[:, 0] + boxes_xywh[:, 2] / 2
        y2 = boxes_xywh[:, 1] + boxes_xywh[:, 3] / 2
        boxes_xyxy = np.stack([x1, y1, x2, y2], axis=1)

        indices = cv2.dnn.NMSBoxes(
            boxes_xyxy.tolist(), confidences.tolist(), self._confidence_threshold, self._iou_threshold
        )
        if len(indices) == 0:
            return []
        indices = np.array(indices).flatten()

        pad_x, pad_y = pad
        detections = []
        for i in indices:
            bx1, by1, bx2, by2 = boxes_xyxy[i]
            # deshacer letterbox: quitar padding y reescalar al frame original
            ox1 = int((bx1 - pad_x) / scale)
            oy1 = int((by1 - pad_y) / scale)
            ox2 = int((bx2 - pad_x) / scale)
            oy2 = int((by2 - pad_y) / scale)
            class_id = int(class_ids[i])
            label = self._labels[class_id] if class_id < len(self._labels) else f"clase_{class_id}"
            detections.append(Detection(label=label, confidence=float(confidences[i]), bbox=(ox1, oy1, ox2, oy2)))
        return detections

    def detect(self, frame: np.ndarray) -> list[Detection]:
        blob, scale, pad = self._preprocess(frame)
        outputs = self._session.run(None, {self._input_name: blob})
        return self._postprocess(outputs[0], scale, pad)
