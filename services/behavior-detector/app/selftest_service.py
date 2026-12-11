"""Self-test de behavior-detector sin cámara ni modelo real: un ONNX sintético (salida fija, sin
entrenar) prueba la ruta de inferencia completa; además compuerta de Frigate, configuración y
publicación. Requiere el paquete `onnx` solo para construir ese modelo de prueba.
Corre desde services/behavior-detector con:
    PYTHONPATH=../common python -m app.selftest_service
"""

from __future__ import annotations

import json
import math
import tempfile
from pathlib import Path

import numpy as np

from .analysis import FIGHT, BehaviorEvent
from .config import Settings
from .gate import PresenceGate
from .inference import COCO_CLASSES, PersonDetector
from .mqtt_client import count_topic, handle_count


def synthetic_yolox_onnx(path: Path, side: int, items: list[tuple[float, float, float, float, int, float]]) -> None:
    """ONNX con la interfaz de un YOLOX COCO exportado (entrada images [1,3,side,side], salida
    [1, celdas, 85] sin decodificar) que devuelve siempre las mismas detecciones (cx, cy, w, h, clase,
    confianza) en píxeles de la entrada."""
    import onnx
    from onnx import TensorProto, helper, numpy_helper

    cells = sum((side // s) ** 2 for s in (8, 16, 32))
    raw = np.zeros((1, cells, 85), dtype=np.float32)
    for cx, cy, w, h, cls, conf in items:
        gx, gy = int(cx / 8), int(cy / 8)
        idx = gy * (side // 8) + gx
        raw[0, idx, :5] = (cx / 8 - gx, cy / 8 - gy, math.log(w / 8), math.log(h / 8), 1.0)
        raw[0, idx, 5 + cls] = conf
    nodes = [
        helper.make_node("ReduceMean", ["images"], ["m"], keepdims=0),
        helper.make_node("Mul", ["m", "zero"], ["z"]),
        helper.make_node("Add", ["raw", "z"], ["output"]),
    ]
    graph = helper.make_graph(
        nodes, "yolox_sintetico",
        [helper.make_tensor_value_info("images", TensorProto.FLOAT, [1, 3, side, side])],
        [helper.make_tensor_value_info("output", TensorProto.FLOAT, [1, cells, 85])],
        [numpy_helper.from_array(raw, "raw"), numpy_helper.from_array(np.array(0, dtype=np.float32), "zero")],
    )
    model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 13)])
    model.ir_version = 8
    onnx.save(model, str(path))


def test_person_detector_reads_input_size_and_filters() -> None:
    person, chair = COCO_CLASSES.index("person"), COCO_CLASSES.index("chair")
    frame = np.zeros((720, 1280, 3), np.uint8)  # ratio = side / 1280
    with tempfile.TemporaryDirectory() as tmp:
        for side in (416, 640):
            model = Path(tmp) / f"coco_{side}.onnx"
            # Persona y silla, en píxeles de la entrada del modelo.
            synthetic_yolox_onnx(model, side, [(100, 100, 40, 90, person, 0.9), (250, 150, 60, 40, chair, 0.9)])
            boxes = PersonDetector(str(model)).detect_people(frame)
            ratio = side / 1280
            expected = (int((100 - 20) / ratio), int((100 - 45) / ratio), int((100 + 20) / ratio), int((100 + 45) / ratio))
            assert len(boxes) == 1, f"{side}: solo personas, sin la silla: {boxes}"
            assert all(abs(g - e) <= 2 for g, e in zip(boxes[0], expected)), (side, boxes, expected)
    print("OK: ruta ONNX completa con modelos de 416 y 640 px (tamaño leído del modelo); solo devuelve personas")


def test_abandoned_object_detector_also_reads_input_size() -> None:
    """Regresión del error latente: abandoned-object-detector asumía 640 px y el script ofrece nano/tiny (416)."""
    import importlib.util
    import sys

    path = Path(__file__).resolve().parents[2] / "abandoned-object-detector" / "app" / "inference.py"
    spec = importlib.util.spec_from_file_location("abandoned_inference", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    with tempfile.TemporaryDirectory() as tmp:
        model = Path(tmp) / "coco_416.onnx"
        synthetic_yolox_onnx(model, 416, [(200, 200, 60, 50, COCO_CLASSES.index("suitcase"), 0.9)])
        detections = module.ObjectDetector(str(model)).detect(np.zeros((416, 416, 3), np.uint8))
        assert [d.label for d in detections] == ["suitcase"], detections
    print("OK: abandoned-object-detector funciona con un modelo nano/tiny de 416 px (antes fallaba)")


def test_detector_requires_a_model() -> None:
    try:
        PersonDetector("/no/existe.onnx")
    except FileNotFoundError as exc:
        assert "export_stock_coco_model.py" in str(exc)
        print("OK: sin modelo el detector se niega a arrancar con instrucciones")
        return
    raise AssertionError("debía fallar sin modelo")


def test_presence_gate() -> None:
    g = PresenceGate("patio", min_people=2, started_at=0.0, grace_seconds=10, fallback_seconds=120)
    assert not g.is_open(5), "sin conteo todavía: cerrada"
    g.on_count(1, 6)
    assert not g.is_open(7), "1 persona no basta para peleas"
    g.on_count(2, 8)
    assert g.is_open(9) and g.is_open(500), "con 2 personas queda abierta"
    g.on_count(1, 600)
    assert g.is_open(605) and not g.is_open(611), "se cierra 10 s después de bajar del mínimo"
    g.on_count(0, 700)
    assert not g.is_open(701)

    silent = PresenceGate("sin_conteo", min_people=1, started_at=0.0, fallback_seconds=120)
    assert not silent.is_open(119)
    assert silent.is_open(120) and silent.is_open(10_000), "si Frigate nunca publica el conteo, se abre para siempre"
    silent.on_count(0, 10_001)
    assert silent.is_open(10_002), "una vez forzada, no vuelve a cerrarse"

    gates = {"patio": PresenceGate("patio", 1, 0.0)}
    handle_count(gates, count_topic("patio"), b"3", 1.0)
    handle_count(gates, count_topic("patio"), b"varias", 2.0)  # no numérico: se ignora
    handle_count(gates, "frigate/otra/person", b"0", 3.0)
    assert count_topic("patio") == "frigate/patio/person" and gates["patio"].is_open(4.0)
    print("OK: compuerta de Frigate (mínimo de personas, gracia de 10 s, apertura forzada si no hay conteo)")


def test_settings() -> None:
    s = Settings(behavior_cameras=" patio , anden_1,", behavior_close_pair_cameras="cajero, patio")
    assert s.cameras == ["patio", "anden_1", "cajero"]
    assert s.features("patio") == {"fight": True, "person_down": True, "close_pair": True}
    assert s.features("cajero") == {"fight": False, "person_down": False, "close_pair": True}
    assert Settings(behavior_cameras="patio", behavior_person_down=False).features("patio")["person_down"] is False
    cfg = Settings(behavior_fight_agitation=0.7, behavior_down_seconds=30).analyzer_config()
    assert cfg.fight_agitation == 0.7 and cfg.down_seconds == 30 and cfg.lag_seconds == 0.5
    print("OK: configuración (cámaras de pelea/suelo y de cajero, umbrales)")


def test_publish_contract_and_dry_run() -> None:
    from vigilancia_common import BehaviorDetection

    from .main import publish

    class FakeMqtt:
        def __init__(self):
            self.sent = []

        def publish(self, topic, payload, qos=0):
            self.sent.append((topic, payload, qos))

    frame = np.full((240, 320, 3), 60, np.uint8)
    event = BehaviorEvent(FIGHT, 3, 3.0, (20, 20, 200, 200), {"agitation": 0.81, "pair_speed": 0.2, "samples": 20.0})
    people = [(20, 20, 90, 200), (100, 20, 170, 200), (130, 30, 200, 200)]
    with tempfile.TemporaryDirectory() as tmp:
        mq = FakeMqtt()
        publish("patio", event, frame, people, Settings(behavior_snapshot_dir=str(Path(tmp) / "s")), mq)
        topic, payload, qos = mq.sent[0]
        data = BehaviorDetection.model_validate(json.loads(payload))
        assert topic == "vigilancia/behavior-detector/patio/detection" and qos == 1
        assert data.kind == "fight" and data.people == 3 and data.bbox == (20, 20, 200, 200)
        assert data.metrics["agitation"] == 0.81 and Path(data.snapshot_path).name.startswith("patio_fight_")

        dry = FakeMqtt()
        publish("patio", event, frame, people, Settings(behavior_dry_run=True), dry)
        assert dry.sent == []
    print("OK: publica en el tópico y con el contrato correctos (snapshot anotado); el modo en seco no publica")


if __name__ == "__main__":
    test_person_detector_reads_input_size_and_filters()
    test_abandoned_object_detector_also_reads_input_size()
    test_detector_requires_a_model()
    test_presence_gate()
    test_settings()
    test_publish_contract_and_dry_run()
    print("\nTodos los self-tests pasaron.")
