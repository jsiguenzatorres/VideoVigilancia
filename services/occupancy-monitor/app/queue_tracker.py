"""Cola y tiempo de espera por zona, a partir de `frigate/events`.

Frigate ya rastrea a cada persona con un id estable y dice en qué zonas está
(`current_zones`); no hace falta un tracker propio. Una persona empieza a esperar cuando
aparece en la zona de cola y deja de esperar cuando sale de ella (pasó a ser atendida) o su
evento termina. Lógica pura (recibe el tiempo): ver selftest_queue.py.

Limitaciones que conviene conocer:
  - Frigate solo publica un `update` cuando algo cambia (zona, mejor snapshot): una persona
    quieta en la fila casi no emite mensajes, así que NO se puede descartar a alguien por
    "llevar rato sin actualizarse". Si se pierde un `end`, esa persona sigue contando hasta
    que el conteo de la zona baja a 0 (`on_zone_count`) o supera `max_wait_cap_seconds`.
  - La espera se mide desde que Frigate mete a la persona en la zona. Si la zona usa
    `loitering_time` (recomendado, para no contar a quien solo pasa), esos segundos previos no
    se ven: súmalos con `loitering_offset_seconds`.
  - Si el servicio se reinicia, quien ya estaba en la fila empieza a contar desde ese momento."""

from __future__ import annotations

import threading
from collections import deque
from dataclasses import dataclass


@dataclass(frozen=True)
class QueueSnapshot:
    length: int  # personas esperando ahora
    oldest_wait_seconds: int  # la espera más larga en curso (0 si nadie espera)
    avg_wait_seconds: int | None  # promedio de las esperas terminadas en la ventana (None si no hubo)
    served_recent: int  # personas que terminaron de esperar dentro de la ventana


class QueueTracker:
    def __init__(
        self,
        zones: set[str],
        object_label: str = "person",
        loitering_offset_seconds: float = 0.0,
        stats_window_seconds: float = 1800.0,
        max_wait_cap_seconds: float = 3 * 3600.0,
    ):
        self._zones = set(zones)
        self._label = object_label
        self._offset = loitering_offset_seconds
        self._window = stats_window_seconds
        self._cap = max_wait_cap_seconds
        self._waiting: dict[str, dict[str, float]] = {z: {} for z in self._zones}
        self._done: dict[str, deque[tuple[float, float]]] = {z: deque() for z in self._zones}  # (terminó, duración)
        self._lock = threading.Lock()

    def on_event(self, payload: dict) -> None:
        """Mensaje de `frigate/events` ({"type": new|update|end, "after": {...}})."""
        after = payload.get("after") or {}
        event_id = after.get("id")
        if event_id is None or after.get("label") != self._label:
            return
        moment = after.get("frame_time")
        if payload.get("type") == "end":
            moment = after.get("end_time") or moment
        if moment is None:
            return
        in_zones = set(after.get("current_zones") or []) if payload.get("type") != "end" else set()

        with self._lock:
            for zone in self._zones:
                waiting = self._waiting[zone]
                if zone in in_zones:
                    waiting.setdefault(event_id, moment)
                elif event_id in waiting:
                    self._finish(zone, event_id, moment)

    def on_zone_count(self, zone: str, count: int) -> None:
        """Conteo total de la zona (`frigate/<zona>/<objeto>`). En 0 nadie espera: se olvida a quien
        se hubiera quedado colgado por un `end` perdido (sin contarlo como espera terminada)."""
        if count == 0 and zone in self._zones:
            with self._lock:
                self._waiting[zone].clear()

    def snapshot(self, zone: str, now: float) -> QueueSnapshot:
        with self._lock:
            waiting = self._waiting[zone]
            for event_id in [e for e, t_in in waiting.items() if now - t_in > self._cap]:
                del waiting[event_id]
            done = self._done[zone]
            while done and now - done[0][0] > self._window:
                done.popleft()

            oldest = max((now - t_in + self._offset for t_in in waiting.values()), default=0.0)
            avg = round(sum(d for _, d in done) / len(done)) if done else None
            return QueueSnapshot(len(waiting), round(max(oldest, 0.0)), avg, len(done))

    def _finish(self, zone: str, event_id: str, moment: float) -> None:
        t_in = self._waiting[zone].pop(event_id)
        self._done[zone].append((moment, max(0.0, moment - t_in) + self._offset))
