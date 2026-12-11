"""Comportamiento a partir de las cajas de persona del detector, fotograma a fotograma (~8 fps).

Se trabaja con cajas y no con píxeles a propósito: a pocos fps un golpe "salta" entre dos fotogramas
y el flujo óptico no lo sigue (se midió: una pelea sintética salía tan quieta como caminar), mientras
que el detector ubica a cada persona en cada fotograma de forma independiente. Todas las medidas van en
alturas de persona por segundo, así que no dependen de la distancia a la cámara.

  - PELEA probable: dos personas juntas, que se quedan más o menos en el mismo lugar, con sus cajas
    cambiando de forma y posición una respecto de la otra de manera sostenida (embestidas, empujones,
    brazos que se extienden). Caminar juntas no cuenta: el par se desplaza. Un abrazo o una conversación
    no cuentan: las cajas casi no cambian. Bailar o jugar a pelear en el lugar SÍ lo produce: por eso el
    aviso pide verificación humana.
  - PERSONA EN EL SUELO: caja mucho más ancha que alta durante `down_seconds`.
  - DOS PERSONAS JUNTAS sostenido (cajero): juntas durante `close_pair_seconds`.

Lógica pura (recibe cajas y tiempo): ver selftest_analysis.py."""

from __future__ import annotations

import itertools
import math
from collections import deque
from dataclasses import dataclass, field
from statistics import median

Bbox = tuple[int, int, int, int]

FIGHT = "fight"
PERSON_DOWN = "person_down"
CLOSE_PAIR = "close_pair"


@dataclass(frozen=True)
class BehaviorConfig:
    min_box_height: int = 40  # px: personas más chicas (lejanas) se ignoran
    track_timeout_seconds: float = 1.5
    # Los cambios se miden contra la observación de hace ~lag_seconds, no contra el fotograma anterior: el
    # movimiento real se acumula en ese intervalo y el temblor del detector no (a 8 fps, fotograma a
    # fotograma, un temblor del 4 % de la altura ya igualaba a una pelea).
    lag_seconds: float = 0.5
    lag_tolerance_seconds: float = 0.2
    proximity: float = 0.5  # hueco entre cajas <= proximity * altura media -> "juntas"

    fight_window_seconds: float = 3.0
    fight_min_samples: int = 16  # ~2 s de evidencia a 8 fps
    fight_agitation: float = 0.55  # mediana, alturas/s (ver README: margen medido frente al temblor del detector)
    fight_max_pair_speed: float = 0.5  # mediana, alturas/s: el par debe quedarse en el lugar
    fight_cooldown_seconds: float = 120.0

    down_ratio: float = 1.3  # ancho / alto
    down_seconds: float = 20.0
    down_rearm_seconds: float = 5.0  # de pie tanto tiempo -> puede volver a avisar

    close_pair_seconds: float = 30.0


@dataclass(frozen=True)
class BehaviorEvent:
    kind: str
    people: int  # personas involucradas (en una pelea, las que están junto al par)
    duration_seconds: float
    bbox: Bbox  # región del evento
    metrics: dict[str, float] = field(default_factory=dict)


@dataclass
class Track:
    track_id: int
    box: Bbox
    last_seen: float
    history: deque = field(default_factory=lambda: deque(maxlen=24))  # (t, box)
    lying_since: float | None = None
    standing_since: float | None = None
    down_alerted: bool = False


def height(box: Bbox) -> float:
    return max(1.0, box[3] - box[1])


def center(box: Bbox) -> tuple[float, float]:
    return (box[0] + box[2]) / 2, (box[1] + box[3]) / 2


def iou(a: Bbox, b: Bbox) -> float:
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def gap(a: Bbox, b: Bbox) -> float:
    """Distancia entre los bordes de dos cajas (0 si se tocan o solapan), en alturas de persona."""
    dx = max(0, max(a[0], b[0]) - min(a[2], b[2]))
    dy = max(0, max(a[1], b[1]) - min(a[3], b[3]))
    return math.hypot(dx, dy) / ((height(a) + height(b)) / 2)


def union_box(boxes: list[Bbox]) -> Bbox:
    return min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)


class PersonTracker:
    """Emparejamiento voraz por IoU y, si no, por cercanía del centro (a ~8 fps una persona se mueve
    poco entre fotogramas). Suficiente para medir; no pretende mantener identidades en multitudes."""

    def __init__(self, timeout_seconds: float):
        self._timeout = timeout_seconds
        self._tracks: dict[int, Track] = {}
        self._ids = itertools.count(1)

    def update(self, boxes: list[Bbox], now: float) -> list[Track]:
        free = set(self._tracks)
        pairs = sorted(
            ((iou(self._tracks[t].box, b), t, i) for t in free for i, b in enumerate(boxes)), reverse=True
        )
        assigned: dict[int, int] = {}
        for score, t, i in pairs:
            if score < 0.2:
                break
            if t in free and i not in assigned.values():
                assigned[t] = i
                free.discard(t)
        for i, b in enumerate(boxes):
            if i in assigned.values():
                continue
            cx, cy = center(b)
            best, best_d = None, 0.6
            for t in free:
                tx, ty = center(self._tracks[t].box)
                d = math.hypot(cx - tx, cy - ty) / height(b)
                if d < best_d:
                    best, best_d = t, d
            if best is not None:
                assigned[best] = i
                free.discard(best)
            else:
                t = next(self._ids)
                self._tracks[t] = Track(t, b, now)
                assigned[t] = i

        seen = []
        for t, i in assigned.items():
            track = self._tracks[t]
            track.box, track.last_seen = boxes[i], now
            track.history.append((now, boxes[i]))
            seen.append(track)
        for t in [t for t, tr in self._tracks.items() if now - tr.last_seen > self._timeout]:
            del self._tracks[t]
        return seen


def box_at(track: Track, when: float, tolerance: float) -> Bbox | None:
    """La observación de la persona más cercana al instante `when` (si hay una a menos de `tolerance`)."""
    best = min(track.history, key=lambda tb: abs(tb[0] - when), default=None)
    return best[1] if best is not None and abs(best[0] - when) <= tolerance else None


def pair_change(a0: Bbox, a1: Bbox, b0: Bbox, b1: Bbox, lag: float) -> tuple[float, float]:
    """(agitación, velocidad del par) en alturas/s entre dos instantes separados `lag` segundos.

    Agitación: cuánto cambió la posición de una persona respecto de la otra más cuánto cambió la forma
    de cada caja (brazos que se extienden, agacharse). Velocidad del par: cuánto se desplazó el punto
    medio entre las dos (caminar o perseguirse)."""
    h = (height(a0) + height(a1) + height(b0) + height(b1)) / 4
    (ax0, ay0), (ax1, ay1), (bx0, by0), (bx1, by1) = center(a0), center(a1), center(b0), center(b1)
    rel = math.hypot((ax1 - bx1) - (ax0 - bx0), (ay1 - by1) - (ay0 - by0))
    shape = sum(
        math.hypot((p1[2] - p1[0]) - (p0[2] - p0[0]), height(p1) - height(p0)) for p0, p1 in ((a0, a1), (b0, b1))
    ) / 2
    pair = math.hypot((ax1 + bx1) / 2 - (ax0 + bx0) / 2, (ay1 + by1) / 2 - (ay0 + by0) / 2)
    return math.hypot(rel, shape) / (h * lag), pair / (h * lag)


class BehaviorAnalyzer:
    def __init__(self, config: BehaviorConfig | None = None, fight: bool = True, person_down: bool = True,
                 close_pair: bool = False):
        self._cfg = config or BehaviorConfig()
        self._enabled = {FIGHT: fight, PERSON_DOWN: person_down, CLOSE_PAIR: close_pair}
        self._tracker = PersonTracker(self._cfg.track_timeout_seconds)
        self._pair_samples: dict[tuple[int, int], deque] = {}
        self._close_since: dict[tuple[int, int], float] = {}
        self._close_alerted: set[tuple[int, int]] = set()
        self._last_fight: float | None = None
        self.last_pair_metrics: dict[str, float] = {}

    def update(self, boxes: list[Bbox], now: float) -> list[BehaviorEvent]:
        """Cajas de persona del fotograma actual (x1, y1, x2, y2). Devuelve los eventos confirmados."""
        boxes = [b for b in boxes if b[3] - b[1] >= self._cfg.min_box_height]
        tracks = self._tracker.update(boxes, now)
        events: list[BehaviorEvent] = []
        if self._enabled[PERSON_DOWN]:
            events += self._person_down(tracks, now)
        if self._enabled[FIGHT] or self._enabled[CLOSE_PAIR]:
            events += self._pairs(tracks, now)
        return events

    # ------------------------------------------------------------------ persona en el suelo

    def _person_down(self, tracks: list[Track], now: float) -> list[BehaviorEvent]:
        cfg = self._cfg
        events = []
        for tr in tracks:
            recent = [b for _, b in tr.history][-5:]
            lying = median((b[2] - b[0]) / height(b) for b in recent) >= cfg.down_ratio
            if lying:
                tr.standing_since = None
                if tr.lying_since is None:
                    tr.lying_since = now
                elif not tr.down_alerted and now - tr.lying_since >= cfg.down_seconds:
                    tr.down_alerted = True
                    events.append(BehaviorEvent(PERSON_DOWN, 1, now - tr.lying_since, tr.box,
                                                {"width_height_ratio": round((tr.box[2] - tr.box[0]) / height(tr.box), 3)}))
            else:
                tr.lying_since = None
                if tr.standing_since is None:
                    tr.standing_since = now
                if tr.down_alerted and now - tr.standing_since >= cfg.down_rearm_seconds:
                    tr.down_alerted = False
        return events

    # ------------------------------------------------------------------ pares: pelea y juntas

    def _pairs(self, tracks: list[Track], now: float) -> list[BehaviorEvent]:
        cfg = self._cfg
        events = []
        live_pairs = set()
        for a, b in itertools.combinations(sorted(tracks, key=lambda t: t.track_id), 2):
            if gap(a.box, b.box) > cfg.proximity:
                continue
            key = (a.track_id, b.track_id)
            live_pairs.add(key)

            if self._enabled[CLOSE_PAIR]:
                since = self._close_since.setdefault(key, now)
                if key not in self._close_alerted and now - since >= cfg.close_pair_seconds:
                    self._close_alerted.add(key)
                    events.append(BehaviorEvent(CLOSE_PAIR, 2, now - since, union_box([a.box, b.box])))

            if self._enabled[FIGHT]:
                event = self._fight_sample(key, a, b, tracks, now)
                if event is not None:
                    events.append(event)

        for key in list(self._pair_samples):
            if key not in live_pairs:
                del self._pair_samples[key]
        for key in list(self._close_since):
            if key not in live_pairs:
                del self._close_since[key]
                self._close_alerted.discard(key)
        return events

    def _fight_sample(self, key, a: Track, b: Track, tracks: list[Track], now: float) -> BehaviorEvent | None:
        cfg = self._cfg
        samples = self._pair_samples.setdefault(key, deque())
        a0 = box_at(a, now - cfg.lag_seconds, cfg.lag_tolerance_seconds)
        b0 = box_at(b, now - cfg.lag_seconds, cfg.lag_tolerance_seconds)
        if a0 is not None and b0 is not None:
            samples.append((now, *pair_change(a0, a.box, b0, b.box, cfg.lag_seconds)))
        while samples and now - samples[0][0] > cfg.fight_window_seconds:
            samples.popleft()
        if len(samples) < cfg.fight_min_samples:
            return None

        med_agitation = median(s[1] for s in samples)
        med_speed = median(s[2] for s in samples)
        self.last_pair_metrics = {"agitation": round(med_agitation, 3), "pair_speed": round(med_speed, 3),
                                  "samples": float(len(samples))}
        if med_agitation < cfg.fight_agitation or med_speed > cfg.fight_max_pair_speed:
            return None
        if self._last_fight is not None and now - self._last_fight < cfg.fight_cooldown_seconds:
            return None

        self._last_fight = now
        involved = [t.box for t in tracks if gap(t.box, a.box) <= cfg.proximity or gap(t.box, b.box) <= cfg.proximity]
        samples.clear()
        return BehaviorEvent(FIGHT, len(involved), cfg.fight_window_seconds, union_box(involved),
                             dict(self.last_pair_metrics))
