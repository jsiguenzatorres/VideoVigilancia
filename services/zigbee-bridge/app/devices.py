"""Configuración de los dispositivos Zigbee (devices.yml) con validación estricta: un dispositivo mal
descrito no debe fallar en silencio cuando llegue el momento de usarlo (un botón de pánico que no dispara)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

TYPES = ("panic", "door", "siren")
_COMMON_KEYS = {"type", "camera", "location", "battery_low_percent"}
_TYPE_KEYS = {
    "panic": {"actions"},
    "door": {"left_open_seconds"},
    "siren": {"turn_on", "turn_off"},  # NO "on"/"off": YAML 1.1 los lee como True/False
}
# Acciones con las que los botones de pánico de Zigbee2MQTT suelen anunciarse (Nedis y Tuya SOS: "emergency";
# Climax: "emergency" o "panic"). "hold" (mantener pulsado) sirve en botones genéricos y evita pulsaciones
# accidentales. "single" NO se incluye por defecto: un toque suelto es demasiado fácil de activar por error.
DEFAULT_PANIC_ACTIONS = ("emergency", "panic", "hold")


@dataclass(frozen=True)
class Device:
    name: str
    type: str
    camera: str | None = None
    location: str | None = None
    battery_low_percent: int = 15
    actions: frozenset[str] = frozenset()  # panic
    left_open_seconds: float = 300.0  # door (0 = sin aviso)
    on: dict = field(default_factory=dict)  # siren
    off: dict | None = None  # siren


@dataclass(frozen=True)
class SirenPolicy:
    on_rules: frozenset[str] = frozenset({"fire_detected"})
    cooldown_seconds: float = 120.0


@dataclass(frozen=True)
class BridgeConfig:
    devices: dict[str, Device]
    siren: SirenPolicy
    base_topic: str = "zigbee2mqtt"

    @property
    def sirens(self) -> list[Device]:
        return [d for d in self.devices.values() if d.type == "siren"]


def parse_config(raw) -> BridgeConfig:
    if not isinstance(raw, dict) or not isinstance(raw.get("devices"), dict) or not raw["devices"]:
        raise ValueError("devices.yml: falta 'devices' (un mapa nombre -> configuración, con al menos un dispositivo)")
    unknown_top = set(raw) - {"devices", "siren", "base_topic"}
    if unknown_top:
        raise ValueError(f"devices.yml: claves desconocidas {sorted(unknown_top)} (válidas: devices, siren, base_topic)")

    devices = {}
    for name, cfg in raw["devices"].items():
        where = f"devices.{name}"
        if not isinstance(cfg, dict) or cfg.get("type") not in TYPES:
            raise ValueError(f"{where}: 'type' debe ser uno de {list(TYPES)}")
        kind = cfg["type"]
        unknown = set(cfg) - _COMMON_KEYS - _TYPE_KEYS[kind]
        if unknown & {True, False}:
            raise ValueError(
                f"{where}: usa 'turn_on' / 'turn_off' en vez de 'on' / 'off' (YAML interpreta on/off como "
                "verdadero/falso y la clave se pierde)"
            )
        if unknown:
            raise ValueError(f"{where}: claves desconocidas {sorted(unknown)} para un dispositivo '{kind}'")

        kwargs: dict = {"name": str(name), "type": kind, "camera": cfg.get("camera"), "location": cfg.get("location")}
        battery = cfg.get("battery_low_percent", 15)
        if isinstance(battery, bool) or not isinstance(battery, int) or not 0 <= battery <= 100:
            raise ValueError(f"{where}.battery_low_percent debe ser un entero entre 0 y 100")
        kwargs["battery_low_percent"] = battery

        if kind == "panic":
            actions = cfg.get("actions", list(DEFAULT_PANIC_ACTIONS))
            if not isinstance(actions, list) or not actions or not all(isinstance(a, str) and a for a in actions):
                raise ValueError(f"{where}.actions debe ser una lista de textos (ej. [emergency, hold])")
            kwargs["actions"] = frozenset(actions)
        elif kind == "door":
            seconds = cfg.get("left_open_seconds", 300)
            if isinstance(seconds, bool) or not isinstance(seconds, (int, float)) or seconds < 0:
                raise ValueError(f"{where}.left_open_seconds debe ser un número >= 0 (0 = sin aviso)")
            kwargs["left_open_seconds"] = float(seconds)
        else:
            on = cfg.get("turn_on")
            if not isinstance(on, dict) or not on:
                raise ValueError(
                    f"{where}.turn_on es obligatorio: el JSON que hace sonar TU modelo de sirena (mira su página en "
                    "zigbee2mqtt.io/devices; los campos varían por modelo)"
                )
            off = cfg.get("turn_off")
            if off is not None and not isinstance(off, dict):
                raise ValueError(f"{where}.turn_off debe ser un mapa (el JSON que la apaga) o no ponerse")
            kwargs["on"], kwargs["off"] = on, off
        devices[name] = Device(**kwargs)

    siren_raw = raw.get("siren") or {}
    if not isinstance(siren_raw, dict) or set(siren_raw) - {"on_rules", "cooldown_seconds"}:
        raise ValueError("siren: solo admite 'on_rules' (lista de reglas) y 'cooldown_seconds'")
    has_siren = any(d.type == "siren" for d in devices.values())
    on_rules = siren_raw.get("on_rules", ["fire_detected"] if has_siren else [])
    if not isinstance(on_rules, list) or not all(isinstance(r, str) and r for r in on_rules):
        raise ValueError("siren.on_rules debe ser una lista de nombres de regla (ej. [fire_detected])")
    cooldown = siren_raw.get("cooldown_seconds", 120)
    if isinstance(cooldown, bool) or not isinstance(cooldown, (int, float)) or cooldown < 0:
        raise ValueError("siren.cooldown_seconds debe ser un número >= 0")
    config = BridgeConfig(devices, SirenPolicy(frozenset(on_rules), float(cooldown)), str(raw.get("base_topic", "zigbee2mqtt")))
    if on_rules and not has_siren:
        raise ValueError("siren.on_rules tiene reglas pero no hay ningún dispositivo con type: siren (o deja on_rules: [])")
    return config


def load_config(path: str | Path) -> BridgeConfig:
    p = Path(path)
    if not p.is_file():
        raise ValueError(
            f"No existe {p}. Copia zigbee/devices.example.yml a zigbee/devices.yml y descríbelo con los nombres "
            "(friendly_name) que les diste en Zigbee2MQTT."
        )
    return parse_config(yaml.safe_load(p.read_text(encoding="utf-8")))
