"""Self-test de face-cover-detector sin modelo ni cámara: decodificación YOLOX sintética (con NMS por
clase), normalización de nombres de clase, filtros, confirmación temporal, validación de la
configuración y publicación. Los nombres de clase de abajo son EJEMPLOS: los reales salen de tu dataset.
Corre desde services/face-cover-detector con:
    PYTHONPATH=../common python -m app.selftest_service
"""

from __future__ import annotations

import json
import math
import tempfile
from pathlib import Path

import numpy as np

from .config import Settings
from .confirmer import Confirmation, Confirmer, norm_label, qualifying
from .inference import Detection, FaceCoverDetector, postprocess_yolox

LABELS = ("balaclava", "cap", "dim environment", "eyes", "face-mask", "full-face helmet")
INPUT = 640
CELLS = 80 * 80 + 40 * 40 + 20 * 20


def raw_output(items: list[tuple[float, float, float, float, int, float]]) -> np.ndarray:
    """Tensor (1, 8400, 5 + len(LABELS)) sin decodificar; items = (cx, cy, w, h, clase, confianza), stride 8."""
    out = np.zeros((1, CELLS, 5 + len(LABELS)), dtype=np.float32)
    for cx, cy, w, h, cls, conf in items:
        gx, gy = int(cx / 8), int(cy / 8)
        idx = gy * 80 + gx
        out[0, idx, 0], out[0, idx, 1] = cx / 8 - gx, cy / 8 - gy
        out[0, idx, 2], out[0, idx, 3] = math.log(w / 8), math.log(h / 8)
        out[0, idx, 4] = 1.0
        out[0, idx, 5 + cls] = conf
    return out


def decode(items) -> list[Detection]:
    return postprocess_yolox(raw_output(items), 1.0, INPUT, LABELS, 0.4, 0.45)


def test_decode_and_per_class_nms() -> None:
    dets = decode([(320, 240, 160, 180, 5, 0.9)])
    assert len(dets) == 1 and dets[0].label == "full-face helmet" and dets[0].bbox == (240, 150, 400, 330), dets
    assert decode([(320, 240, 160, 180, 0, 0.8)])[0].label == "balaclava"
    # Casco y gorra sobre la misma cabeza (clases distintas, cajas muy solapadas): se conservan las dos.
    both = decode([(320, 240, 160, 180, 5, 0.9), (320, 200, 140, 100, 1, 0.8)])
    assert sorted(d.label for d in both) == ["cap", "full-face helmet"], both
    assert len(decode([(320, 240, 160, 180, 0, 0.9), (324, 241, 160, 180, 0, 0.8)])) == 1, "duplicado misma clase"
    assert decode([(320, 240, 160, 180, 0, 0.2)]) == []
    print("OK: decodificación, etiquetas por índice y NMS por clase")


def test_label_normalization() -> None:
    assert norm_label("Full-Face_Helmet") == norm_label("full face helmet") == norm_label(" full-face-helmet ") == "full-face-helmet"
    assert norm_label("Balaclava") == "balaclava" and norm_label("face-mask") != norm_label("face")
    print("OK: 'Full-Face_Helmet', 'full face helmet' y 'full-face-helmet' son la misma clase")


def test_qualifying() -> None:
    alert = frozenset({"balaclava", "full-face-helmet"})
    area = 1280 * 720
    big, tiny = (100, 100, 400, 400), (100, 100, 110, 110)
    dets = [
        Detection("balaclava", 0.7, big),
        Detection("Full-Face Helmet", 0.55, big),  # otra forma de escribir la clase
        Detection("face-mask", 0.95, big),  # mascarilla: no es una clase que alerte
        Detection("cap", 0.95, big),
        Detection("balaclava", 0.3, big),  # bajo el umbral
        Detection("balaclava", 0.9, tiny),  # diminuta
    ]
    kept = qualifying(dets, alert, 0.5, area, 0.005)
    assert [(d.label, d.confidence) for d in kept] == [("balaclava", 0.7), ("Full-Face Helmet", 0.55)], kept
    print("OK: solo cuentan las clases que alertan, sobre el umbral y no diminutas")


def hit(label: str, conf: float, bbox=(0, 0, 100, 100)) -> Detection:
    return Detection(label, conf, bbox)


def test_confirmation() -> None:
    c = Confirmer(3, 5.0, 300.0)
    assert c.update([hit("balaclava", 0.7)], 0.0) is None
    assert c.update([hit("balaclava", 0.7)], 0.5) is None, "dos detecciones no bastan"
    got = c.update([hit("balaclava", 0.8)], 1.0)
    assert got is not None and got.hits == 3 and got.label == "balaclava" and got.confidence == 0.8
    assert all(c.update([hit("balaclava", 0.9)], t) is None for t in (2.0, 3.0, 4.0, 100.0)), "cooldown de 300 s"
    again = [c.update([hit("balaclava", 0.9)], t) for t in (301.5, 302.0, 302.5)]
    assert again[-1] is not None, "pasado el cooldown, con detecciones nuevas, vuelve a avisar"

    slow = Confirmer(3, 5.0, 300.0)  # una detección cada 3 s: nunca 3 dentro de 5 s
    assert all(slow.update([hit("balaclava", 0.9)], t) is None for t in (0, 3, 6, 9, 12))
    print("OK: confirma a la 3ª detección dentro de la ventana, respeta el cooldown y la ventana")


def test_classes_count_together_and_best_wins() -> None:
    c = Confirmer(3, 5.0, 300.0)
    c.update([hit("balaclava", 0.6, (1, 1, 50, 50))], 0.0)
    c.update([hit("full-face helmet", 0.9, (2, 2, 60, 60))], 1.0)  # el modelo alterna de clase entre fotogramas
    got = c.update([hit("balaclava", 0.7, (3, 3, 70, 70))], 2.0)
    assert got is not None and got.hits == 3, "las clases que alertan cuentan juntas"
    assert got.label == "full-face helmet" and got.bbox == (2, 2, 60, 60), "se reporta la mejor detección"

    two = Confirmer(3, 5.0, 300.0)
    boxes = [hit("balaclava", 0.6), hit("balaclava", 0.9, (5, 5, 90, 90))]
    assert two.update(boxes, 0.0) is None and two.update(boxes, 0.5) is None, "varias cajas en un fotograma = 1 detección"
    print("OK: balaclava y casco cuentan juntos y se reporta la mejor detección")


def test_settings_and_validation() -> None:
    from .main import validate

    s = Settings(face_cover_cameras=" cajero , mostrador,,", face_cover_labels=" balaclava, cap ,full-face helmet")
    assert s.cameras == ["cajero", "mostrador"] and s.labels == ("balaclava", "cap", "full-face helmet")
    assert s.alert_labels == frozenset({"balaclava", "full-face-helmet"}) and s.unknown_alert_labels() == []
    validate(s)

    def refuses(fragment: str, **kw) -> None:
        try:
            validate(Settings(**kw))
        except SystemExit as exc:
            assert fragment in str(exc), (fragment, str(exc))
            return
        raise AssertionError(f"debía negarse a arrancar: {fragment}")

    refuses("FACE_COVER_CAMERAS", face_cover_labels="a")
    refuses("FACE_COVER_LABELS es obligatorio", face_cover_cameras="c")
    refuses("FACE_COVER_ALERT_LABELS está vacío", face_cover_cameras="c", face_cover_labels="a", face_cover_alert_labels="")
    refuses("que no están en FACE_COVER_LABELS", face_cover_cameras="c", face_cover_labels="balaclava,cap")  # falta el casco
    print("OK: sin clases, sin cámaras o con una clase de alerta inexistente se niega a arrancar con instrucciones")


def test_detector_requires_a_model() -> None:
    try:
        FaceCoverDetector("/no/existe/modelo.onnx")
    except FileNotFoundError as exc:
        assert "scripts/face_cover_model" in str(exc)
        print("OK: sin modelo el detector se niega a arrancar con instrucciones")
        return
    raise AssertionError("debía fallar sin modelo")


def test_publish_contract_and_dry_run() -> None:
    from .main import _publish

    class FakeMqtt:
        def __init__(self):
            self.sent = []

        def publish(self, topic, payload, qos=0):
            self.sent.append((topic, payload, qos))

    frame = np.full((120, 160, 3), 60, np.uint8)
    confirmation = Confirmation("full-face helmet", 3, 5.0, 0.83, (20, 20, 80, 80))
    with tempfile.TemporaryDirectory() as tmp:
        mq = FakeMqtt()
        _publish("cajero", confirmation, frame, Settings(face_cover_snapshot_dir=str(Path(tmp) / "s")), mq)
        topic, payload, qos = mq.sent[0]
        data = json.loads(payload)
        assert topic == "vigilancia/face-cover-detector/cajero/detection" and qos == 1
        assert data["label"] == "full-face helmet" and data["hits"] == 3 and data["bbox"] == [20, 20, 80, 80]
        assert Path(data["snapshot_path"]).exists() and Path(data["snapshot_path"]).name.startswith("cajero_")

        dry = FakeMqtt()
        _publish("cajero", confirmation, frame, Settings(face_cover_dry_run=True), dry)
        assert dry.sent == []
    print("OK: publica en el tópico y con el contrato correctos (con snapshot anotado); el modo en seco no publica")


if __name__ == "__main__":
    test_decode_and_per_class_nms()
    test_label_normalization()
    test_qualifying()
    test_confirmation()
    test_classes_count_together_and_best_wins()
    test_settings_and_validation()
    test_detector_requires_a_model()
    test_publish_contract_and_dry_run()
    print("\nTodos los self-tests pasaron.")
