"""Traduce los mensajes de Zigbee2MQTT a eventos del sistema, y hace sonar la sirena. Lógica pura: recibe
mensajes MQTT y el tiempo, y publica a través de un `publish(topic, payload, qos)` inyectado (ver
selftest_bridge.py).

  - Botón de pánico: publica en vigilancia/manual/panic, el mismo tópico y formato que el botón del
    dashboard, así que usa la misma regla bloqueada `panic_button`.
  - Contacto de puerta: `door_opened` al pasar de cerrada a abierta, `door_left_open` si sigue abierta
    tras `left_open_seconds`. La regla decide si abrirla es normal (horario de operación).
  - Salud: `sensor_offline` (disponibilidad de Zigbee2MQTT o coordinador caído) y `sensor_battery_low`.
  - Sirena: cuando el orquestador emite una alerta de una de las reglas configuradas, publica el JSON
    de encendido de cada sirena.

Un mensaje RETENIDO nunca dispara un pánico ni una apertura: es una foto vieja, y reproducirla al
reconectar daría una falsa alarma."""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable
from datetime import datetime, timezone

from vigilancia_common import PhysicalEvent, Topics

from .devices import BridgeConfig, Device

logger = logging.getLogger("zigbee-bridge")
Publish = Callable[[str, str, int], None]


class ZigbeeBridge:
    def __init__(self, config: BridgeConfig, publish: Publish):
        self._cfg = config
        self._publish = publish
        self._door_open_since: dict[str, float] = {}
        self._door_left_alerted: set[str] = set()
        self._door_state: dict[str, bool] = {}  # True = abierta
        self._battery_low: set[str] = set()
        self._online: dict[str, bool] = {}
        self._last_siren: float | None = None
        self._lock = threading.Lock()  # tick() corre en el hilo principal; los mensajes, en el de paho

    def topics(self) -> list[str]:
        base = self._cfg.base_topic
        topics = [f"{base}/bridge/state"]
        for name in self._cfg.devices:
            topics += [f"{base}/{name}", f"{base}/{name}/availability"]
        if self._cfg.sirens:
            topics.append(Topics.ALERTS)
        return topics

    # ------------------------------------------------------------------ entrada

    def handle_message(self, topic: str, payload: bytes, retained: bool, now: float) -> None:
        with self._lock:
            self._handle(topic, payload, retained, now)

    def _handle(self, topic: str, payload: bytes, retained: bool, now: float) -> None:
        try:
            data = json.loads(payload.decode("utf-8")) if payload else None
        except (ValueError, UnicodeDecodeError):
            data = payload.decode("utf-8", errors="replace").strip()  # disponibilidad en texto plano
        base = self._cfg.base_topic

        if topic == Topics.ALERTS:
            if isinstance(data, dict):
                self._on_alert(data, now)
            return
        if topic == f"{base}/bridge/state":
            self._on_online("zigbee2mqtt", _state_of(data), coordinator=True)
            return
        if not topic.startswith(f"{base}/"):
            return
        rest = topic[len(base) + 1 :]
        if rest.endswith("/availability"):
            name = rest[: -len("/availability")]
            if name in self._cfg.devices:
                self._on_online(name, _state_of(data))
            return
        device = self._cfg.devices.get(rest)
        if device is not None and isinstance(data, dict):
            self._on_state(device, data, retained, now)

    def tick(self, now: float) -> None:
        """Llamar cada segundo: avisa de las puertas que llevan demasiado tiempo abiertas."""
        with self._lock:
            self._tick(now)

    def _tick(self, now: float) -> None:
        for name, since in list(self._door_open_since.items()):
            device = self._cfg.devices[name]
            if device.left_open_seconds > 0 and name not in self._door_left_alerted and now - since >= device.left_open_seconds:
                self._door_left_alerted.add(name)
                self._event(device, "door_left_open", f"Lleva {round(now - since)} s abierta")

    # ------------------------------------------------------------------ estado de cada dispositivo

    def _on_state(self, device: Device, data: dict, retained: bool, now: float) -> None:
        if device.type == "panic":
            action = data.get("action")
            if action in device.actions and not retained:
                self._panic(device, action)
        elif device.type == "door" and isinstance(data.get("contact"), bool):
            self._on_contact(device, is_open=not data["contact"], retained=retained, now=now)  # contact true = cerrada
        self._check_battery(device, data)

    def _on_contact(self, device: Device, is_open: bool, retained: bool, now: float) -> None:
        previous = self._door_state.get(device.name)
        self._door_state[device.name] = is_open
        if is_open:
            self._door_open_since.setdefault(device.name, now)
            # La primera observación (o una retenida) es la línea base: no es "alguien la abrió".
            if previous is False and not retained:
                self._event(device, "door_opened", None)
        else:
            self._door_open_since.pop(device.name, None)
            self._door_left_alerted.discard(device.name)

    def _check_battery(self, device: Device, data: dict) -> None:
        percent, flag = data.get("battery"), data.get("battery_low")
        low = (flag is True) or (isinstance(percent, (int, float)) and not isinstance(percent, bool)
                                 and percent <= device.battery_low_percent)
        rearmed = flag is False or (isinstance(percent, (int, float)) and not isinstance(percent, bool)
                                    and percent > device.battery_low_percent + 5)
        if low and device.name not in self._battery_low:
            self._battery_low.add(device.name)
            detail = f"Batería al {percent}%" if isinstance(percent, (int, float)) else "El dispositivo reporta batería baja"
            self._event(device, "sensor_battery_low", detail)
        elif rearmed:
            self._battery_low.discard(device.name)

    def _on_online(self, name: str, state: str | None, coordinator: bool = False) -> None:
        if state not in ("online", "offline"):
            return
        was_online = self._online.get(name, True)
        self._online[name] = state == "online"
        if state != "offline" or not was_online:
            return  # solo se avisa al pasar a "offline"; repetir "offline" no vuelve a avisar
        if coordinator:
            self._emit(PhysicalEvent(device="zigbee2mqtt", kind="sensor_offline", location="Coordinador Zigbee",
                                     detail="Zigbee2MQTT está fuera de línea: ningún sensor ni botón físico funciona",
                                     timestamp=datetime.now(timezone.utc)))
        else:
            self._event(self._cfg.devices[name], "sensor_offline", "Dejó de reportar a Zigbee2MQTT")

    # ------------------------------------------------------------------ salidas

    def _panic(self, device: Device, action: str) -> None:
        note = f"Botón físico '{device.name}'" + (f" ({device.location})" if device.location else "") + f": {action}"
        payload = json.dumps({"triggered_by": f"boton:{device.name}", "camera": device.camera, "note": note,
                              "timestamp": datetime.now(timezone.utc).isoformat()})
        self._publish(Topics.MANUAL_PANIC, payload, 1)
        logger.warning("PÁNICO físico: %s", note)

    def _event(self, device: Device, kind: str, detail: str | None) -> None:
        self._emit(PhysicalEvent(device=device.name, kind=kind, camera=device.camera, location=device.location,
                                 detail=detail, timestamp=datetime.now(timezone.utc)))

    def _emit(self, event: PhysicalEvent) -> None:
        self._publish(Topics.physical_event(event.device), event.model_dump_json(), 1)
        logger.warning("Evento físico '%s' de %s: %s", event.kind, event.device, event.detail or "")

    def _on_alert(self, alert: dict, now: float) -> None:
        if alert.get("rule_triggered") not in self._cfg.siren.on_rules:
            return
        if self._last_siren is not None and now - self._last_siren < self._cfg.siren.cooldown_seconds:
            return
        self._last_siren = now
        for siren in self._cfg.sirens:
            self._publish(f"{self._cfg.base_topic}/{siren.name}/set", json.dumps(siren.on), 1)
        logger.warning("Sirena activada por la alerta '%s' (%s)", alert.get("rule_triggered"), alert.get("camera"))


def _state_of(data) -> str | None:
    """Disponibilidad: JSON {"state": "online"} (lo que documenta Zigbee2MQTT) o texto plano."""
    if isinstance(data, dict):
        data = data.get("state")
    return data.strip().lower() if isinstance(data, str) else None
