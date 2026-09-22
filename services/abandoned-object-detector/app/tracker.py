"""Tracker simple por centroides para bultos (backpack/handbag/suitcase).

Se eligió deliberadamente NO usar un tracker sofisticado (ByteTrack/DeepSORT,
que es lo que usaría un detector de objetos en movimiento rápido): un bulto
abandonado por definición casi no se mueve entre frames, así que emparejar
por distancia euclidiana del centroide entre frames consecutivos (la técnica
clásica de "centroid tracking") es suficiente y mucho más simple de
verificar. Si en producción esto da falsos positivos por oclusiones
frecuentes, la primera mejora razonable sería subir `track_timeout_seconds`
antes de saltar a un tracker más pesado."""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field

Bbox = tuple[int, int, int, int]
Point = tuple[float, float]


def centroid(bbox: Bbox) -> Point:
    x1, y1, x2, y2 = bbox
    return ((x1 + x2) / 2, (y1 + y2) / 2)


def distance(a: Point, b: Point) -> float:
    return ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5


@dataclass
class BagTrack:
    track_id: int
    label: str
    bbox: Bbox
    first_centroid: Point
    first_seen: float
    last_seen: float
    alerted: bool = False


class BagTracker:
    def __init__(
        self,
        match_distance_px: float = 60.0,
        stationary_drift_px: float = 40.0,
        track_timeout_seconds: float = 30.0,
    ):
        self._tracks: dict[int, BagTrack] = {}
        self._next_id = itertools.count(1)
        self._match_distance_px = match_distance_px
        self._stationary_drift_px = stationary_drift_px
        self._track_timeout_seconds = track_timeout_seconds

    @property
    def tracks(self) -> list[BagTrack]:
        return list(self._tracks.values())

    def update(self, bag_detections: list[tuple[str, Bbox]], now: float) -> list[BagTrack]:
        """bag_detections: (label, bbox) del frame actual. Empareja cada
        detección con el track existente más cercano de la MISMA clase
        (dentro de match_distance_px); si no hay match, crea un track nuevo.
        Devuelve todos los tracks vivos tras esta actualización."""
        unmatched_track_ids = set(self._tracks.keys())

        for label, bbox in bag_detections:
            det_centroid = centroid(bbox)
            best_id: int | None = None
            best_dist = self._match_distance_px

            for track_id in unmatched_track_ids:
                track = self._tracks[track_id]
                if track.label != label:
                    continue
                dist = distance(det_centroid, centroid(track.bbox))
                if dist < best_dist:
                    best_id, best_dist = track_id, dist

            if best_id is not None:
                track = self._tracks[best_id]
                track.bbox = bbox
                track.last_seen = now
                unmatched_track_ids.discard(best_id)
            else:
                track_id = next(self._next_id)
                self._tracks[track_id] = BagTrack(
                    track_id=track_id,
                    label=label,
                    bbox=bbox,
                    first_centroid=det_centroid,
                    first_seen=now,
                    last_seen=now,
                )

        for track_id in list(self._tracks.keys()):
            if now - self._tracks[track_id].last_seen > self._track_timeout_seconds:
                del self._tracks[track_id]

        return self.tracks

    def is_stationary(self, track: BagTrack, stationary_seconds: float) -> bool:
        """True si el track lleva `stationary_seconds` sin desplazarse más de
        `stationary_drift_px` desde que se vio por primera vez. Si se movió
        más que eso, se resetea el reloj (se trata como "un bulto nuevo" en
        ese punto) — evita que un pequeño drift acumulado de mediciones lo
        cuente igual que llevar quieto todo ese tiempo."""
        current = centroid(track.bbox)
        if distance(current, track.first_centroid) > self._stationary_drift_px:
            track.first_centroid = current
            track.first_seen = track.last_seen
            return False
        return (track.last_seen - track.first_seen) >= stationary_seconds
