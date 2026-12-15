"""Pruebas del parseo de eventos de Frigate (formas de la placa leída). Uso, desde services/alert-orchestrator:
    PYTHONPATH=../common:. python -m app.selftest_parsers"""

from .mqtt_client import parse_frigate_event

BASE = {"id": "1.0-a", "camera": "estacionamiento", "label": "car", "start_time": 1.0, "top_score": 0.8,
        "current_zones": ["acceso"], "entered_zones": ["acceso"]}

CASOS = [
    ("sub_label con la placa", {"sub_label": "P123456"}, "plate", "P123456"),
    ("sub_label como [placa, score]", {"sub_label": ["P123456", 0.9]}, "plate", "P123456"),
    ("recognized_license_plate de primer nivel", {"recognized_license_plate": "P123456"}, "plate", "P123456"),
    ("recognized_license_plate dentro de data", {"data": {"recognized_license_plate": "P123456"}}, "plate", "P123456"),
    ("auto sin placa leída", {}, "car", None),
]

if __name__ == "__main__":
    for nombre, extra, tipo, placa in CASOS:
        e = parse_frigate_event({"type": "new", "after": {**BASE, **extra}})
        assert e is not None and e.event_type == tipo and e.sub_label == placa, (nombre, e)
        print(f"OK parser: {nombre} -> {tipo}")
    print("\nSelf-tests de parseo pasaron.")
