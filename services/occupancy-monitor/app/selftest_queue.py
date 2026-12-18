"""Self-test de colas/tiempos de espera y del aforo de occupancy-monitor, sin Frigate ni
Postgres (mensajes sintéticos + SQLite). Corre desde services/occupancy-monitor con:
    PYTHONPATH=../common python -m app.selftest_queue
"""

from __future__ import annotations

import json
import tempfile
from datetime import timezone
from pathlib import Path

from sqlalchemy import select, text
from vigilancia_common import OccupancyAlert, QueueAlert

from . import db
from .config import Settings
from .main import OccupancyMonitor
from .queue_monitor import QueueMonitor
from .queue_tracker import QueueTracker

ZONE = "caja_1"


def ev(kind: str, event_id: str, zones: list[str], t: float, label: str = "person") -> dict:
    after = {"id": event_id, "label": label, "current_zones": zones, "frame_time": t}
    if kind == "end":
        after["end_time"] = t
    return {"type": kind, "before": {}, "after": after}


class FakeMqtt:
    def __init__(self):
        self.sent = []

    def publish(self, topic, payload, qos=0):
        self.sent.append((topic, json.loads(payload), qos))


def send(monitor: QueueMonitor, payload: dict) -> None:
    monitor.handle_message("frigate/events", json.dumps(payload).encode())


def fresh_db() -> Path:
    path = Path(tempfile.mkdtemp()) / "test.db"
    db.init_engine(f"sqlite:///{path}")
    db.Base.metadata.create_all(db._engine)
    return path


# ------------------------------------------------------------------ rastreador


def test_tracker_waits() -> None:
    t = QueueTracker({ZONE})
    for i, t_in in enumerate((100, 130, 160)):
        t.on_event(ev("new", f"p{i}", [ZONE], t_in))
    s = t.snapshot(ZONE, 200)
    assert (s.length, s.oldest_wait_seconds, s.avg_wait_seconds, s.served_recent) == (3, 100, None, 0), s

    t.on_event(ev("update", "p0", [], 210))  # p0 salió de la zona: pasó a ser atendido
    s = t.snapshot(ZONE, 215)
    assert (s.length, s.oldest_wait_seconds, s.avg_wait_seconds, s.served_recent) == (2, 85, 110, 1), s

    t.on_event(ev("end", "p1", [], 250))  # su evento terminó
    s = t.snapshot(ZONE, 260)
    assert (s.length, s.avg_wait_seconds, s.served_recent) == (1, 115, 2), s  # (110 + 120) / 2

    t.on_event(ev("update", "p2", [ZONE], 300))  # un update en la misma zona NO reinicia su espera
    assert t.snapshot(ZONE, 320).oldest_wait_seconds == 160
    print("OK: largo, espera más larga, promedio y atendidos (salida por zona y por fin de evento)")


def test_tracker_seed_and_count_reconcile() -> None:
    # Sembrado desde Frigate: quien ya esperaba se cuenta con su inicio real, sin pisar eventos vivos.
    t = QueueTracker({ZONE})
    t.on_event(ev("new", "live", [ZONE], 950))
    assert t.seed(ZONE, {"old": 400.0, "live": 100.0}) == 1, "'live' ya llegó por MQTT: no se pisa"
    s = t.snapshot(ZONE, 1000)
    assert (s.length, s.oldest_wait_seconds) == (2, 600), s
    t.on_event(ev("end", "old", [], 1000))  # al terminar su evento se contabiliza como atendido
    assert t.snapshot(ZONE, 1000).served_recent == 1
    assert t.seed("otra", {"x": 1.0}) == 0

    # Frigate no respondió: el conteo (N>0) rellena con inicio = ahora; nunca inventa espera previa.
    t = QueueTracker({ZONE})
    t.on_zone_count(ZONE, 2, now=1000)
    s = t.snapshot(ZONE, 1030)
    assert (s.length, s.oldest_wait_seconds) == (2, 30), s
    t.on_zone_count(ZONE, 2, now=1040)  # solo el primer conteo concilia
    assert t.snapshot(ZONE, 1040).length == 2
    t.on_zone_count(ZONE, 1, now=1050)  # una sintética se suelta si el conteo baja
    assert t.snapshot(ZONE, 1050).length == 1
    t.on_zone_count(ZONE, 0, now=1060)
    assert t.snapshot(ZONE, 1060).length == 0

    # La API listó de más (objetos que ya salieron de la zona): se recorta al conteo, quitando las más viejas.
    t = QueueTracker({ZONE})
    t.seed(ZONE, {"a": 100.0, "b": 500.0, "c": 900.0})
    t.on_zone_count(ZONE, 1, now=1000)
    s = t.snapshot(ZONE, 1000)
    assert (s.length, s.oldest_wait_seconds) == (1, 100), s

    # Sembrado coincidente con el conteo: no se añade nada; un conteo mayor después no inventa gente.
    t = QueueTracker({ZONE})
    t.seed(ZONE, {"a": 900.0})
    t.on_zone_count(ZONE, 1, now=1000)
    t.on_zone_count(ZONE, 5, now=1010)
    assert t.snapshot(ZONE, 1010).length == 1
    print("OK: siembra desde Frigate, relleno por conteo, recorte y conciliación única")


class _SeedMonitor(QueueMonitor):
    def __init__(self, events=None, error=None, **kw):
        super().__init__(Settings(queue_zones=f"{ZONE}:3:10", **kw), clock=lambda: 1000.0)
        self._events, self._error = events or [], error

    def _fetch_in_progress(self, zone):
        if self._error:
            raise self._error
        return self._events


def test_monitor_seeds_from_frigate_and_fails_safe() -> None:
    fresh_db()
    good = {"id": "e1", "label": "person", "zones": [ZONE], "start_time": 700.0, "end_time": None}
    junk = [
        {"id": "e2", "label": "car", "zones": [ZONE], "start_time": 100.0, "end_time": None},
        {"id": "e3", "label": "person", "zones": ["otra"], "start_time": 100.0, "end_time": None},
        {"id": "e4", "label": "person", "zones": [ZONE], "start_time": 100.0, "end_time": 900.0},
        {"id": "e5", "label": "person", "zones": [ZONE]},
        {"id": "e6", "label": "person", "zones": [ZONE], "start_time": 2000.0, "end_time": None},  # futuro: se acota a now
    ]
    m = _SeedMonitor(events=[good] + junk)
    assert m.seed_from_frigate() is True
    snap = m._tracker.snapshot(ZONE, 1000.0)
    assert (snap.length, snap.oldest_wait_seconds) == (2, 300), snap

    m = _SeedMonitor(error=OSError("frigate caído"))
    assert m.seed_from_frigate() is False, "si Frigate no responde no revienta"
    assert m._tracker.snapshot(ZONE, 1000.0).length == 0
    m.handle_message(f"frigate/{ZONE}/person", b"2")  # el conteo MQTT cubre el hueco (reloj fijo = 1000)
    assert m._tracker.snapshot(ZONE, 1020.0).length == 2

    real = QueueMonitor(Settings(queue_zones=f"{ZONE}:3:10", frigate_api_url="http://127.0.0.1:9/api"))
    assert real.seed_from_frigate() is False, "conexión rechazada de verdad"
    print("OK: el monitor siembra solo personas en curso de la zona, acota el futuro y falla en seguro")


def test_tracker_ignores_what_is_not_a_queue() -> None:
    t = QueueTracker({ZONE})
    t.on_event(ev("new", "car1", [ZONE], 100, label="car"))  # otra clase
    t.on_event(ev("new", "p9", ["otra_zona"], 100))  # otra zona
    t.on_event(ev("new", "p8", [], 100))  # de paso, sin zona
    t.on_event({"type": "new", "after": {"label": "person", "current_zones": [ZONE], "frame_time": 100}})  # sin id
    t.on_event({"type": "new", "after": {"id": "x", "label": "person", "current_zones": [ZONE]}})  # sin tiempo
    t.on_event({})
    assert t.snapshot(ZONE, 200).length == 0
    print("OK: ignora otras clases, otras zonas, gente de paso y mensajes incompletos")


def test_tracker_reentry_offset_reset_window_and_cap() -> None:
    t = QueueTracker({ZONE})
    t.on_event(ev("new", "p", [ZONE], 0))
    t.on_event(ev("update", "p", [], 50))
    t.on_event(ev("update", "p", [ZONE], 80))  # vuelve a entrar: nueva espera
    s = t.snapshot(ZONE, 100)
    assert s.length == 1 and s.oldest_wait_seconds == 20 and s.avg_wait_seconds == 50 and s.served_recent == 1, s

    off = QueueTracker({ZONE}, loitering_offset_seconds=20)  # zona con loitering_time = 20 s
    off.on_event(ev("new", "p", [ZONE], 0))
    assert off.snapshot(ZONE, 30).oldest_wait_seconds == 50
    off.on_event(ev("end", "p", [], 100))
    assert off.snapshot(ZONE, 100).avg_wait_seconds == 120

    lost = QueueTracker({ZONE})  # un `end` que se perdió
    lost.on_event(ev("new", "ghost", [ZONE], 0))
    lost.on_zone_count(ZONE, 3)
    assert lost.snapshot(ZONE, 10).length == 1, "con conteo > 0 no se toca nada"
    lost.on_zone_count(ZONE, 0)
    s = lost.snapshot(ZONE, 10)
    assert s.length == 0 and s.served_recent == 0, "conteo 0: se olvida sin contarlo como espera terminada"

    win = QueueTracker({ZONE}, stats_window_seconds=1800)
    win.on_event(ev("new", "p", [ZONE], 0)), win.on_event(ev("end", "p", [], 100))
    assert win.snapshot(ZONE, 1900).served_recent == 1
    s = win.snapshot(ZONE, 1901)
    assert s.served_recent == 0 and s.avg_wait_seconds is None, "las esperas viejas salen de la ventana"

    cap = QueueTracker({ZONE}, max_wait_cap_seconds=3 * 3600)
    cap.on_event(ev("new", "old", [ZONE], 0))
    assert cap.snapshot(ZONE, 3 * 3600).length == 1 and cap.snapshot(ZONE, 3 * 3600 + 1).length == 0
    print("OK: reingreso, loitering_time, conteo 0, ventana de estadísticas y tope de 3 h")


# ------------------------------------------------------------------ monitor


def make_monitor(**overrides) -> tuple[QueueMonitor, FakeMqtt]:
    defaults = dict(queue_zones=f"{ZONE}:3:10", queue_length_sustain_seconds=30, queue_alert_cooldown_seconds=600,
                    queue_sample_seconds=60)
    monitor = QueueMonitor(Settings(**{**defaults, **overrides}))
    mq = FakeMqtt()
    monitor.attach(mq)
    return monitor, mq


def alerts(mq: FakeMqtt) -> list[QueueAlert]:
    assert all(topic == f"vigilancia/occupancy-monitor/{ZONE}/queue-alert" and qos == 1 for topic, _, qos in mq.sent)
    return [QueueAlert.model_validate(payload) for _, payload, _ in mq.sent]


def test_length_alert_sustain_cooldown_and_reset() -> None:
    fresh_db()
    m, mq = make_monitor(queue_zones=f"{ZONE}:3:0")  # sin límite de espera: se aísla el de largo
    for i in range(4):
        send(m, ev("new", f"p{i}", [ZONE], 1000 + i))
    m.tick(1010)  # 4 > 3: empieza a contar
    m.tick(1035)
    assert not mq.sent, "un pico de menos de 30 s no alerta"
    m.tick(1041)
    (a,) = alerts(mq)
    assert (a.kind, a.length, a.threshold, a.zone) == ("length", 4, 3, ZONE) and a.oldest_wait_seconds == 41
    m.tick(1100)
    assert len(mq.sent) == 1, "dentro del cooldown no repite"

    send(m, ev("update", "p0", [], 1110)), send(m, ev("update", "p1", [], 1110))
    m.tick(1120)  # baja a 2: se reinicia la cuenta
    send(m, ev("new", "p8", [ZONE], 1130)), send(m, ev("new", "p9", [ZONE], 1130))
    m.tick(1140)
    m.tick(1660)  # ya pasó el cooldown (600 s) y el largo lleva > 30 s sobre el máximo
    assert len(mq.sent) == 2, "pasado el cooldown vuelve a avisar"
    print("OK: alerta de largo (sostenida 30 s, cooldown, reinicio al bajar)")


def test_wait_alert() -> None:
    fresh_db()
    m, mq = make_monitor()
    send(m, ev("new", "p", [ZONE], 1000))
    m.tick(1599)
    assert not mq.sent
    m.tick(1600)  # 10 min exactos
    (a,) = alerts(mq)
    assert (a.kind, a.length, a.oldest_wait_seconds, a.threshold) == ("wait", 1, 600, 600), a
    m.tick(1700)
    assert len(mq.sent) == 1
    print("OK: alerta de espera a los 10 min y sin repetir en el cooldown")


def test_samples_are_persisted() -> None:
    fresh_db()
    m, mq = make_monitor()
    send(m, ev("new", "a", [ZONE], 1000)), send(m, ev("new", "b", [ZONE], 1000))
    send(m, ev("end", "b", [], 1090))
    m.tick(1100), m.tick(1130), m.tick(1160)  # solo la 1ª y la de +60 s
    session = db.get_session()
    try:
        rows = session.scalars(select(db.QueueStatsLog).order_by(db.QueueStatsLog.recorded_at)).all()
        assert [r.recorded_at.replace(tzinfo=timezone.utc).timestamp() for r in rows] == [1100.0, 1160.0], "una muestra cada 60 s"
        r = rows[0]
        assert (r.zone_name, r.length, r.oldest_wait_seconds, r.avg_wait_seconds, r.served_recent) == (ZONE, 1, 100, 90, 1)
        assert (r.max_length, r.max_wait_seconds) == (3, 600) and r.camera_id is not None
        assert session.scalar(select(db.Camera).where(db.Camera.frigate_name == ZONE)) is not None, "pseudo-cámara de la zona"
    finally:
        session.close()
    print("OK: guarda una muestra por minuto con largo, esperas, atendidos y umbrales")


def test_disabled_criteria_and_multiple_zones() -> None:
    fresh_db()
    s = Settings(queue_zones="a:8:10, b:0:5 ,c:0:0")
    assert [(z.zone, z.max_length, z.max_wait_seconds) for z in s.queue_zone_configs] == [("a", 8, 600), ("b", 0, 300), ("c", 0, 0)]

    m, mq = make_monitor(queue_zones="c:0:0")
    for i in range(50):
        m.handle_message("frigate/events", json.dumps(ev("new", f"p{i}", ["c"], 0)).encode())
    m.tick(10_000)
    assert mq.sent == [], "0 desactiva el criterio: ni largo ni espera alertan"
    session = db.get_session()
    try:
        row = session.scalars(select(db.QueueStatsLog)).one()
        assert row.length == 50 and row.max_length is None and row.max_wait_seconds is None
    finally:
        session.close()

    for bad in ("caja", "caja:x:5", "caja:5", "caja:-1:5", ":5:5", "caja:5:5:5"):
        try:
            Settings(queue_zones=bad).queue_zone_configs
        except ValueError as exc:
            assert "QUEUE_ZONES" in str(exc) and "zona:max_largo:max_espera_min" in str(exc), exc
        else:
            raise AssertionError(f"debía rechazar {bad!r}")
    print("OK: 0 desactiva un criterio (se sigue midiendo) y la configuración inválida falla con mensaje claro")


def test_topics_and_robustness() -> None:
    fresh_db()
    m, mq = make_monitor()
    assert m.topics_to_subscribe() == ["frigate/events", f"frigate/{ZONE}/person"], "conteo TOTAL, no .../active"
    assert QueueMonitor(Settings()).topics_to_subscribe() == [] and not QueueMonitor(Settings()).enabled

    m.handle_message("frigate/events", b"esto no es json")
    m.handle_message(f"frigate/{ZONE}/person", b"muchos")  # conteo no numérico
    m.handle_message("frigate/otra/cosa", b"5")
    send(m, ev("new", "p", [ZONE], 1000))
    m.tick(1010)
    m.handle_message(f"frigate/{ZONE}/person", b"0")  # nadie en la zona: se olvida al colgado
    m.tick(1100)
    session = db.get_session()
    try:
        assert [r.length for r in session.scalars(select(db.QueueStatsLog).order_by(db.QueueStatsLog.recorded_at))] == [1, 0]
    finally:
        session.close()

    with db._engine.begin() as conn:  # migración 007 sin aplicar: no debe tumbar el ciclo
        conn.execute(text("DROP TABLE queue_stats_log"))
    m.tick(1200)
    print("OK: payloads inválidos se ignoran, conteo 0 limpia la cola y sin la tabla el ciclo sigue vivo")


# ------------------------------------------------------------------ aforo existente


def test_capacity_topic_modes() -> None:
    fresh_db()
    for mode, good, ignored in (("all", "frigate/sala/person", "frigate/sala/person/active"),
                                ("active", "frigate/sala/person/active", "frigate/sala/person")):
        mon = OccupancyMonitor(Settings(occupancy_zones="sala:person:80", occupancy_count_topic=mode, occupancy_alert_cooldown_seconds=300))
        mq = FakeMqtt()
        mon.attach(mq)
        assert mon.topics_to_subscribe() == [good]
        mon.handle_message(ignored, b"99")
        assert mq.sent == [], f"en modo {mode} el otro tópico se ignora"
        mon.handle_message(good, b"85")
        mon.handle_message(good, b"90")  # dentro del cooldown
        assert len(mq.sent) == 1
        alert = OccupancyAlert.model_validate(mq.sent[0][1])
        assert (alert.zone, alert.count, alert.threshold) == ("sala", 85, 80)
    session = db.get_session()
    try:
        assert session.scalars(select(db.ZoneOccupancyLog)).all(), "el aforo sigue guardando su histórico"
    finally:
        session.close()
    print("OK: aforo lee el conteo total por defecto (o .../active si se pide) y conserva cooldown e histórico")


if __name__ == "__main__":
    test_tracker_waits()
    test_tracker_seed_and_count_reconcile()
    test_monitor_seeds_from_frigate_and_fails_safe()
    test_tracker_ignores_what_is_not_a_queue()
    test_tracker_reentry_offset_reset_window_and_cap()
    test_length_alert_sustain_cooldown_and_reset()
    test_wait_alert()
    test_samples_are_persisted()
    test_disabled_criteria_and_multiple_zones()
    test_topics_and_robustness()
    test_capacity_topic_modes()
    print("\nTodos los self-tests pasaron.")
