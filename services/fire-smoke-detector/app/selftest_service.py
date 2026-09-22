"""Self-test de fire-smoke-detector sin modelo ni cámara: decodificación YOLOX sintética
(con NMS por clase), filtros, confirmación temporal con tiempo simulado, configuración y
publicación. Corre desde services/fire-smoke-detector con:
    PYTHONPATH=../common python -m app.selftest_service
"""

from __future__ import annotations

import json
import math
import tempfile
from pathlib import Path

import numpy as np

from .config import Settings
from .confirmer import FIRE, SMOKE, ClassRule, HazardConfirmer, qualifying
from .inference import DEFAULT_LABELS, Detection, FireSmokeDetector, postprocess_yolox

INPUT = 640
CELLS = 80 * 80 + 40 * 40 + 20 * 20


def raw_output(items: list[tuple[float, float, float, float, int, float]]) -> np.ndarray:
    """Tensor (1, 8400, 7) sin decodificar para 2 clases; items = (cx, cy, w, h, clase, confianza), stride 8."""
    out = np.zeros((1, CELLS, 5 + 2), dtype=np.float32)
    for cx, cy, w, h, cls, conf in items:
        gx, gy = int(cx / 8), int(cy / 8)
        idx = gy * 80 + gx
        out[0, idx, 0], out[0, idx, 1] = cx / 8 - gx, cy / 8 - gy
        out[0, idx, 2], out[0, idx, 3] = math.log(w / 8), math.log(h / 8)
        out[0, idx, 4] = 1.0
        out[0, idx, 5 + cls] = conf
    return out


def decode(items) -> list[Detection]:
    return postprocess_yolox(raw_output(items), 1.0, INPUT, DEFAULT_LABELS, 0.4, 0.45)


def test_decode_labels_and_per_class_nms() -> None:
    dets = decode([(300, 300, 120, 120, 1, 0.9)])
    assert len(dets) == 1 and dets[0].label == "fire" and abs(dets[0].confidence - 0.9) < 1e-4, dets
    assert dets[0].bbox == (240, 240, 360, 360), dets[0].bbox
    assert decode([(300, 300, 120, 120, 0, 0.8)])[0].label == "smoke", "el índice 0 es humo (orden de D-Fire)"

    # En un incendio real el humo cubre al fuego: cajas de clases distintas muy solapadas (IoU ~0.6) se conservan.
    both = decode([(300, 300, 120, 120, 1, 0.9), (300, 280, 140, 140, 0, 0.8)])
    assert sorted(d.label for d in both) == ["fire", "smoke"], both

    # Misma clase: el duplicado se fusiona; dos focos separados se conservan.
    assert len(decode([(300, 300, 120, 120, 1, 0.9), (304, 301, 120, 120, 1, 0.8)])) == 1
    assert len(decode([(200, 300, 60, 60, 1, 0.9), (290, 300, 60, 60, 1, 0.8)])) == 2, "dos focos cercanos y distintos"
    assert decode([(300, 300, 120, 120, 1, 0.2)]) == [], "bajo el umbral no sale"
    print("OK: decodificación, orden de clases (0=smoke, 1=fire) y NMS por clase (fuego+humo solapados se conservan)")


def test_qualifying_filters() -> None:
    rules = {FIRE: ClassRule(3, 10, 0.6), SMOKE: ClassRule(5, 30, 0.4)}
    frame_area = 1280 * 720
    big = (100, 100, 300, 300)  # 40000 px = 4.3 %
    tiny = (100, 100, 110, 110)  # 100 px = 0.01 %
    dets = [
        Detection("fire", 0.65, big), Detection("fire", 0.55, big),  # 2ª bajo el umbral de fuego
        Detection("smoke", 0.45, big),  # sobre el de humo (más bajo)
        Detection("fire", 0.9, tiny),  # diminuta
        Detection("clase_7", 0.9, big),  # clase que no es fuego ni humo
    ]
    kept = qualifying(dets, rules, frame_area, 0.001)
    assert [(d.label, d.confidence) for d in kept] == [("fire", 0.65), ("smoke", 0.45)], kept
    print("OK: filtros por umbral de cada clase, tamaño mínimo y clases ajenas")


def confirm(confirmer: HazardConfirmer, label: str, times: list[float], conf: float = 0.7, bbox=(0, 0, 100, 100)):
    out = []
    for t in times:
        out += confirmer.update([Detection(label, conf, bbox)], t)
    return out


def rules() -> dict[str, ClassRule]:
    return {FIRE: ClassRule(3, 10, 0.5), SMOKE: ClassRule(5, 30, 0.5)}


def test_single_flash_does_not_alert() -> None:
    c = HazardConfirmer(rules(), 120)
    assert not confirm(c, FIRE, [0.0]), "un destello suelto no es un incendio"
    assert not confirm(c, FIRE, [0.5]), "dos tampoco (mínimo 3)"
    print("OK: 1-2 detecciones sueltas no alertan")


def test_fire_confirms_once_then_cooldown() -> None:
    c = HazardConfirmer(rules(), 120)
    got = confirm(c, FIRE, [0.0, 0.5, 1.0])
    assert len(got) == 1 and got[0].label == FIRE and got[0].hits == 3, got
    assert not confirm(c, FIRE, [i * 0.5 for i in range(3, 60)]), "durante el cooldown no repite"
    later = confirm(c, FIRE, [125.0, 125.5, 126.0])
    assert len(later) == 1, "pasado el cooldown, con detecciones nuevas, vuelve a avisar"
    print("OK: confirma a la 3ª detección, no repite en el cooldown y vuelve a avisar después")


def test_hits_must_fall_inside_the_window() -> None:
    c = HazardConfirmer(rules(), 120)
    assert not confirm(c, FIRE, [0.0, 6.0, 12.0, 18.0, 24.0]), "una detección cada 6 s nunca junta 3 en 10 s"
    smoke = HazardConfirmer(rules(), 120)
    assert not confirm(smoke, SMOKE, [0, 5, 10, 15]), "el humo pide 5 detecciones"
    assert len(confirm(smoke, SMOKE, [20])) == 1
    print("OK: las detecciones deben caer dentro de la ventana (fuego 3/10 s, humo 5/30 s)")


def test_fire_and_smoke_are_independent_and_best_bbox_wins() -> None:
    c = HazardConfirmer(rules(), 120)
    out = []
    for i, t in enumerate([0.0, 1.0, 2.0, 3.0, 4.0]):
        frame = [Detection("fire", 0.6 + 0.1 * (i == 1), (10 * i, 0, 10 * i + 50, 50)), Detection("smoke", 0.6, (0, 0, 200, 200))]
        out += c.update(frame, t)
    by = {x.label: x for x in out}
    assert set(by) == {FIRE, SMOKE}, "fuego (a la 3ª) y humo (a la 5ª) se confirman por separado"
    assert abs(by[FIRE].confidence - 0.7) < 1e-9 and by[FIRE].bbox == (10, 0, 60, 50), "reporta la mejor detección"
    assert by[FIRE].hits == 3 and by[SMOKE].hits == 5
    print("OK: fuego y humo se confirman por separado y se reporta la mejor detección de la ventana")


def test_one_count_per_frame() -> None:
    c = HazardConfirmer(rules(), 120)
    two_boxes = [Detection("fire", 0.8, (0, 0, 50, 50)), Detection("fire", 0.7, (100, 100, 150, 150))]
    assert not c.update(two_boxes, 0.0) and not c.update(two_boxes, 0.5), "dos cajas en un fotograma cuentan una vez"
    assert len(c.update(two_boxes, 1.0)) == 1
    print("OK: varias cajas en un mismo fotograma cuentan como una detección")


def test_settings() -> None:
    s = Settings(fire_smoke_cameras=" patio , bodega,, ")
    assert s.cameras == ["patio", "bodega"] and s.labels == ("smoke", "fire")
    assert set(s.rules) == {FIRE, SMOKE} and s.rules[FIRE].min_hits == 3 and s.rules[SMOKE].window_seconds == 30
    only_fire = Settings(fire_smoke_labels="flame,fire")
    assert set(only_fire.rules) == {FIRE}, "solo hay regla para las clases que existen en el modelo"
    assert Settings(fire_smoke_labels="knife,gun").rules == {}, "sin fire/smoke no hay reglas (main se niega a arrancar)"
    print("OK: configuración (cámaras, etiquetas y reglas por clase)")


def test_detector_requires_a_model() -> None:
    try:
        FireSmokeDetector("/no/existe/modelo.onnx")
    except FileNotFoundError as exc:
        assert "scripts/fire_model" in str(exc)
        print("OK: sin modelo el detector se niega a arrancar con instrucciones")
        return
    raise AssertionError("debía fallar sin modelo")


def test_publish_contract_and_dry_run() -> None:
    from .confirmer import Confirmation
    from .main import _publish

    class FakeMqtt:
        def __init__(self):
            self.sent = []

        def publish(self, topic, payload, qos=0):
            self.sent.append((topic, payload, qos))

    frame = np.full((120, 160, 3), 60, np.uint8)
    confirmation = Confirmation("fire", 3, 10.0, 0.83, (20, 20, 80, 80))
    with tempfile.TemporaryDirectory() as tmp:
        mq = FakeMqtt()
        _publish("bodega", confirmation, frame, Settings(fire_smoke_snapshot_dir=str(Path(tmp) / "s")), mq)
        topic, payload, qos = mq.sent[0]
        data = json.loads(payload)
        assert topic == "vigilancia/fire-smoke-detector/bodega/detection" and qos == 1
        assert data["label"] == "fire" and data["hits"] == 3 and data["bbox"] == [20, 20, 80, 80]
        assert Path(data["snapshot_path"]).exists() and Path(data["snapshot_path"]).name.startswith("bodega_fire_")

        dry = FakeMqtt()
        _publish("bodega", confirmation, frame, Settings(fire_smoke_dry_run=True), dry)
        assert dry.sent == []
    print("OK: publica en el tópico y con el contrato correctos (con snapshot anotado); el modo en seco no publica")


if __name__ == "__main__":
    test_decode_labels_and_per_class_nms()
    test_qualifying_filters()
    test_single_flash_does_not_alert()
    test_fire_confirms_once_then_cooldown()
    test_hits_must_fall_inside_the_window()
    test_fire_and_smoke_are_independent_and_best_bbox_wins()
    test_one_count_per_frame()
    test_settings()
    test_detector_requires_a_model()
    test_publish_contract_and_dry_run()
    print("\nTodos los self-tests pasaron.")
