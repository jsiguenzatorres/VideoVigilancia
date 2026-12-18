"""Self-test del TamperAnalyzer con escenas sintéticas y tiempo simulado (sin video
real, sin esperar). Corre con:
    python services/camera-tamper-detector/app/selftest_analyzer.py

Cubre lo que NO debe alertar (personas, atardecer gradual, obstrucción breve, escena
plana de base) y cada tipo de sabotaje. Los umbrales son los de fábrica: contra una
cámara real hay que calibrarlos (ver README)."""

from __future__ import annotations

import cv2
import numpy as np

from analyzer import COVERED, DEFOCUSED, MOVED, NO_SIGNAL, TamperAnalyzer, TamperConfig


def make_scene(seed: int = 1, w: int = 640, h: int = 360) -> np.ndarray:
    rng = np.random.default_rng(seed)
    img = np.zeros((h, w, 3), np.uint8)
    img[:] = np.linspace(70, 150, w, dtype=np.uint8)[None, :, None]
    for _ in range(80):
        x, y = int(rng.integers(0, w - 60)), int(rng.integers(0, h - 60))
        ww, hh = int(rng.integers(10, 60)), int(rng.integers(10, 60))
        color = tuple(int(c) for c in rng.integers(20, 235, 3))
        cv2.rectangle(img, (x, y), (x + ww, y + hh), color, -1 if rng.random() < 0.5 else 2)
    for _ in range(50):
        p1 = (int(rng.integers(0, w)), int(rng.integers(0, h)))
        p2 = (int(rng.integers(0, w)), int(rng.integers(0, h)))
        cv2.line(img, p1, p2, tuple(int(c) for c in rng.integers(20, 235, 3)), 2)
    return img


RNG = np.random.default_rng(7)
SCENE = make_scene(1)


def shot(scene: np.ndarray = SCENE, brightness: float = 1.0, person_x: int | None = None, sigma: float = 2.0) -> np.ndarray:
    f = scene.astype(np.float32) * brightness
    if person_x is not None:
        f[120:220, person_x : person_x + 30] = 240
    f += RNG.normal(0, sigma, f.shape)
    return np.clip(f, 0, 255).astype(np.uint8)


def flat(value: int = 40, sigma: float = 1.5) -> np.ndarray:
    return np.clip(np.full(SCENE.shape, value, np.float32) + RNG.normal(0, sigma, SCENE.shape), 0, 255).astype(np.uint8)


def run(analyzer: TamperAnalyzer, frames, t0: float = 0.0):
    """frames: iterable de fotogramas, uno por segundo simulado. Devuelve [(t, StepResult)] con novedades."""
    events = []
    for i, frame in enumerate(frames):
        result = analyzer.analyze(frame, t0 + i)
        if result.alert or result.recovered or result.adopted:
            events.append((t0 + i, result))
    return events


def alerts(events):
    return [(t, r.alert.kind) for t, r in events if r.alert]


def warm(analyzer: TamperAnalyzer, seconds: int = 60) -> None:
    assert not run(analyzer, (shot(person_x=(i * 7) % 500) for i in range(seconds))), "el arranque no debe alertar"


def test_normal_life_never_alerts() -> None:
    a = TamperAnalyzer()
    events = run(a, (shot(person_x=(i * 5) % 550) for i in range(300)))
    assert not events, events
    print("OK: 5 min con una persona cruzando la escena: sin alertas")


def test_gradual_dimming_is_absorbed() -> None:
    a = TamperAnalyzer()
    events = run(a, (shot(brightness=1.0 - 0.6 * min(i, 300) / 300, person_x=(i * 5) % 550) for i in range(360)))
    assert not events, events
    print("OK: atardecer gradual (brillo 100% -> 40% en 5 min): sin alertas")


def test_covered() -> None:
    a = TamperAnalyzer()
    warm(a)
    events = run(a, [flat() for _ in range(40)] + [shot() for _ in range(30)], t0=60)
    got = alerts(events)
    assert len(got) == 1 and got[0][1] == COVERED, got
    assert 80 <= got[0][0] <= 82, f"debe alertar tras ~20 s de tapada, alertó en t={got[0][0]}"
    recovered = [r.recovered for _, r in events if r.recovered]
    assert recovered == [COVERED], recovered
    payload = next(r.alert for _, r in events if r.alert)
    assert payload.metrics["std"] < 12 and payload.metrics["sharpness"] < 0.2 * payload.metrics["baseline_sharpness"]
    print("OK: lente tapado -> 'covered' a los ~20 s, una sola vez, y avisa la recuperación")


def test_brief_obstruction_is_ignored() -> None:
    a = TamperAnalyzer()
    warm(a)
    events = run(a, [flat() for _ in range(15)] + [shot() for _ in range(60)], t0=60)
    assert not events, events
    print("OK: obstrucción de 15 s (alguien pasa pegado al lente): sin alerta")


def test_defocused() -> None:
    a = TamperAnalyzer()
    warm(a)
    blurred = cv2.GaussianBlur(SCENE, (0, 0), 10)
    events = run(a, [shot(blurred) for _ in range(60)], t0=60)
    got = alerts(events)
    assert len(got) == 1 and got[0][1] == DEFOCUSED, got
    assert 90 <= got[0][0] <= 92, got
    print("OK: lente desenfocado -> 'defocused' a los ~30 s")


def test_moved() -> None:
    for label, scene in (
        ("desplazada 60px/25px", np.roll(SCENE, (25, 60), axis=(0, 1))),
        ("apuntando a otra escena", make_scene(2)),
    ):
        a = TamperAnalyzer()
        warm(a)
        events = run(a, [shot(scene) for _ in range(80)], t0=60)
        got = alerts(events)
        assert len(got) == 1 and got[0][1] == MOVED, (label, got)
        assert 105 <= got[0][0] <= 107, (label, got)
    print("OK: cámara movida / redirigida -> 'moved' a los ~45 s (desplazada y a otra escena)")


def test_jitter_is_not_movement() -> None:
    a = TamperAnalyzer()
    warm(a)
    shifted = np.roll(SCENE, (1, 2), axis=(0, 1))  # vibración por viento: 2 px
    events = run(a, [shot(shifted) for _ in range(120)], t0=60)
    assert not events, events
    print("OK: vibración de 2 px no cuenta como movimiento")


def test_repeat_and_adopt() -> None:
    cfg = TamperConfig(repeat_seconds=100, moved_adopt_seconds=150)
    a = TamperAnalyzer(cfg)
    warm(a)
    other = make_scene(2)
    events = run(a, [shot(other) for _ in range(400)], t0=60)
    got = alerts(events)
    assert [k for _, k in got] == [MOVED, MOVED], got
    assert sum(r.adopted for _, r in events) == 1, "la escena nueva se adopta una sola vez"
    assert max(t for t, _ in got) < max(t for t, r in events if r.adopted), "no alerta después de adoptarla"
    print("OK: 'moved' se repite cada repeat_seconds y tras moved_adopt_seconds la escena nueva pasa a ser la normal")


def test_covered_never_adopted() -> None:
    a = TamperAnalyzer(TamperConfig(repeat_seconds=100, moved_adopt_seconds=150))
    warm(a)
    events = run(a, [flat() for _ in range(500)], t0=60)
    kinds = [k for _, k in alerts(events)]
    assert len(kinds) >= 4 and set(kinds) == {COVERED}, kinds
    assert not any(r.adopted for _, r in events)
    print("OK: 'covered' sigue alertando cada repeat_seconds y nunca se da por normal")


def test_scene_without_detail_is_not_watched() -> None:
    a = TamperAnalyzer()
    events = run(a, [flat(90, sigma=1.0) for _ in range(100)] + [flat(20, sigma=1.0) for _ in range(100)])
    assert not events, events
    print("OK: escena plana desde el inicio (nada que perder): sin alertas")


def test_no_signal() -> None:
    a = TamperAnalyzer()
    warm(a, 40)  # último fotograma bueno en t=39
    got, recovered = [], []
    for t in range(41, 130):
        r = a.step_no_signal(float(t), since=39.0)
        if r.alert:
            got.append((t, r.alert.kind, r.alert.metrics))
    assert len(got) == 1 and got[0][1] == NO_SIGNAL and got[0][2] == {}, got
    assert 99 <= got[0][0] <= 100, f"60 s desde el último fotograma bueno, alertó en t={got[0][0]}"
    back = a.analyze(shot(), 131.0)
    assert back.recovered == NO_SIGNAL and back.alert is None, back
    print("OK: sin señal -> 'no_signal' a los 60 s del último fotograma, y avisa al volver")


def _start_bad_then_normal_then_moved(bad_frames) -> list:
    """Arranca con `bad_frames` (45 s), vuelve a la normalidad 60 s y luego la cámara se mueve 80 s."""
    a = TamperAnalyzer()
    moved = np.roll(SCENE, (25, 60), axis=(0, 1))
    frames = list(bad_frames) + [shot(person_x=(i * 7) % 500) for i in range(60)] + [shot(moved) for _ in range(80)]
    return alerts(run(a, frames))


def test_start_covered_still_detects_movement() -> None:
    got = _start_bad_then_normal_then_moved([flat() for _ in range(45)])
    assert [k for _, k in got] == [MOVED], got  # sin falsas alertas al arrancar, y `moved` NO queda ciego
    assert 150 <= got[0][0] <= 152, got
    print("OK: arranque con el lente tapado -> la referencia espera a un fotograma válido y luego detecta 'moved'")


def test_start_defocused_still_detects_movement() -> None:
    blurred = cv2.GaussianBlur(SCENE, (0, 0), 10)
    got = _start_bad_then_normal_then_moved([shot(blurred) for _ in range(45)])
    assert [k for _, k in got] == [MOVED], got
    print("OK: arranque desenfocado -> no se toma como referencia y luego detecta 'moved'")


def test_bad_start_logs_wait_and_reference(caplog_handler=None) -> None:
    import logging

    records: list[logging.LogRecord] = []
    handler = logging.Handler()
    handler.emit = records.append  # type: ignore[method-assign]
    log = logging.getLogger("camera-tamper-detector")
    log.addHandler(handler)
    log.setLevel(logging.INFO)
    try:
        a = TamperAnalyzer(label="cam")
        run(a, [flat() for _ in range(5)] + [shot() for _ in range(3)])
    finally:
        log.removeHandler(handler)
    msgs = [r.getMessage() for r in records]
    assert sum("espero uno válido" in m for m in msgs) == 1, msgs  # una sola vez, no una por segundo
    assert sum("referencia fijada" in m for m in msgs) == 1, msgs
    print("OK: el arranque con fotograma malo deja en el log la espera y la referencia fijada")


def test_covered_and_defocused_work_during_warmup() -> None:
    # 10 fotogramas buenos (línea base provisional) y luego el lente se tapa: se alerta igual.
    a = TamperAnalyzer()
    got = alerts(run(a, [shot() for _ in range(10)] + [flat() for _ in range(40)]))
    assert [k for _, k in got] == [COVERED], got
    a = TamperAnalyzer()
    blurred = cv2.GaussianBlur(SCENE, (0, 0), 10)
    got = alerts(run(a, [shot() for _ in range(10)] + [shot(blurred) for _ in range(50)]))
    assert [k for _, k in got] == [DEFOCUSED], got
    print("OK: tapada/desenfocada se detectan aunque el calentamiento no haya terminado")


if __name__ == "__main__":
    test_normal_life_never_alerts()
    test_gradual_dimming_is_absorbed()
    test_covered()
    test_brief_obstruction_is_ignored()
    test_defocused()
    test_moved()
    test_jitter_is_not_movement()
    test_repeat_and_adopt()
    test_covered_never_adopted()
    test_scene_without_detail_is_not_watched()
    test_no_signal()
    test_start_covered_still_detects_movement()
    test_start_defocused_still_detects_movement()
    test_bad_start_logs_wait_and_reference()
    test_covered_and_defocused_work_during_warmup()
    print("\nTodos los self-tests pasaron.")
