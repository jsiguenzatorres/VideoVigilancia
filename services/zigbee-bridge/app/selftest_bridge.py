"""Self-test de zigbee-bridge sin Zigbee ni MQTT: mensajes con los formatos que documenta Zigbee2MQTT
(contact true = cerrada, action "emergency", disponibilidad {"state": ...}, sirena {"warning": {...}}).
Corre desde services/zigbee-bridge con:
    PYTHONPATH=../common python -m app.selftest_bridge
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import yaml

from vigilancia_common import PhysicalEvent

from .bridge import ZigbeeBridge
from .devices import parse_config

CONFIG = {
    "devices": {
        "boton_cajero": {"type": "panic", "camera": "cajero", "location": "Cajero 1"},
        "boton_mostrador": {"type": "panic", "actions": ["single", "emergency"]},
        "puerta_bodega": {"type": "door", "camera": "bodega", "location": "Bodega", "left_open_seconds": 120},
        "puerta_libre": {"type": "door", "left_open_seconds": 0, "battery_low_percent": 20},
        "sirena_hall": {"type": "siren", "turn_on": {"warning": {"duration": 30, "mode": "emergency", "strobe": True}},
                        "turn_off": {"warning": {"duration": 0, "mode": "stop", "strobe": False}}},
    },
    "siren": {"on_rules": ["fire_detected", "smoke_detected"], "cooldown_seconds": 120},
}


class Rig:
    def __init__(self, config=CONFIG):
        self.sent: list[tuple[str, dict, int]] = []
        self.bridge = ZigbeeBridge(parse_config(config), lambda t, p, q: self.sent.append((t, json.loads(p), q)))

    def send(self, topic: str, payload, now: float = 0.0, retained: bool = False) -> None:
        raw = payload if isinstance(payload, bytes) else (payload if isinstance(payload, str) else json.dumps(payload)).encode()
        self.bridge.handle_message(topic, raw, retained, now)

    def take(self):
        out, self.sent = self.sent, []
        return out


def physical(sent) -> list[PhysicalEvent]:
    return [PhysicalEvent.model_validate(p) for t, p, _ in sent if t.startswith("vigilancia/physical/")]


def test_panic_button() -> None:
    r = Rig()
    r.send("zigbee2mqtt/boton_cajero", {"action": "emergency", "battery": 100, "linkquality": 80})
    ((topic, payload, qos),) = r.take()
    assert topic == "vigilancia/manual/panic" and qos == 1
    assert payload["camera"] == "cajero" and payload["triggered_by"] == "boton:boton_cajero"
    assert "Cajero 1" in payload["note"] and "emergency" in payload["note"] and payload["timestamp"]

    r.send("zigbee2mqtt/boton_cajero", {"action": "hold"})
    assert len(r.take()) == 1, "mantener pulsado también (evita toques accidentales)"
    for ignored in ({"action": "single"}, {"action": ""}, {"battery": 90}, {"action": "double"}):
        r.send("zigbee2mqtt/boton_cajero", ignored)
    assert r.take() == [], "un toque suelto, una acción vacía o un reporte de batería no son un pánico"

    r.send("zigbee2mqtt/boton_cajero", {"action": "emergency"}, retained=True)
    assert r.take() == [], "un mensaje RETENIDO es una foto vieja: no dispara pánico"
    r.send("zigbee2mqtt/boton_mostrador", {"action": "single"})
    ((_, payload, _),) = r.take()
    assert payload["camera"] is None, "sin cámara configurada, el pánico va sin cámara"
    r.send("zigbee2mqtt/boton_desconocido", {"action": "emergency"})
    assert r.take() == [], "dispositivos que no están en devices.yml se ignoran"
    print("OK: pánico físico (mismo tópico que el del dashboard); toque suelto, retenido y desconocidos se ignoran")


def test_door_open_and_left_open() -> None:
    r = Rig()
    t = "zigbee2mqtt/puerta_bodega"
    r.send(t, {"contact": True}, now=0)
    assert r.take() == [], "línea base: cerrada"
    r.send(t, {"contact": False, "battery": 90}, now=100)
    (e,) = physical(r.take())
    assert (e.device, e.kind, e.camera, e.location) == ("puerta_bodega", "door_opened", "bodega", "Bodega")
    r.send(t, {"contact": False, "battery": 89}, now=110)
    assert r.take() == [], "reportes repetidos con la puerta abierta no son otra apertura"
    r.bridge.tick(100 + 119)
    assert r.take() == [], "aún no cumple left_open_seconds"
    r.bridge.tick(100 + 120)
    (e,) = physical(r.take())
    assert e.kind == "door_left_open" and "120" in e.detail
    r.bridge.tick(100 + 500)
    assert r.take() == [], "avisa una sola vez por apertura"

    r.send(t, {"contact": True}, now=700)
    r.send(t, {"contact": False}, now=710)
    assert [e.kind for e in physical(r.take())] == ["door_opened"], "cerrar y volver a abrir es una apertura nueva"
    r.bridge.tick(710 + 121)
    assert [e.kind for e in physical(r.take())] == ["door_left_open"], "y su temporizador se reinició"

    free = "zigbee2mqtt/puerta_libre"
    r.send(free, {"contact": True}, now=0), r.send(free, {"contact": False}, now=5)
    r.bridge.tick(100_000)
    assert [e.kind for e in physical(r.take())] == ["door_opened"], "left_open_seconds: 0 desactiva el aviso de puerta abierta"
    print("OK: puerta: apertura (línea base silenciosa), abierta demasiado tiempo (una vez) y reinicio al cerrar")


def test_door_first_observation_and_retained() -> None:
    r = Rig()
    t = "zigbee2mqtt/puerta_bodega"
    r.send(t, {"contact": False}, now=0)  # primer mensaje: ya estaba abierta
    assert r.take() == [], "la primera observación es línea base, aunque sea 'abierta'"
    r.bridge.tick(130)
    assert [e.kind for e in physical(r.take())] == ["door_left_open"], "pero sí cuenta para 'abierta demasiado tiempo'"

    r2 = Rig()
    r2.send(t, {"contact": True}, now=0)
    r2.send(t, {"contact": False}, now=10, retained=True)
    assert r2.take() == [], "un cambio RETENIDO no es 'alguien la abrió ahora'"
    print("OK: primera observación y mensajes retenidos son línea base, no aperturas")


def test_battery_and_offline() -> None:
    r = Rig()
    t = "zigbee2mqtt/puerta_bodega"
    r.send(t, {"contact": True, "battery": 40})
    r.send(t, {"contact": True, "battery": 15})
    (e,) = physical(r.take())
    assert e.kind == "sensor_battery_low" and "15%" in e.detail
    r.send(t, {"battery": 12})
    assert r.take() == [], "una vez por bajada"
    r.send(t, {"battery": 21}), r.send(t, {"battery": 10})
    assert [e.kind for e in physical(r.take())] == ["sensor_battery_low"], "se rearma al recuperarse (> umbral + 5)"
    r.send("zigbee2mqtt/puerta_libre", {"battery": 20})
    assert [e.device for e in physical(r.take())] == ["puerta_libre"], "umbral por dispositivo (20 %)"
    flag = Rig()
    flag.send(t, {"battery_low": True}), flag.send(t, {"battery_low": True})
    assert [e.kind for e in physical(flag.take())] == ["sensor_battery_low"], "sensores que solo reportan battery_low: una vez"
    flag.send(t, {"battery_low": False}), flag.send(t, {"battery_low": True})
    assert [e.kind for e in physical(flag.take())] == ["sensor_battery_low"], "y se rearma cuando deja de estarlo"

    off = Rig()
    a = "zigbee2mqtt/puerta_bodega/availability"
    off.send(a, {"state": "online"})
    assert off.take() == []
    off.send(a, {"state": "offline"})
    (e,) = physical(off.take())
    assert e.kind == "sensor_offline" and e.device == "puerta_bodega"
    off.send(a, {"state": "offline"})
    assert off.take() == [], "repetir 'offline' no vuelve a avisar"
    off.send(a, "online"), off.send(a, "offline")  # texto plano también
    assert [e.kind for e in physical(off.take())] == ["sensor_offline"], "vuelve a avisar tras recuperarse y caer otra vez"
    off.send("zigbee2mqtt/otra_cosa/availability", {"state": "offline"})
    assert off.take() == []

    coord = Rig()
    coord.send("zigbee2mqtt/bridge/state", {"state": "online"})
    coord.send("zigbee2mqtt/bridge/state", {"state": "offline"})
    (e,) = physical(coord.take())
    assert e.device == "zigbee2mqtt" and e.kind == "sensor_offline" and "ningún sensor" in e.detail
    print("OK: batería baja (una vez, con rearme), sensor sin señal (JSON o texto) y coordinador caído")


def test_siren() -> None:
    r = Rig()
    assert "vigilancia/alert-orchestrator/alerts" in r.bridge.topics()

    def alert(rule: str) -> dict:
        return {"alert_id": "1", "rule_triggered": rule, "source": "fire_smoke", "camera": "bodega", "severity": "critical",
                "event_type": "fire", "description": "x", "timestamp": "2026-09-22T10:00:00Z"}

    r.send("vigilancia/alert-orchestrator/alerts", alert("weapon_detected"), now=0)
    r.send("vigilancia/alert-orchestrator/alerts", alert("panic_button"), now=1)
    assert r.take() == [], "por defecto la sirena NO suena con armas ni pánico (podría escalar la violencia)"
    r.send("vigilancia/alert-orchestrator/alerts", alert("fire_detected"), now=10)
    ((topic, payload, qos),) = r.take()
    assert topic == "zigbee2mqtt/sirena_hall/set" and qos == 1
    assert payload == {"warning": {"duration": 30, "mode": "emergency", "strobe": True}}
    r.send("vigilancia/alert-orchestrator/alerts", alert("smoke_detected"), now=60)
    assert r.take() == [], "cooldown de 120 s: no se reactiva a cada alerta"
    r.send("vigilancia/alert-orchestrator/alerts", alert("smoke_detected"), now=131)
    assert len(r.take()) == 1
    r.send("vigilancia/alert-orchestrator/alerts", b"no es json", now=500)
    assert r.take() == []

    no_siren = Rig({"devices": {"p": {"type": "panic"}}})
    assert "vigilancia/alert-orchestrator/alerts" not in no_siren.bridge.topics(), "sin sirena no se suscribe a las alertas"
    print("OK: la sirena suena solo con las reglas configuradas (por defecto, fuego), con cooldown")


def test_topics() -> None:
    topics = Rig().bridge.topics()
    assert "zigbee2mqtt/bridge/state" in topics and "zigbee2mqtt/boton_cajero" in topics
    assert "zigbee2mqtt/puerta_bodega/availability" in topics
    custom = Rig({"base_topic": "z2m", "devices": {"p": {"type": "panic"}}})
    assert custom.bridge.topics() == ["z2m/bridge/state", "z2m/p", "z2m/p/availability"]
    custom.send("z2m/p", {"action": "emergency"})
    assert len(custom.take()) == 1
    print("OK: tópicos suscritos y base_topic configurable")


def test_config_validation() -> None:
    def bad(raw, fragment: str) -> None:
        try:
            parse_config(raw)
        except ValueError as exc:
            assert fragment in str(exc), (fragment, str(exc))
            return
        raise AssertionError(f"debía rechazarse: {fragment}")

    bad(None, "falta 'devices'")
    bad({"devices": {}}, "falta 'devices'")
    bad({"devices": {"a": {"type": "camara"}}}, "'type' debe ser uno de")
    bad({"devices": {"a": {"type": "door", "left_open": 5}}}, "claves desconocidas ['left_open']")
    bad({"devices": {"a": {"type": "panic", "left_open_seconds": 5}}}, "claves desconocidas")
    bad({"devices": {"a": {"type": "door", "left_open_seconds": -1}}}, "left_open_seconds")
    bad({"devices": {"a": {"type": "door", "battery_low_percent": 150}}}, "battery_low_percent")
    bad({"devices": {"a": {"type": "panic", "actions": []}}}, "actions")
    bad({"devices": {"s": {"type": "siren"}}}, ".turn_on es obligatorio")
    bad(yaml.safe_load("{devices: {s: {type: siren, on: {warning: {mode: emergency}}}}}"), "turn_on")  # la trampa de YAML 1.1
    bad({"devices": {"p": {"type": "panic"}}, "siren": {"on_rules": ["fire_detected"]}}, "ningún dispositivo con type: siren")
    bad({"devices": {"p": {"type": "panic"}}, "siren": {"regla": "x"}}, "solo admite")
    bad({"devices": {"p": {"type": "panic"}}, "extra": 1}, "claves desconocidas")
    only_buttons = parse_config({"devices": {"p": {"type": "panic"}}})  # el caso más común: sin sirena ni sección siren
    assert not only_buttons.sirens and not only_buttons.siren.on_rules
    parse_config({"devices": {"p": {"type": "panic"}}, "siren": {"on_rules": []}})
    with_siren = parse_config({"devices": {"s": {"type": "siren", "turn_on": {"warning": {"mode": "emergency"}}}}})
    assert with_siren.siren.on_rules == frozenset({"fire_detected"}), "con sirena, por defecto solo fuego"

    from .devices import load_config

    with tempfile.TemporaryDirectory() as tmp:
        try:
            load_config(Path(tmp) / "no_existe.yml")
        except ValueError as exc:
            assert "devices.example.yml" in str(exc)
        else:
            raise AssertionError("debía fallar sin devices.yml")

    example = Path(__file__).resolve().parents[3] / "zigbee" / "devices.example.yml"
    cfg = load_config(example)
    assert cfg.sirens and cfg.siren.on_rules == frozenset({"fire_detected"}), "el ejemplo del repo es válido"
    print("OK: configuración inválida falla con mensaje claro; el devices.example.yml del repo es válido")


def test_mqtt_wiring_and_startup() -> None:
    """El cableado con paho (suscripciones y callbacks) y el arranque estricto, sin broker real."""
    import os
    import subprocess
    import sys
    from types import SimpleNamespace
    from unittest import mock

    import paho.mqtt.client as mqtt

    from .config import Settings
    from .mqtt_client import build_mqtt_client

    published: list[tuple] = []
    subscribed: list[str] = []
    with mock.patch.object(mqtt.Client, "connect"),          mock.patch.object(mqtt.Client, "publish", lambda self, topic, payload=None, qos=0, retain=False: published.append((topic, payload, qos, retain)) or SimpleNamespace(rc=mqtt.MQTT_ERR_SUCCESS)),          mock.patch.object(mqtt.Client, "subscribe", lambda self, topic, qos=0: subscribed.append(topic)):
        client = build_mqtt_client(Settings(mqtt_username="u", mqtt_password="p"), lambda publish: ZigbeeBridge(parse_config(CONFIG), publish))
        client.on_connect(client, None, None, 0)
        assert "zigbee2mqtt/boton_cajero" in subscribed and "vigilancia/alert-orchestrator/alerts" in subscribed
        assert ("vigilancia/system/health/zigbee-bridge", "online", 0, True) in published, "avisa que está vivo (el watchdog lo vigila)"
        msg = SimpleNamespace(topic="zigbee2mqtt/boton_cajero", payload=b'{"action": "emergency"}', retain=False)
        client.on_message(client, None, msg)
        panic = [p for p in published if p[0] == "vigilancia/manual/panic"]
        assert len(panic) == 1 and panic[0][2] == 1, "el pánico llega por QoS 1"
        stale = SimpleNamespace(topic="zigbee2mqtt/boton_cajero", payload=b'{"action": "emergency"}', retain=True)
        client.on_message(client, None, stale)
        assert len([p for p in published if p[0] == "vigilancia/manual/panic"]) == 1, "el flag retain de paho llega al puente"

    # Arranque estricto: sin devices.yml o con uno inválido el proceso termina con error (no queda "vivo y sordo").
    root = Path(__file__).resolve().parents[1]
    env = {**os.environ, "PYTHONPATH": str(root.parent / "common"), "PYTHONIOENCODING": "utf-8"}
    with tempfile.TemporaryDirectory() as tmp:
        bad = Path(tmp) / "devices.yml"
        bad.write_text("{devices: {b: {type: panic, accions: [x]}}}", encoding="utf-8")  # error tipográfico en 'actions'
        for path in (bad, Path(tmp) / "no_existe.yml"):
            done = subprocess.run([sys.executable, "-m", "app.main"], cwd=root, env={**env, "ZIGBEE_DEVICES_FILE": str(path)},
                                  capture_output=True, text=True, timeout=30)
            assert done.returncode == 1 and ("desconocidas" in done.stderr or "No existe" in done.stderr), (path.name, done.stderr[-300:])
    print("OK: cableado MQTT (suscripciones, health, retain, QoS 1) y arranque estricto con devices.yml inválido o ausente")


if __name__ == "__main__":
    test_panic_button()
    test_door_open_and_left_open()
    test_door_first_observation_and_retained()
    test_battery_and_offline()
    test_siren()
    test_topics()
    test_config_validation()
    test_mqtt_wiring_and_startup()
    print("\nTodos los self-tests pasaron.")
