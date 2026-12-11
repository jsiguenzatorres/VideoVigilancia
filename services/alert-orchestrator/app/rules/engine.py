"""Motor de reglas simple, basado en YAML. Evalúa un UnifiedEvent (más un
contexto adicional calculado por el caller, ej. watchlist_match) contra la
lista de reglas en orden y devuelve la primera que matchea, respetando un
cooldown por (cámara, regla) para no generar alertas repetidas.

Además de las condiciones sobre el evento, soporta horarios con nombre
("schedules" en rules.yml) y zonas de Frigate — ver el encabezado de rules.yml."""

from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import yaml

from vigilancia_common import BUSINESS_TYPES, SITE_SCHEDULE, EventSource, Schedule, UnifiedEvent, parse_schedule

_CONDITIONS = frozenset(
    {
        "source",
        "event_type",
        "threat_level_gte",
        "min_confidence",
        "min_risk_score",
        "watchlist_match",
        "unauthorized_fleet_plate",
        "zone",
        "in_schedule",
        "outside_schedule",
        "after_hours_camera",
        "recent_event",
    }
)
_EVENT_SOURCES = frozenset(s.value for s in EventSource)


@dataclass
class Rule:
    name: str
    when: dict
    severity: str
    description: str
    cooldown_seconds: int = 60
    title: str = ""
    category: str = "General"
    requires: str | None = None
    locked: bool = False
    profiles: tuple[str, ...] = ()

    @property
    def uses_operating_hours(self) -> bool:
        return SITE_SCHEDULE in (self.when.get("in_schedule"), self.when.get("outside_schedule"))


class RuleEngine:
    def __init__(self, rules_path: str | Path):
        self._rules_path = Path(rules_path)
        self._rules: list[Rule] = []
        self._schedules: dict[str, Schedule] = {}
        self._last_triggered: dict[tuple[str, str], float] = {}
        # Eventos recientes (instante, cámara, fuente, tipo) para la condición recent_event.
        self._recent: deque[tuple[float, str, str, str]] = deque()
        self._recent_window = 0.0
        self.reload()

    def reload(self) -> None:
        data = yaml.safe_load(self._rules_path.read_text(encoding="utf-8")) or {}
        if SITE_SCHEDULE in (data.get("schedules") or {}):
            raise ValueError(
                f"'{SITE_SCHEDULE}' es el horario de operación del sitio (se edita en el dashboard): "
                "no se puede definir en 'schedules' de rules.yml"
            )
        schedules = {name: parse_schedule(name, raw) for name, raw in (data.get("schedules") or {}).items()}

        rules = []
        for r in data.get("rules", []):
            when = r.get("when", {})
            self._validate_when(r["name"], when, schedules)
            unknown_profiles = sorted(set(r.get("profiles") or ()) - set(BUSINESS_TYPES))
            if unknown_profiles:
                raise ValueError(
                    f"Regla '{r['name']}': profiles desconocidos {unknown_profiles}; válidos: {sorted(BUSINESS_TYPES)}"
                )
            rules.append(
                Rule(
                    name=r["name"],
                    when=when,
                    severity=r["severity"],
                    description=r.get("description", r["name"]),
                    cooldown_seconds=int(r.get("cooldown_seconds", 60)),
                    title=r.get("title", r["name"]),
                    category=r.get("category", "General"),
                    requires=r.get("requires"),
                    locked=bool(r.get("locked", False)),
                    profiles=tuple(r.get("profiles") or ()),
                )
            )
        self._schedules, self._rules = schedules, rules
        self._recent_window = max(
            (float(r.when["recent_event"]["within_seconds"]) for r in rules if "recent_event" in r.when), default=0.0
        )

    @staticmethod
    def _validate_when(rule_name: str, when: dict, schedules: dict[str, Schedule]) -> None:
        # Una condición mal escrita se ignoraría y la regla dispararía siempre
        # (o nunca): mejor que el servicio se niegue a arrancar.
        unknown = sorted(set(when) - _CONDITIONS)
        if unknown:
            raise ValueError(f"Regla '{rule_name}': condición desconocida {unknown}; válidas: {sorted(_CONDITIONS)}")
        for key in ("in_schedule", "outside_schedule"):
            if key in when and when[key] not in schedules and when[key] != SITE_SCHEDULE:
                raise ValueError(
                    f"Regla '{rule_name}': {key} usa el horario {when[key]!r}, que no está en 'schedules' "
                    f"(definidos: {sorted(schedules)})"
                )
        if "recent_event" in when:
            RuleEngine._validate_recent_event(rule_name, when["recent_event"])

    @staticmethod
    def _validate_recent_event(rule_name: str, spec) -> None:
        where = f"Regla '{rule_name}': recent_event"
        if not isinstance(spec, dict) or set(spec) - {"within_seconds", "match"}:
            raise ValueError(f"{where} debe tener solo 'within_seconds' y 'match'")
        within = spec.get("within_seconds")
        if isinstance(within, bool) or not isinstance(within, (int, float)) or within <= 0:
            raise ValueError(f"{where}.within_seconds debe ser un número de segundos > 0")
        match = spec.get("match")
        if not isinstance(match, list) or not match:
            raise ValueError(f"{where}.match debe ser una lista con al menos un criterio, ej. [{{source: audio_risk}}]")
        for i, item in enumerate(match):
            if not isinstance(item, dict) or not item or set(item) - {"source", "event_type"}:
                raise ValueError(f"{where}.match[{i}]: usa 'source' y/o 'event_type' (texto o lista)")
            for key, value in item.items():
                values = [value] if isinstance(value, str) else value
                if not isinstance(values, list) or not values or not all(isinstance(v, str) for v in values):
                    raise ValueError(f"{where}.match[{i}].{key}: debe ser texto o lista de textos")
                if key == "source" and set(values) - _EVENT_SOURCES:
                    raise ValueError(
                        f"{where}.match[{i}].source: fuentes desconocidas {sorted(set(values) - _EVENT_SOURCES)}"
                    )

    def _recent_match(self, spec: dict, camera: str, now_ts: float) -> bool:
        """¿Hubo, en esta misma cámara y dentro de la ventana, un evento que cumpla algún criterio de `match`?
        Dentro de un criterio, source y event_type deben cumplirse ambos; entre criterios basta uno."""
        cutoff = now_ts - float(spec["within_seconds"])
        for ts, cam, source, event_type in self._recent:
            if cam != camera or ts < cutoff or ts > now_ts:
                continue
            for item in spec["match"]:
                sources = item.get("source")
                types = item.get("event_type")
                if sources is not None and source not in ([sources] if isinstance(sources, str) else sources):
                    continue
                if types is not None and event_type not in ([types] if isinstance(types, str) else types):
                    continue
                return True
        return False

    def _matches(
        self, rule: Rule, event: UnifiedEvent, context: dict, now: datetime, site_hours: Schedule | None
    ) -> bool:
        for key, expected in rule.when.items():
            if key == "source":
                if event.source.value != expected:
                    return False
            elif key == "event_type":
                if event.event_type != expected:
                    return False
            elif key == "threat_level_gte":
                if event.threat_level is None or event.threat_level < expected:
                    return False
            elif key == "min_confidence":
                if event.confidence is None or event.confidence < expected:
                    return False
            elif key == "min_risk_score":
                if float(event.payload.get("risk_score", 0.0)) < expected:
                    return False
            elif key == "watchlist_match":
                if bool(context.get("watchlist_match", False)) != bool(expected):
                    return False
            elif key == "unauthorized_fleet_plate":
                if bool(context.get("unauthorized_fleet_plate", False)) != bool(expected):
                    return False
            elif key == "zone":
                wanted = {expected} if isinstance(expected, str) else set(expected)
                if wanted.isdisjoint(event.zones):
                    return False
            elif key == "after_hours_camera":
                if bool(context.get("after_hours_camera", True)) != bool(expected):
                    return False
            elif key in ("in_schedule", "outside_schedule"):
                schedule = site_hours if expected == SITE_SCHEDULE else self._schedules[expected]
                if schedule is None:
                    # Horario de operación aún sin configurar: la regla no dispara (mejor que
                    # alertar a toda hora por algo que el cliente todavía no definió).
                    return False
                if schedule.is_open(now) != (key == "in_schedule"):
                    return False
            elif key == "recent_event":
                if not self._recent_match(expected, event.camera, now.timestamp()):
                    return False
        return True

    @property
    def rules(self) -> list[Rule]:
        return list(self._rules)

    def _in_cooldown(self, rule: Rule, camera: str) -> bool:
        key = (camera, rule.name)
        last = self._last_triggered.get(key)
        if last is None:
            return False
        return (time.monotonic() - last) < rule.cooldown_seconds

    def evaluate(
        self,
        event: UnifiedEvent,
        context: dict | None = None,
        now: datetime | None = None,
        disabled: frozenset[str] = frozenset(),
        site_hours: Schedule | None = None,
    ) -> Rule | None:
        context = context or {}
        # Los horarios se comparan contra "ahora", no contra event.started_at: un
        # objeto que entró antes del cierre y sigue ahí después debe alertar.
        now = now or datetime.now(timezone.utc)
        result = None
        for rule in self._rules:
            if not self._matches(rule, event, context, now, site_hours):
                continue
            if rule.name in disabled:
                # Una regla desactivada sigue "capturando" el evento (sin alertar): si no,
                # desactivar "amenaza crítica" lo degradaría a "sospechosa" en vez de callarlo.
                break
            if not self._in_cooldown(rule, event.camera):
                self._last_triggered[(event.camera, rule.name)] = time.monotonic()
                result = rule
                break
        self._remember(event, now.timestamp())
        return result

    def _remember(self, event: UnifiedEvent, now_ts: float) -> None:
        """Todo evento evaluado queda como "reciente" (alerte o no): un grito que no generó alerta puede
        corroborar una pelea segundos después. Solo se guarda lo que alguna regla puede llegar a consultar."""
        if self._recent_window <= 0:
            return
        self._recent.append((now_ts, event.camera, event.source.value, event.event_type))
        while self._recent and now_ts - self._recent[0][0] > self._recent_window:
            self._recent.popleft()
