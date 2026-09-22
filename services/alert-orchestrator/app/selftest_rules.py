"""Self-test del motor de reglas (horarios, zonas, validación al cargar) y del
parseo de zonas de Frigate — sin MQTT ni Postgres. Corre desde
services/alert-orchestrator con:
    python -m app.selftest_rules
"""

from __future__ import annotations

import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from vigilancia_common import EventSource, UnifiedEvent, parse_schedule

from .mqtt_client import (
    parse_behavior,
    parse_camera_tamper,
    parse_face_cover,
    parse_fire_smoke,
    parse_frigate_event,
    parse_frigate_review,
    parse_manual_panic,
    parse_physical,
    parse_queue_alert,
)
from .rules.engine import RuleEngine

REAL_RULES = Path(__file__).parent / "rules" / "rules.yml"

SCHEDULES = """
schedules:
  horario_escolar:
    timezone: America/El_Salvador
    windows:
      - days: [mon, tue, wed, thu, fri]
        start: "06:30"
        end: "17:30"
    closed_dates: [2026-12-25, "2026-12-01/2027-01-15"]
  turno_noche:
    timezone: America/El_Salvador
    windows:
      - days: [fri]
        start: "22:00"
        end: "06:00"
"""


def engine_from(text: str) -> RuleEngine:
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "rules.yml"
        path.write_text(text, encoding="utf-8")
        return RuleEngine(path)


def utc(year: int, month: int, day: int, hour: int, minute: int = 0) -> datetime:
    """Hora local de El Salvador (UTC-6, sin horario de verano) -> UTC."""
    return datetime(year, month, day, hour, minute, tzinfo=timezone.utc) + timedelta(hours=6)


def person(zones: list[str], camera: str = "patio_cam") -> UnifiedEvent:
    return UnifiedEvent(
        source=EventSource.FRIGATE_EVENT,
        camera=camera,
        event_type="person",
        zones=zones,
        started_at=datetime.now(timezone.utc),
    )


def expect_load_error(text: str, fragment: str) -> None:
    try:
        engine_from(text)
    except ValueError as exc:
        assert fragment in str(exc), f"mensaje sin {fragment!r}: {exc}"
        return
    raise AssertionError(f"debía fallar al cargar (esperaba {fragment!r})")


def test_real_rules_file_still_loads() -> None:
    RuleEngine(REAL_RULES)
    print("OK: rules.yml real sigue cargando con la validación nueva")


def test_schedule_windows() -> None:
    engine = engine_from(SCHEDULES + "rules: []\n")
    escolar, noche = engine._schedules["horario_escolar"], engine._schedules["turno_noche"]

    assert date(2026, 9, 22).weekday() == 1  # martes
    assert escolar.is_open(utc(2026, 9, 22, 10, 30)), "martes 10:30 = abierto"
    assert escolar.is_open(utc(2026, 9, 22, 6, 30)), "el inicio es inclusivo"
    assert not escolar.is_open(utc(2026, 9, 22, 17, 30)), "el fin es exclusivo"
    assert not escolar.is_open(utc(2026, 9, 22, 20, 0)), "martes 20:00 = cerrado"
    assert not escolar.is_open(utc(2026, 9, 26, 10, 30)), "sábado = cerrado"

    # Cruce de medianoche: la ventana pertenece al día en que empieza (viernes).
    assert noche.is_open(utc(2026, 9, 25, 23, 0)), "viernes 23:00"
    assert noche.is_open(utc(2026, 9, 26, 3, 0)), "sábado 03:00 (continúa la del viernes)"
    assert not noche.is_open(utc(2026, 9, 26, 23, 0)), "sábado 23:00: el sábado no está en days"
    assert not noche.is_open(utc(2026, 9, 25, 3, 0)), "viernes 03:00: jueves no está en days"

    assert date(2026, 12, 25).weekday() < 5 and date(2026, 12, 10).weekday() < 5
    assert not escolar.is_open(utc(2026, 12, 25, 10, 30)), "feriado suelto (YAML lo lee como date)"
    assert not escolar.is_open(utc(2026, 12, 10, 10, 30)), "dentro del rango de vacaciones"
    assert escolar.is_open(utc(2027, 1, 18, 10, 30)), "lunes tras las vacaciones"
    print("OK: horarios (límites, cruce de medianoche, feriados y vacaciones)")


def test_zone_and_schedule_rule() -> None:
    engine = engine_from(
        SCHEDULES
        + """
rules:
  - name: intrusion_fuera_de_horario
    when: {source: frigate_event, event_type: person, zone: [patio, cancha], outside_schedule: horario_escolar}
    severity: high
    cooldown_seconds: 0
  - name: persona_en_horario
    when: {source: frigate_event, event_type: person, zone: patio, in_schedule: horario_escolar}
    severity: low
    cooldown_seconds: 0
"""
    )
    noche, dia = utc(2026, 9, 22, 20, 0), utc(2026, 9, 22, 10, 30)

    assert engine.evaluate(person(["patio"]), now=noche).name == "intrusion_fuera_de_horario"
    assert engine.evaluate(person(["cancha"]), now=noche).name == "intrusion_fuera_de_horario", "zone acepta lista"
    assert engine.evaluate(person(["acceso", "patio"]), now=noche).name == "intrusion_fuera_de_horario"
    assert engine.evaluate(person(["patio"]), now=dia).name == "persona_en_horario"
    assert engine.evaluate(person(["biblioteca"]), now=noche) is None, "otra zona no dispara"
    assert engine.evaluate(person([]), now=noche) is None, "sin zona no dispara"
    print("OK: zone + outside_schedule / in_schedule")


def test_cooldown_still_applies() -> None:
    engine = engine_from(
        SCHEDULES
        + """
rules:
  - name: intrusion
    when: {zone: patio, outside_schedule: horario_escolar}
    severity: high
    cooldown_seconds: 300
"""
    )
    noche = utc(2026, 9, 22, 20, 0)
    assert engine.evaluate(person(["patio"]), now=noche) is not None
    assert engine.evaluate(person(["patio"]), now=noche) is None, "segunda vez cae en cooldown"
    assert engine.evaluate(person(["patio"], camera="otra_cam"), now=noche) is not None, "cooldown es por cámara"
    print("OK: el cooldown sigue funcionando con las condiciones nuevas")


def test_bad_config_fails_at_load() -> None:
    expect_load_error("rules:\n  - {name: r, severity: high, when: {zona: patio}}\n", "condición desconocida")
    expect_load_error(
        "rules:\n  - {name: r, severity: high, when: {outside_schedule: nope}}\n", "que no está en 'schedules'"
    )
    expect_load_error(
        "schedules:\n  h: {windows: [{start: '06:00', end: '07:00'}]}\nrules: []\n", "falta 'timezone'"
    )
    expect_load_error(
        "schedules:\n  h: {timezone: Marte/Olimpo, windows: [{start: '06:00', end: '07:00'}]}\nrules: []\n",
        "zona horaria desconocida",
    )
    expect_load_error(
        "schedules:\n  h: {timezone: UTC, windows: [{start: 17:30, end: '18:00'}]}\nrules: []\n",
        "escríbela entre comillas",
    )
    expect_load_error(
        "schedules:\n  h: {timezone: UTC, windows: [{start: '08:00', end: '08:00'}]}\nrules: []\n", "ambigua"
    )
    expect_load_error(
        "schedules:\n  h: {timezone: UTC, windows: [{days: [lun], start: '08:00', end: '09:00'}]}\nrules: []\n",
        "días inválidos",
    )
    expect_load_error("schedules:\n  h: {timezone: UTC, windows: []}\nrules: []\n", "al menos una ventana")
    expect_load_error(
        "schedules:\n  h: {timezone: UTC, closed_dates: ['2026-02-01/2026-01-01'], "
        "windows: [{start: '08:00', end: '09:00'}]}\nrules: []\n",
        "termina antes de empezar",
    )
    print("OK: configuración inválida falla al arrancar con mensaje claro")


def test_frigate_zones_are_parsed() -> None:
    event = parse_frigate_event(
        {"after": {"id": "1", "camera": "patio_cam", "label": "person",
                   "current_zones": ["patio"], "entered_zones": ["acceso", "patio"]}}
    )
    assert event is not None and event.zones == ["acceso", "patio"], event

    no_zones = parse_frigate_event({"after": {"id": "2", "camera": "patio_cam", "label": "person"}})
    assert no_zones is not None and no_zones.zones == []

    review = parse_frigate_review(
        {"after": {"severity": "alert", "data": {"cameras": ["patio_cam"], "zones": ["patio"]}}}
    )
    assert review is not None and review.zones == ["patio"], review
    print("OK: zonas de frigate/events y frigate/reviews llegan al UnifiedEvent")


def test_disabled_rule_swallows_event() -> None:
    """Desactivar una regla no debe degradar el evento a otra de menor severidad."""
    engine = engine_from(
        """
rules:
  - {name: critica, when: {source: frigate_review, threat_level_gte: 2}, severity: critical, cooldown_seconds: 0}
  - {name: sospechosa, when: {source: frigate_review, threat_level_gte: 1}, severity: medium, cooldown_seconds: 0}
"""
    )

    def review(level: int) -> UnifiedEvent:
        return UnifiedEvent(source=EventSource.FRIGATE_REVIEW, camera="c", event_type="review",
                            threat_level=level, started_at=datetime.now(timezone.utc))

    assert engine.evaluate(review(2)).name == "critica"
    assert engine.evaluate(review(2), disabled=frozenset({"critica"})) is None, "no cae a 'sospechosa'"
    assert engine.evaluate(review(1), disabled=frozenset({"critica"})).name == "sospechosa"
    assert engine.evaluate(review(1), disabled=frozenset({"sospechosa"})) is None
    print("OK: una regla desactivada calla el evento en vez de degradarlo")


def test_catalog_metadata() -> None:
    from vigilancia_common import BUSINESS_TYPES

    rules = RuleEngine(REAL_RULES).rules
    assert all(r.title and r.category for r in rules), "todas las reglas tienen título y categoría"
    assert {r.name for r in rules if r.locked} == {"panic_button", "service_offline"}
    for r in rules:
        assert set(r.profiles) <= set(BUSINESS_TYPES), r.name
        if r.locked:
            assert set(r.profiles) == set(BUSINESS_TYPES), f"{r.name}: una bloqueada debe estar en todos los perfiles"
    original_pilot = {"panic_button", "service_offline", "weapon_detected", "critical_threat_genai",
                      "suspicious_activity_genai", "plate_watchlist_match", "unauthorized_vehicle_in_bay",
                      "face_blacklist_match", "audio_risk_high", "audio_risk_medium", "capacity_exceeded",
                      "abandoned_object"}
    with_transport = {r.name for r in rules if "transporte_publico" in r.profiles}
    assert original_pilot <= with_transport, "el piloto de transporte mantiene las 12 alertas originales activas"
    expect_load_error(
        "rules:\n  - {name: r, severity: high, profiles: [nave_espacial], when: {source: manual}}\n",
        "profiles desconocidos",
    )
    print("OK: catálogo real (títulos, bloqueadas, perfiles válidos, transporte con todas)")


HOURS_RULES = """
rules:
  - name: presencia
    when: {source: frigate_event, event_type: person, outside_schedule: operating_hours, after_hours_camera: true}
    severity: high
    cooldown_seconds: 0
"""


def test_site_operating_hours() -> None:
    from vigilancia_common import parse_schedule

    engine = engine_from(HOURS_RULES)
    assert engine.rules[0].uses_operating_hours
    hours = parse_schedule("operating_hours", {
        "timezone": "America/El_Salvador",
        "windows": [{"days": ["mon", "tue", "wed", "thu", "fri"], "start": "06:30", "end": "17:30"}],
    })
    noche, dia = utc(2026, 9, 22, 20, 0), utc(2026, 9, 22, 10, 30)

    assert engine.evaluate(person([]), now=noche) is None, "sin horario configurado la regla NO dispara"
    assert engine.evaluate(person([]), now=noche, site_hours=hours).name == "presencia"
    assert engine.evaluate(person([]), now=dia, site_hours=hours) is None, "dentro del horario no dispara"
    assert engine.evaluate(person([]), context={"after_hours_camera": False}, now=noche, site_hours=hours) is None, \
        "una cámara de 24 h no alerta fuera de horario"
    assert engine.evaluate(person([]), context={"after_hours_camera": True}, now=noche, site_hours=hours) is not None
    expect_load_error(
        SCHEDULES.replace("horario_escolar:", "operating_hours:") + "rules: []\n", "horario de operación del sitio"
    )
    print("OK: horario de operación del sitio (sin configurar = no dispara, cámaras de 24 h excluidas)")


def test_site_state_reads_and_survives_missing_migration() -> None:
    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    from .db import AlertRule, Base, Camera, SiteProfile
    from .rules.catalog import SiteState

    eng = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(eng)  # sin las columnas de la migración 004: escenario "004 sin aplicar"
    Session = sessionmaker(bind=eng, expire_on_commit=False)
    with Session() as db:
        db.add_all([
            AlertRule(name="a", title="A", severity="high", enabled=False),
            AlertRule(name="b", title="B", severity="high", enabled=True),
            AlertRule(name="p", title="P", severity="high", enabled=False, locked=True),
            SiteProfile(id=1), Camera(frigate_name="cajero", display_name="Cajero"),
        ])
        db.commit()

    with Session() as db:
        snap = SiteState(ttl_seconds=0).snapshot(db)
    assert snap.disabled == frozenset({"a"}), "las bloqueadas nunca cuentan como desactivadas"
    assert snap.hours is None and snap.silent_cameras == frozenset(), "sin 004 sigue funcionando con valores por defecto"

    hours_json = '{"timezone": "America/El_Salvador", "windows": [{"days": ["mon"], "start": "08:00", "end": "17:00"}]}'
    with eng.begin() as conn:
        conn.execute(text("ALTER TABLE site_profile ADD COLUMN operating_hours JSON"))
        conn.execute(text("ALTER TABLE cameras ADD COLUMN monitor_after_hours BOOLEAN NOT NULL DEFAULT 1"))
        conn.execute(text("UPDATE cameras SET monitor_after_hours = 0 WHERE frigate_name = 'cajero'"))
        conn.execute(text("UPDATE site_profile SET operating_hours = :h WHERE id = 1"), {"h": hours_json})
    state = SiteState(ttl_seconds=0)
    with Session() as db:
        snap = state.snapshot(db)
    assert snap.silent_cameras == frozenset({"cajero"}) and snap.hours is not None
    assert snap.hours.is_open(utc(2026, 9, 21, 10, 0)) and not snap.hours.is_open(utc(2026, 9, 22, 10, 0))

    with eng.begin() as conn:  # horario corrupto: se conserva el último valor bueno
        conn.execute(text("UPDATE site_profile SET operating_hours = :h WHERE id = 1"),
                     {"h": '{"timezone": "Marte/Olimpo"}'})
    with Session() as db:
        again = state.snapshot(db)
    assert again.hours is not None, "un horario inválido no debe borrar el último horario válido"
    print("OK: SiteState lee estado, tolera 004 sin aplicar y conserva el último valor ante datos inválidos")


def test_presence_rule_in_catalog() -> None:
    rule = next(r for r in RuleEngine(REAL_RULES).rules if r.name == "presence_after_hours")
    assert rule.uses_operating_hours and "transporte_publico" in rule.profiles and "casa_habitacion" not in rule.profiles
    print("OK: presence_after_hours está en el catálogo y usa el horario de operación")


def test_camera_tamper_rules() -> None:
    from pydantic import ValidationError

    expected = {
        "covered": ("camera_covered", "high"),
        "moved": ("camera_moved", "high"),
        "defocused": ("camera_defocused", "medium"),
        "no_signal": ("camera_no_signal", "medium"),
    }
    for kind, (rule_name, severity) in expected.items():
        event = parse_camera_tamper({
            "camera": "cajero", "tamper_type": kind, "duration_seconds": 25.0,
            "frame_ts": "2026-09-22T10:00:00Z", "metrics": {"std": 3.0},
        })
        assert event.source.value == "camera_tamper" and event.event_type == f"camera_{kind}" and event.camera == "cajero"
        rule = RuleEngine(REAL_RULES).evaluate(event)
        assert rule is not None and rule.name == rule_name and rule.severity == severity, (kind, rule)

    try:
        parse_camera_tamper({"camera": "c", "tamper_type": "explotada", "duration_seconds": 1, "frame_ts": "2026-09-22T10:00:00Z"})
    except ValidationError:
        pass
    else:
        raise AssertionError("un tipo de sabotaje desconocido debe rechazarse")

    engine = RuleEngine(REAL_RULES)
    event = parse_camera_tamper({"camera": "c", "tamper_type": "no_signal", "duration_seconds": 61, "frame_ts": "2026-09-22T10:00:00Z"})
    assert engine.evaluate(event, disabled=frozenset({"camera_no_signal"})) is None, "apagar 'sin señal' la calla"
    other = parse_camera_tamper({"camera": "c", "tamper_type": "covered", "duration_seconds": 25, "frame_ts": "2026-09-22T10:00:00Z"})
    assert engine.evaluate(other, disabled=frozenset({"camera_no_signal"})).name == "camera_covered", "no afecta a las demás"
    print("OK: sabotaje de cámara -> 4 reglas (una por tipo), se pueden apagar por separado")


def test_fire_smoke_rules() -> None:
    from pydantic import ValidationError
    from vigilancia_common import BUSINESS_TYPES

    base = {"camera": "bodega", "confidence": 0.8, "bbox": [10, 10, 90, 90], "hits": 3, "window_seconds": 10.0,
            "frame_ts": "2026-09-22T10:00:00Z"}
    fire = parse_fire_smoke({**base, "label": "fire"})
    smoke = parse_fire_smoke({**base, "label": "smoke"})
    assert fire.source.value == "fire_smoke" and fire.event_type == "fire" and fire.camera == "bodega"

    rule = RuleEngine(REAL_RULES).evaluate(fire)
    assert rule.name == "fire_detected" and rule.severity == "critical", rule
    rule = RuleEngine(REAL_RULES).evaluate(smoke)
    assert rule.name == "smoke_detected" and rule.severity == "high", rule

    engine = RuleEngine(REAL_RULES)
    assert engine.evaluate(smoke, disabled=frozenset({"smoke_detected"})) is None, "apagar humo lo calla"
    assert engine.evaluate(fire, disabled=frozenset({"smoke_detected"})).name == "fire_detected", "sin afectar al fuego"

    try:
        parse_fire_smoke({**base, "label": "lava"})
    except ValidationError:
        pass
    else:
        raise AssertionError("una clase desconocida debe rechazarse")

    rules = {r.name: r for r in engine.rules}
    assert set(rules["fire_detected"].profiles) == set(BUSINESS_TYPES), "el fuego se sugiere en todos los tipos"
    assert "otro" not in rules["smoke_detected"].profiles
    print("OK: fuego (crítica) y humo (alta) tienen su propia regla, se apagan por separado y se sugieren por tipo")


def test_queue_rules() -> None:
    from pydantic import ValidationError

    base = {"zone": "caja_1", "length": 9, "oldest_wait_seconds": 640, "avg_wait_seconds": 300, "threshold": 8,
            "timestamp": "2026-09-22T10:00:00Z"}
    length = parse_queue_alert({**base, "kind": "length"})
    wait = parse_queue_alert({**base, "kind": "wait", "threshold": 600})
    assert length.source.value == "occupancy_monitor" and length.event_type == "queue_length" and length.camera == "caja_1"
    assert RuleEngine(REAL_RULES).evaluate(length).name == "queue_too_long"
    assert RuleEngine(REAL_RULES).evaluate(wait).name == "wait_too_long"

    engine = RuleEngine(REAL_RULES)
    assert engine.evaluate(wait, disabled=frozenset({"wait_too_long"})) is None
    assert engine.evaluate(length, disabled=frozenset({"wait_too_long"})).name == "queue_too_long", "se apagan por separado"

    # No se confunden con el aforo excedido, que usa la misma fuente.
    capacity = RuleEngine(REAL_RULES).evaluate(parse_occupancy_alert_payload())
    assert capacity.name == "capacity_exceeded"
    try:
        parse_queue_alert({**base, "kind": "otra"})
    except ValidationError:
        pass
    else:
        raise AssertionError("un tipo de cola desconocido debe rechazarse")
    print("OK: cola larga y espera excedida tienen su propia regla y no se confunden con el aforo")


def parse_occupancy_alert_payload():
    from .mqtt_client import parse_occupancy_alert

    return parse_occupancy_alert({"zone": "sala", "object_label": "person", "count": 90, "threshold": 80,
                                  "timestamp": "2026-09-22T10:00:00Z"})


def test_face_cover_rule() -> None:
    from pydantic import ValidationError

    payload = {"camera": "cajero", "label": "balaclava", "confidence": 0.81, "bbox": [10, 10, 90, 90], "hits": 3,
               "window_seconds": 5.0, "frame_ts": "2026-09-22T10:00:00Z"}
    event = parse_face_cover(payload)
    assert event.source.value == "face_cover" and event.event_type == "face_covered" and event.label == "balaclava"
    rule = RuleEngine(REAL_RULES).evaluate(event)
    assert rule.name == "face_covered" and rule.severity == "medium", rule
    assert RuleEngine(REAL_RULES).evaluate(event, disabled=frozenset({"face_covered"})) is None

    rules = {r.name: r for r in RuleEngine(REAL_RULES).rules}
    assert set(rules["face_covered"].profiles) == {"cooperativa_banco", "tienda", "negocio"}
    assert "transporte_publico" not in rules["face_covered"].profiles, "cascos de moto en una terminal serían ruido"
    try:
        parse_face_cover({**payload, "confidence": 3})
    except ValidationError:
        pass
    else:
        raise AssertionError("una confianza fuera de rango debe rechazarse")
    print("OK: rostro cubierto tiene su regla (media), se apaga sola y se sugiere para banco/tienda/negocio")


def behavior(kind: str, camera: str = "patio") -> UnifiedEvent:
    return parse_behavior({"camera": camera, "kind": kind, "people": 2, "duration_seconds": 3.0,
                           "bbox": [0, 0, 100, 100], "frame_ts": "2026-09-22T10:00:00Z", "metrics": {"agitation": 0.8}})


def frigate_audio(label: str, camera: str = "patio") -> UnifiedEvent:
    return UnifiedEvent(source=EventSource.FRIGATE_EVENT, camera=camera, event_type=label, label=label,
                        started_at=datetime.now(timezone.utc))


def test_recent_event_corroboration() -> None:
    t0 = utc(2026, 9, 22, 10, 0)

    def at(seconds: float):
        return t0 + timedelta(seconds=seconds)

    def fresh() -> RuleEngine:
        return RuleEngine(REAL_RULES)

    assert fresh().evaluate(behavior("fight"), now=at(0)).name == "fight_detected", "sin gritos: la regla simple"

    e = fresh()
    assert e.evaluate(frigate_audio("scream"), now=at(0)) is None, "un grito de Frigate no alerta por sí solo..."
    assert e.evaluate(behavior("fight"), now=at(30)).name == "fight_with_scream", "...pero corrobora la pelea"

    e = fresh()
    e.evaluate(frigate_audio("yell"), now=at(0))
    assert e.evaluate(behavior("fight"), now=at(61)).name == "fight_detected", "fuera de la ventana de 60 s no cuenta"

    e = fresh()
    e.evaluate(frigate_audio("scream", camera="otra"), now=at(0))
    assert e.evaluate(behavior("fight"), now=at(10)).name == "fight_detected", "un grito en otra cámara no cuenta"

    e = fresh()
    e.evaluate(frigate_audio("speech"), now=at(0))
    assert e.evaluate(behavior("fight"), now=at(10)).name == "fight_detected", "de Frigate solo cuentan scream/yell"

    e = fresh()
    audio = parse_audio_risk_payload("speech")
    e.evaluate(audio, now=at(0))
    assert e.evaluate(behavior("fight"), now=at(20)).name == "fight_with_scream", "audio-risk (cualquier tipo) sí cuenta"

    e = fresh()
    e.evaluate(behavior("fight"), now=at(0))
    assert e.evaluate(frigate_audio("scream"), now=at(5)) is None
    assert e.evaluate(behavior("person_down"), now=at(100)).name == "person_down_after_fight"
    assert fresh().evaluate(behavior("person_down"), now=at(100)).name == "person_down", "sin pelea previa"
    e = fresh()
    e.evaluate(behavior("fight"), now=at(0))
    assert e.evaluate(behavior("person_down"), now=at(181)).name == "person_down", "pelea de hace más de 3 min"

    assert fresh().evaluate(behavior("close_pair"), now=at(0)).name == "atm_close_pair"
    print("OK: corroboración: pelea + grito (misma cámara, <= 60 s) sube a alta; persona en el suelo tras pelea (<= 3 min)")


def test_recent_event_with_disabled_rules_and_memory() -> None:
    t0 = utc(2026, 9, 22, 10, 0)
    e = RuleEngine(REAL_RULES)
    e.evaluate(frigate_audio("scream"), now=t0)
    rule = e.evaluate(behavior("fight"), now=t0 + timedelta(seconds=10), disabled=frozenset({"fight_detected"}))
    assert rule.name == "fight_with_scream", "apagar la simple deja pasar solo las peleas con gritos"
    assert RuleEngine(REAL_RULES).evaluate(behavior("fight"), now=t0, disabled=frozenset({"fight_detected"})) is None

    e = RuleEngine(REAL_RULES)
    for i in range(500):
        e.evaluate(frigate_audio("scream"), now=t0 + timedelta(seconds=i * 10))
    assert len(e._recent) <= 19, f"solo se guardan los eventos de la ventana más larga (180 s): {len(e._recent)}"
    print("OK: apagar la regla simple deja solo las peleas corroboradas; la memoria de eventos está acotada")


def test_recent_event_validation() -> None:
    base = "rules:\n  - {name: r, severity: high, when: {source: behavior, recent_event: %s}}\n"
    for spec, fragment in (
        ("{match: [{source: audio_risk}]}", "within_seconds"),
        ("{within_seconds: 0, match: [{source: audio_risk}]}", "within_seconds"),
        ("{within_seconds: 60}", "match debe ser una lista"),
        ("{within_seconds: 60, match: []}", "match debe ser una lista"),
        ("{within_seconds: 60, match: [{}]}", "usa 'source' y/o 'event_type'"),
        ("{within_seconds: 60, match: [{camara: x}]}", "usa 'source' y/o 'event_type'"),
        ("{within_seconds: 60, match: [{source: microfono}]}", "fuentes desconocidas"),
        ("{within_seconds: 60, match: [{event_type: 5}]}", "texto o lista"),
        ("{within_seconds: 60, match: [{source: audio_risk}], extra: 1}", "solo 'within_seconds' y 'match'"),
    ):
        expect_load_error(base % spec, fragment)
    print("OK: recent_event mal escrito impide arrancar, con mensaje claro")


def parse_audio_risk_payload(trigger: str) -> UnifiedEvent:
    from .mqtt_client import parse_audio_risk

    return parse_audio_risk({"camera": "patio", "trigger_label": trigger, "risk_score": 0.8,
                             "timestamp": "2026-09-22T10:00:00Z", "matched_keywords": ["auxilio"]})


def test_physical_rules() -> None:
    from pydantic import ValidationError

    def physical(kind: str, device: str = "puerta_bodega") -> UnifiedEvent:
        return parse_physical({"device": device, "kind": kind, "camera": "bodega", "location": "Bodega",
                               "detail": "x", "timestamp": "2026-09-22T10:00:00Z"})

    hours = parse_schedule("operating_hours", {"timezone": "America/El_Salvador",
                                               "windows": [{"days": ["mon", "tue", "wed", "thu", "fri"], "start": "08:00", "end": "17:00"}]})
    night, day = utc(2026, 9, 22, 22, 0), utc(2026, 9, 22, 10, 0)

    opened = physical("door_opened")
    assert opened.source.value == "physical" and opened.camera == "puerta_bodega" and opened.label == "Bodega"
    assert opened.payload["camera"] == "bodega", "la cámara asociada viaja en el payload"
    assert RuleEngine(REAL_RULES).evaluate(opened, now=night, site_hours=hours).name == "door_opened_after_hours"
    assert RuleEngine(REAL_RULES).evaluate(opened, now=day, site_hours=hours) is None, "en horario, abrir una puerta es normal"
    assert RuleEngine(REAL_RULES).evaluate(opened, now=night) is None, "sin horario configurado no dispara"

    for kind, rule, severity in (("door_left_open", "door_left_open", "medium"), ("sensor_offline", "sensor_offline", "medium"),
                                 ("sensor_battery_low", "sensor_battery_low", "low")):
        got = RuleEngine(REAL_RULES).evaluate(physical(kind), now=day)
        assert got.name == rule and got.severity == severity, (kind, got)

    engine = RuleEngine(REAL_RULES)
    assert engine.evaluate(physical("sensor_offline"), disabled=frozenset({"sensor_offline"})) is None
    assert engine.evaluate(physical("door_left_open")).name == "door_left_open", "se apagan por separado"
    # cooldown por dispositivo, no por cámara: dos puertas frente a la misma cámara no se tapan entre sí
    e = RuleEngine(REAL_RULES)
    assert e.evaluate(physical("door_left_open", "puerta_a"), now=day) is not None
    assert e.evaluate(physical("door_left_open", "puerta_b"), now=day) is not None

    # El pánico físico entra por el mismo tópico que el del dashboard y usa la regla bloqueada.
    panic = parse_manual_panic({"triggered_by": "boton:boton_cajero", "camera": "cajero", "note": "Botón físico",
                                "timestamp": "2026-09-22T10:00:00+00:00"})
    rule = RuleEngine(REAL_RULES).evaluate(panic)
    assert rule.name == "panic_button" and rule.locked and panic.camera == "cajero"
    try:
        parse_physical({"device": "x", "kind": "explosion", "timestamp": "2026-09-22T10:00:00Z"})
    except ValidationError:
        pass
    else:
        raise AssertionError("un tipo de evento físico desconocido debe rechazarse")
    print("OK: alarmas físicas: puerta fuera de horario, puerta abierta, sensor caído, batería baja; pánico físico = regla bloqueada")


if __name__ == "__main__":
    test_real_rules_file_still_loads()
    test_schedule_windows()
    test_zone_and_schedule_rule()
    test_cooldown_still_applies()
    test_bad_config_fails_at_load()
    test_frigate_zones_are_parsed()
    test_disabled_rule_swallows_event()
    test_catalog_metadata()
    test_site_operating_hours()
    test_site_state_reads_and_survives_missing_migration()
    test_presence_rule_in_catalog()
    test_camera_tamper_rules()
    test_fire_smoke_rules()
    test_queue_rules()
    test_face_cover_rule()
    test_recent_event_corroboration()
    test_recent_event_with_disabled_rules_and_memory()
    test_recent_event_validation()
    test_physical_rules()
    print("\nTodos los self-tests pasaron.")
