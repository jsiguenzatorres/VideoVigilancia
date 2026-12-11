"""Self-test del análisis de comportamiento con secuencias sintéticas de cajas (8 fps, con temblor de
detector del 2 % y del 6 % de la altura). Fija también los límites conocidos: bailar en el lugar SÍ
alerta (falso positivo aceptado) y una pelea "suave" NO (falso negativo aceptado).
Corre desde services/behavior-detector con:
    python -m app.selftest_analysis
"""

from __future__ import annotations

from . import scenarios as sc
from .analysis import CLOSE_PAIR, FIGHT, PERSON_DOWN, BehaviorAnalyzer, BehaviorConfig, PersonTracker

NOISES = (0.02, 0.06)


def run(fn, seconds: float, sigma: float = 0.02, seed: int = 0, **analyzer_kw):
    analyzer = BehaviorAnalyzer(**{"person_down": False, **analyzer_kw})
    events = []
    for t, boxes in sc.sequence(fn, seconds, sigma=sigma, seed=seed):
        events += [(t, e) for e in analyzer.update(boxes, t)]
    return events


def kinds(events) -> list[str]:
    return [e.kind for _, e in events]


def test_normal_scenes_do_not_alert() -> None:
    scenes = {"conversación con gestos": sc.conversation, "abrazo": sc.hug, "caminan de perfil": sc.walking_side,
              "caminan hacia la cámara": sc.walking_towards, "sentados en una banca": sc.bench}
    for sigma in NOISES:
        for name, fn in scenes.items():
            for seed in range(3):
                assert run(fn, 60, sigma, seed) == [], (name, sigma, seed)
    print("OK: conversación, abrazo, caminar (de perfil y de frente) y banca: 0 alertas en 60 s, con 2 % y 6 % de ruido")


def test_fight_alerts_once_then_cooldown() -> None:
    for sigma in NOISES:
        for seed in range(3):
            events = run(sc.Brawl(), 20, sigma, seed)
            assert kinds(events) == [FIGHT], (sigma, seed, events)
            t, e = events[0]
            assert t <= 5.0, f"debe confirmarse en pocos segundos, fue a los {t:.1f} s"
            assert e.people == 2 and e.metrics["agitation"] >= 0.55 and e.metrics["pair_speed"] <= 0.5, e
    long = run(sc.Brawl(), 250, 0.02, 1)
    times = [t for t, e in long if e.kind == FIGHT]
    assert len(times) == 3 and all(b - a >= 120 for a, b in zip(times, times[1:])), f"cooldown de 120 s: {times}"
    print("OK: pelea -> una alerta en <= 5 s (con 2 % y 6 % de ruido) y respeta el cooldown de 120 s")


def test_fight_lookalikes() -> None:
    assert run(sc.Brawl(drift=1.2), 30) == [], "persecución o forcejeo en movimiento: el par se desplaza"
    assert run(sc.far_apart(sc.Brawl()), 30) == [], "dos personas agitadas pero lejos una de la otra"
    assert run(sc.alone(sc.Brawl()), 30) == [], "una sola persona agitada"
    assert kinds(run(sc.dancing, 30)) == [FIGHT], "LÍMITE CONOCIDO: bailar en pareja en el lugar sí alerta"
    assert run(sc.Brawl(0.5), 30, 0.02) == [], "LÍMITE CONOCIDO: una pelea 'suave' no alcanza el umbral"
    print("OK: persecución, personas lejanas o sola: sin alerta | límites fijados: bailar SÍ alerta, pelea suave NO")


def test_group_size_is_reported() -> None:
    brawl = sc.Brawl()

    def with_bystander(t, rng):
        a, b = brawl(t, rng)
        return [a, b, (b[2] + 10, b[1], b[2] + 10 + sc.W, b[3])]  # tercera persona pegada al par

    events = run(with_bystander, 20)
    assert events and events[0][1].kind == FIGHT and events[0][1].people == 3, events
    print("OK: informa cuántas personas hay junto al par (útil para 'alguien rodeado')")


def test_person_down() -> None:
    events = run(sc.falls_at(5), 60, person_down=True, fight=False)
    assert kinds(events) == [PERSON_DOWN], events
    t, e = events[0]
    assert 24 <= t <= 27 and e.duration_seconds >= 20, (t, e)

    assert run(sc.falls_at(5, stands_at=15), 60, person_down=True, fight=False) == [], "10 s en el suelo no basta"

    def falls_twice(t, rng):
        return sc.falls_at(5, stands_at=40)(t, rng) if t < 50 else sc.falls_at(50)(t, rng)

    assert kinds(run(falls_twice, 100, person_down=True, fight=False)) == [PERSON_DOWN, PERSON_DOWN], "se rearma al pararse"
    assert run(sc.falls_at(5), 60, person_down=False, fight=False) == [], "desactivado, no avisa"
    print("OK: persona en el suelo a los ~20 s, una vez; 10 s no basta; se rearma al levantarse")


def test_close_pair() -> None:
    assert run(sc.bench, 60) == [], "desactivado por defecto (solo en las cámaras de cajero)"
    events = run(sc.bench, 70, close_pair=True, fight=False)
    assert kinds(events) == [CLOSE_PAIR] and 29 <= events[0][0] <= 31, events

    def apart_then_back(t, rng):
        a, b = sc.bench(t, rng)
        return [a, b] if not 35 <= t < 40 else [a, (b[0] + 300, b[1], b[2] + 300, b[3])]

    assert kinds(run(apart_then_back, 80, close_pair=True, fight=False)) == [CLOSE_PAIR, CLOSE_PAIR], "se rearma al separarse"
    print("OK: dos personas juntas 30 s -> un aviso (solo si se activa) y se rearma al separarse")


def test_tracker_and_filters() -> None:
    tr = PersonTracker(timeout_seconds=1.5)
    (a,) = tr.update([(100, 100, 150, 240)], 0.0)
    (b,) = tr.update([(106, 102, 156, 242)], 0.125)
    assert a.track_id == b.track_id, "un movimiento pequeño conserva la identidad"
    ids = {t.track_id for t in tr.update([(106, 102, 156, 242), (400, 100, 450, 240)], 0.25)}
    assert len(ids) == 2 and a.track_id in ids
    tr.update([], 3.0)
    assert tr.update([(106, 102, 156, 242)], 3.1)[0].track_id not in ids, "tras el timeout es una persona nueva"

    small = BehaviorAnalyzer(BehaviorConfig(min_box_height=40), person_down=True)
    for i in range(400):
        assert small.update([(10, 10, 60, 30)], i / 8) == [], "cajas de < 40 px de alto se ignoran"
    print("OK: el rastreador conserva identidades y las personas lejanas (cajas chicas) se ignoran")


if __name__ == "__main__":
    test_normal_scenes_do_not_alert()
    test_fight_alerts_once_then_cooldown()
    test_fight_lookalikes()
    test_group_size_is_reported()
    test_person_down()
    test_close_pair()
    test_tracker_and_filters()
    print("\nTodos los self-tests pasaron.")
