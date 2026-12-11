"""Self-test del BagTracker — simula una secuencia de frames sin necesidad
de video real ni de un modelo ONNX. Corre con:
    python services/abandoned-object-detector/app/selftest_tracker.py
"""

from __future__ import annotations

from tracker import BagTracker, centroid, distance


def test_tracks_stationary_bag_without_person() -> None:
    tracker = BagTracker(match_distance_px=60, stationary_drift_px=40, track_timeout_seconds=30)

    t = 0.0
    bag_bbox = (100, 100, 150, 150)

    # 20 "frames" del mismo bulto, quieto, sin nadie cerca.
    for _ in range(20):
        tracks = tracker.update([("suitcase", bag_bbox)], now=t)
        t += 5.0  # cada frame separado 5s

    assert len(tracks) == 1, tracks
    track = tracks[0]
    assert tracker.is_stationary(track, stationary_seconds=60.0), "debería llevar 95s quieto, >= 60s"
    print("OK: bulto quieto por tiempo suficiente se marca como estacionario")


def test_moving_bag_never_counts_as_stationary() -> None:
    tracker = BagTracker(match_distance_px=200, stationary_drift_px=40, track_timeout_seconds=30)

    t = 0.0
    x = 100
    for _ in range(10):
        tracks = tracker.update([("backpack", (x, 100, x + 50, 150))], now=t)
        t += 5.0
        x += 30  # se mueve bastante entre frames -> nunca debe quedar "estacionario"

    track = tracks[0]
    assert not tracker.is_stationary(track, stationary_seconds=10.0), "un bulto que se mueve no debe marcarse estacionario"
    print("OK: bulto en movimiento nunca se marca como estacionario")


def test_track_expires_after_timeout() -> None:
    tracker = BagTracker(match_distance_px=60, stationary_drift_px=40, track_timeout_seconds=10)

    tracker.update([("handbag", (10, 10, 40, 40))], now=0.0)
    assert len(tracker.tracks) == 1

    # nadie ve el bulto por 15s (> track_timeout_seconds=10) -> el track se descarta
    tracks = tracker.update([], now=15.0)
    assert len(tracks) == 0, "el track debería expirar tras el timeout sin ser visto"
    print("OK: un track no visto por más del timeout se elimina")


def test_person_proximity_logic() -> None:
    bag_centroid = centroid((100, 100, 150, 150))
    person_close = centroid((120, 120, 160, 220))
    person_far = centroid((800, 800, 850, 900))

    assert distance(bag_centroid, person_close) <= 150, "una persona cerca debería contar como 'acompañado'"
    assert distance(bag_centroid, person_far) > 150, "una persona lejos NO debería contar como 'acompañado'"
    print("OK: el umbral de distancia persona-bulto distingue acompañado de abandonado")


if __name__ == "__main__":
    test_tracks_stationary_bag_without_person()
    test_moving_bag_never_counts_as_stationary()
    test_track_expires_after_timeout()
    test_person_proximity_logic()
    print("\nTodos los self-tests del tracker pasaron.")
