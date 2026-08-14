"""Motor de reglas simple, basado en YAML. Evalúa un UnifiedEvent (más un
contexto adicional calculado por el caller, ej. watchlist_match) contra la
lista de reglas en orden y devuelve la primera que matchea, respetando un
cooldown por (cámara, regla) para no generar alertas repetidas."""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path

import yaml

from vigilancia_common import UnifiedEvent


@dataclass
class Rule:
    name: str
    when: dict
    severity: str
    description: str
    cooldown_seconds: int = 60


class RuleEngine:
    def __init__(self, rules_path: str | Path):
        self._rules_path = Path(rules_path)
        self._rules: list[Rule] = []
        self._last_triggered: dict[tuple[str, str], float] = {}
        self.reload()

    def reload(self) -> None:
        data = yaml.safe_load(self._rules_path.read_text(encoding="utf-8")) or {}
        self._rules = [
            Rule(
                name=r["name"],
                when=r.get("when", {}),
                severity=r["severity"],
                description=r.get("description", r["name"]),
                cooldown_seconds=int(r.get("cooldown_seconds", 60)),
            )
            for r in data.get("rules", [])
        ]

    def _matches(self, rule: Rule, event: UnifiedEvent, context: dict) -> bool:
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
            else:
                # condición desconocida: se ignora en vez de fallar duro,
                # pero no se debería confiar en una regla mal escrita.
                continue
        return True

    def _in_cooldown(self, rule: Rule, camera: str) -> bool:
        key = (camera, rule.name)
        last = self._last_triggered.get(key)
        if last is None:
            return False
        return (time.monotonic() - last) < rule.cooldown_seconds

    def evaluate(self, event: UnifiedEvent, context: dict | None = None) -> Rule | None:
        context = context or {}
        for rule in self._rules:
            if self._matches(rule, event, context) and not self._in_cooldown(rule, event.camera):
                self._last_triggered[(event.camera, rule.name)] = time.monotonic()
                return rule
        return None
