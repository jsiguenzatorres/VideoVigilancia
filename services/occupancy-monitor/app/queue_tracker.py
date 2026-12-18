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
  - Si el servicio se reinicia, Frigate no vuelve a publicar el evento de quien ya estaba quieto en la
    fila. Para no perderlo, al arrancar se siembra `_waiting` (ver `seed` y `on_zone_count`):
      1. `seed`: eventos en curso que devuelve la API de Frigate; su `start_time` es el inicio asumido
         (aproximado: es cuando Frigate empezó a seguir al objeto, puede ser unos segundos antes de que
         entrara a la zona, así que la espera sembrada es una cota superior ligera).
      2. `on_zone_count`: si la API no respondió o no vio a nadie y el conteo `frigate/<zona>/<objeto>`
         dice N > 0, se rellenan N entradas "sintéticas" con inicio = el instante de ese primer conteo
         (la espera previa es desconocida y se asume 0: nunca se inventa una espera larga).
    Las entradas sintéticas se descartan en cuanto el conteo baja por debajo de lo que se rastrea."""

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
        # Zonas aún sin conciliar con su primer mensaje de conteo tras el arranque.
        self._unreconciled: set[str] = set(self._zones)
        self._synthetic: dict[str, set[str]] = {z: set() for z in self._zones}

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

    def seed(self, zone: str, entries: dict[str, float]) -> int:
        """Siembra con lo que ya había en la zona al arrancar ({id de evento: inicio}). No pisa lo que ya
        llegó por `frigate/events` (eso es más fresco). Devuelve cuántos agregó."""
        if zone not in self._zones:
            return 0
        added = 0
        with self._lock:
            waiting = self._waiting[zone]
            for event_id, start in entries.items():
                if event_id not in waiting:
                    waiting[event_id] = start
                    added += 1
        return added

    def on_zone_count(self, zone: str, count: int, now: float | None = None) -> None:
        """Conteo total de la zona (`frigate/<zona>/<objeto>`). En 0 nadie espera: se olvida a quien
        se hubiera quedado colgado por un `end` perdido (sin contarlo como espera terminada).

        En el primer conteo tras arrancar (`now` conocido) se concilia con lo sembrado: si faltan
        personas se rellenan con inicio = `now`; si sobran (la API lista objetos que ya salieron de la
        zona) se descartan las de inicio más viejo: errar hacia "menos espera" no genera falsas alertas."""
        if zone not in self._zones:
            return
        with self._lock:
            waiting = self._waiting[zone]
            if count == 0:
                waiting.clear()
                self._synthetic[zone].clear()
                self._unreconciled.discard(zone)
                return
            synthetic = self._synthetic[zone]
            synthetic.intersection_update(waiting)
            if zone in self._unreconciled and now is not None:
                self._unreconciled.discard(zone)
                if len(waiting) > count:  # la API listó objetos que ya no están en la zona
                    for event_id in sorted(waiting, key=waiting.get)[: len(waiting) - count]:
                        del waiting[event_id]
                        synthetic.discard(event_id)
                for i in range(count - len(waiting)):  # personas que nadie nos describió
                    event_id = f"~inicio-{zone}-{i}"
                    waiting[event_id] = now
                    synthetic.add(event_id)
            elif len(waiting) > count and synthetic:  # una sintética ya salió: se suelta, no bloquea
                for event_id in sorted(synthetic, key=waiting.get)[: len(waiting) - count]:
                    del waiting[event_id]
                    synthetic.discard(event_id)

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
