"""Self-test de la ola 1: privacidad (T1), listas de placas/rostros (T3), retención (T2), falsas alertas
(T4), reportes operativos anónimos (T5) y doctor (T6). SQLite en memoria, sin Postgres ni Frigate.
Corre desde services/api-backend con:
    PYTHONPATH=../common python -m app.selftest_ola1
(En Windows: PYTHONUTF8=1 para que la consola acepte tildes. Requiere tzdata si el sistema no trae zonas horarias.)

Límites de esta prueba: SQLite no ejecuta los triggers de solo inserción ni el SQL específico de Postgres;
Frigate se simula con respuestas JSON y una cámara RTSP falsa en un socket local."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Servidor TCP falso: hace de cámara RTSP (responde 200 a OPTIONS) y de broker MQTT (solo acepta conexión).
_srv = socket.socket()
_srv.bind(("127.0.0.1", 0))
_srv.listen(8)
FAKE_PORT = _srv.getsockname()[1]


def _serve() -> None:
    while True:
        try:
            conn, _ = _srv.accept()
        except OSError:
            return
        try:
            conn.settimeout(1)
            if conn.recv(4096).startswith(b"OPTIONS"):  # leer todo el pedido: si queda algo sin leer, cerrar manda un RST
                conn.sendall(b"RTSP/1.0 200 OK\r\nCSeq: 1\r\n\r\n")
        except OSError:
            pass
        finally:
            conn.close()


threading.Thread(target=_serve, daemon=True).start()

os.environ.update(
    JWT_SECRET="selftest-jwt-secret-0123456789",
    AUDIT_HMAC_KEY="selftest-audit-key-0123456789",
    DATABASE_URL="sqlite://",
    MQTT_HOST="127.0.0.1",
    MQTT_PORT=str(FAKE_PORT),
)

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, select, text  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402
from vigilancia_common import doctor as dx  # noqa: E402

from .audit import verify_chain  # noqa: E402
from .db import get_db  # noqa: E402
from .main import app  # noqa: E402
from .models import (  # noqa: E402
    Alert,
    AlertRule,
    AudioTranscript,
    AuditLog,
    Base,
    Camera,
    Event,
    FaceDetected,
    IncidentNote,
    PlateDetected,
    QueueStatsLog,
    WatchlistPlate,
    ZoneOccupancyLog,
)
from .retention import SYSTEM_ACTOR, purge_and_audit  # noqa: E402
from .routers.reports import hourly_occupancy, threshold_suggestion  # noqa: E402
from .security.jwt import create_access_token  # noqa: E402

AUDIT_KEY = os.environ["AUDIT_HMAC_KEY"]
REPO = Path(__file__).resolve().parents[3]

engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
Base.metadata.create_all(engine)
Session = sessionmaker(bind=engine, expire_on_commit=False)


def override_db():
    db = Session()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = override_db
client = TestClient(app)


def auth(role: str) -> dict:
    return {"Authorization": "Bearer " + create_access_token(str(uuid.uuid4()), f"user_{role}", role)}


ADMIN, OPERATOR, VIEWER = auth("admin"), auth("operator"), auth("viewer")
NOW = datetime.now(timezone.utc)


def audit_actions() -> list[str]:
    with Session() as db:
        return [a.action for a in db.scalars(select(AuditLog).order_by(AuditLog.id)).all()]


def audit_blob() -> str:
    with Session() as db:
        return json.dumps(
            [[a.old_value, a.new_value, a.reason, a.target] for a in db.scalars(select(AuditLog)).all()],
            ensure_ascii=False,
        )


def delete(url: str, headers: dict, body: dict):
    return client.request("DELETE", url, headers=headers, json=body)


FULL_ACTIVATION = {
    "enabled": True,
    "purpose": "Control de acceso de vehículos autorizados a la terminal",
    "legal_basis": "interes_legitimo",
    "legal_basis_detail": "Seguridad del recinto; aviso visible en la entrada",
    "responsible": "Jefa de seguridad",
    "retention_days": 20,
    "legal_review_confirmed": True,
}


# ------------------------------------------------------------------------------------------------ T1
def test_t1_frigate_defaults_off() -> None:
    out = subprocess.run(
        [sys.executable, str(REPO / "scripts" / "check_privacy_defaults.py")],
        capture_output=True, text=True, encoding="utf-8", env={**os.environ, "PYTHONUTF8": "1"},
    )
    assert out.returncode == 0, out.stdout + out.stderr
    assert out.stdout.count("= False") == 8, out.stdout
    print("OK T1: lpr y face_recognition apagados en las 4 configs de Frigate (script de verificación)")


def test_t1_wizard_and_gate() -> None:
    state = client.get("/api/privacy", headers=OPERATOR).json()
    assert [f["enabled"] for f in state["features"]] == [False, False], state
    assert client.get("/api/privacy", headers=VIEWER).status_code == 403

    body = {"plate_text": "P123456", "reason": "Vehículo reportado por robo", "severity": "high"}
    r = client.post("/api/plates/watchlist", json=body, headers=OPERATOR)
    assert r.status_code == 409 and "Privacidad" in r.json()["detail"], r.text
    face = {"frigate_face_name": "persona_x", "display_name": "Persona X", "category": "blacklist", "reason": "Motivo válido"}
    assert client.post("/api/faces", json=face, headers=ADMIN).status_code == 409
    assert audit_actions() == [], "los intentos bloqueados no dejan rastro"

    assert client.put("/api/privacy/features/lpr", json=FULL_ACTIVATION, headers=OPERATOR).status_code == 403
    for field, bad in [
        ("purpose", "corto"), ("legal_basis", "porque_si"), ("legal_basis_detail", ""), ("responsible", "x"),
        ("retention_days", 0), ("retention_days", 9999), ("legal_review_confirmed", False),
    ]:
        r = client.put("/api/privacy/features/lpr", json={**FULL_ACTIVATION, field: bad}, headers=ADMIN)
        assert r.status_code == 400, (field, r.text)
    assert client.put("/api/privacy/features/raza", json=FULL_ACTIVATION, headers=ADMIN).status_code == 404
    assert audit_actions() == [], "ninguna activación incompleta queda registrada ni activa algo"
    assert client.post("/api/plates/watchlist", json=body, headers=OPERATOR).status_code == 409

    ok = client.put("/api/privacy/features/lpr", json=FULL_ACTIVATION, headers=ADMIN)
    assert ok.status_code == 200 and ok.json()["feature"]["enabled"] is True, ok.text
    assert "lpr.enabled: true" in ok.json()["frigate_action_required"]
    assert audit_actions() == ["privacy.feature.activated"]
    assert client.get("/api/retention", headers=ADMIN).json()["items"][0]["days"] == 20, "la activación fija la retención"

    off = client.put("/api/privacy/features/lpr", json={"enabled": False}, headers=ADMIN)
    assert off.status_code == 400, "desactivar exige motivo"
    print("OK T1: asistente exige finalidad/base legal/responsable/retención/revisión legal; sin él, listas → 409; auditado")


# ------------------------------------------------------------------------------------------------ T3
def test_t3_plates() -> None:
    body = {"plate_text": "p123456", "reason": "Vehículo reportado por robo", "severity": "high"}
    r = client.post("/api/plates/watchlist", json={**body, "reason": ""}, headers=OPERATOR)
    assert r.status_code == 400, "agregar exige motivo"
    r = client.post("/api/plates/watchlist", json=body, headers=OPERATOR)
    assert r.status_code == 200 and r.json()["plate_text"] == "P123456", r.text
    plate_id = r.json()["id"]
    assert client.post("/api/plates/watchlist", json=body, headers=OPERATOR).status_code == 409, "duplicada → 409, no 500"
    assert client.post("/api/plates/watchlist", json=body, headers=VIEWER).status_code == 403

    assert delete(f"/api/plates/watchlist/{plate_id}", OPERATOR, {}).status_code == 400, "borrar exige motivo"
    assert delete("/api/plates/watchlist/9999", OPERATOR, {"reason": "motivo válido"}).status_code == 404
    assert delete(f"/api/plates/watchlist/{plate_id}", VIEWER, {"reason": "motivo válido"}).status_code == 403
    r = delete(f"/api/plates/watchlist/{plate_id}", OPERATOR, {"reason": "Dueño aclaró: era un error de lectura"})
    assert r.status_code == 200, r.text
    assert client.get("/api/plates/watchlist", headers=VIEWER).json() == [], "borrado de verdad"
    blob = audit_blob()
    assert "P123456" not in blob and "P*****6" in blob, "la bitácora no guarda la placa completa, solo enmascarada"
    assert "plate.watchlist.added" in audit_actions() and "plate.watchlist.removed" in audit_actions()

    # Borrar sigue permitido con el reconocimiento apagado
    client.put("/api/privacy/features/lpr", json={"enabled": False, "reason": "Fin del proyecto piloto"}, headers=ADMIN)
    with Session() as db:
        db.add(WatchlistPlate(plate_text="OLD1", severity="low", active=True))
        db.commit()
        oid = db.scalar(select(WatchlistPlate.id))
    assert delete(f"/api/plates/watchlist/{oid}", ADMIN, {"reason": "Limpieza de datos"}).status_code == 200
    client.put("/api/privacy/features/lpr", json=FULL_ACTIVATION, headers=ADMIN)

    with Session() as db:
        cam = Camera(frigate_name="anden1", display_name="Andén 1")
        db.add(cam)
        db.flush()
        for i, plate in enumerate(["AAA111", "AAA111", "BBB222"]):
            db.add(Event(source="frigate_event", camera_id=cam.id, event_type="plate", label="car", sub_label=plate,
                         confidence=0.9, severity="info", payload={}, started_at=NOW - timedelta(hours=i)))
        db.add(Event(source="frigate_event", event_type="person", label="person", payload={}, started_at=NOW))
        db.commit()
    got = client.get("/api/plates/detected", headers=OPERATOR).json()
    assert len(got) == 3 and {g["plate_text"] for g in got} == {"AAA111", "BBB222"}
    assert len(client.get("/api/plates/detected?plate=aaa111", headers=OPERATOR).json()) == 2
    assert client.get("/api/plates/detected", headers=VIEWER).status_code == 403
    assert audit_actions().count("plate.detected.queried") == 2, "cada consulta de placas queda en la bitácora"
    print("OK T3 placas: agregar/borrar con motivo, duplicada 409, bitácora enmascarada, /detected filtrable y auditado")


def test_t3_faces() -> None:
    client.put("/api/privacy/features/face_recognition",
               json={**FULL_ACTIVATION, "purpose": "Aviso de personas con prohibición de ingreso"}, headers=ADMIN)
    body = {"frigate_face_name": "juan_perez", "display_name": "Juan Pérez", "category": "blacklist", "reason": "Prohibición de ingreso"}
    assert client.post("/api/faces", json={**body, "category": "enemigo"}, headers=ADMIN).status_code == 400
    assert client.post("/api/faces", json={**body, "reason": None}, headers=ADMIN).status_code == 400
    assert client.post("/api/faces", json=body, headers=OPERATOR).status_code == 403, "solo admin agrega rostros"
    r = client.post("/api/faces", json=body, headers=ADMIN)
    assert r.status_code == 201 and r.json()["category_label"] == "Lista negra", r.text
    fid = r.json()["id"]
    assert client.post("/api/faces", json=body, headers=ADMIN).status_code == 409
    assert [f["id"] for f in client.get("/api/faces", headers=OPERATOR).json()] == [fid]
    assert client.get("/api/faces", headers=VIEWER).status_code == 403

    r = client.patch(f"/api/faces/{fid}", json={"active": False, "reason": "Ya no aplica"}, headers=ADMIN)
    assert r.status_code == 200 and r.json()["active"] is False
    with Session() as db:
        db.add(FaceDetected(known_face_id=fid, detected_at=NOW))
        db.commit()
    assert delete(f"/api/faces/{fid}", ADMIN, {}).status_code == 400
    r = delete(f"/api/faces/{fid}", ADMIN, {"reason": "Solicitud del titular de sus datos"})
    assert r.status_code == 200 and "Frigate" in r.json()["frigate_action_required"]
    assert client.get("/api/faces", headers=ADMIN).json() == []
    with Session() as db:
        assert db.scalar(select(FaceDetected.known_face_id)) is None, "las detecciones quedan sin vínculo, no se rompen"
    blob = audit_blob()
    assert "Juan" not in blob and "juan_perez" not in blob, "la bitácora no guarda nombres de personas"
    assert {"face.added", "face.deactivated", "face.removed"} <= set(audit_actions())
    print("OK T3 rostros: API completa (listar/agregar/desactivar/borrar) con motivo, solo admin, bitácora sin nombres")


# ------------------------------------------------------------------------------------------------ T2
def test_t2_retention() -> None:
    old, new = NOW - timedelta(days=60), NOW - timedelta(days=2)
    with Session() as db:
        db.query(Event).delete()
        db.query(FaceDetected).delete()
        cam = db.scalar(select(Camera))
        ev_old = Event(id=uuid.uuid4(), source="frigate_event", camera_id=cam.id, event_type="plate", label="car",
                       sub_label="XYZ999", payload={"recognized_license_plate": "XYZ999"}, started_at=old)
        ev_new = Event(id=uuid.uuid4(), source="frigate_event", camera_id=cam.id, event_type="plate", label="car",
                       sub_label="NEW111", payload={"recognized_license_plate": "NEW111"}, started_at=new)
        ev_face_old = Event(id=uuid.uuid4(), source="frigate_event", event_type="face", label="person",
                            sub_label="maria", payload={"sub_label": "maria"}, started_at=old)
        ev_audio_old = Event(id=uuid.uuid4(), source="audio_risk", event_type="speech", severity="high",
                             payload={"transcript_excerpt": "dame el dinero", "risk_score": 0.9}, started_at=old)
        ev_audio_new = Event(id=uuid.uuid4(), source="audio_risk", event_type="speech",
                             payload={"transcript_excerpt": "buenas tardes"}, started_at=new)
        db.add_all([ev_old, ev_new, ev_face_old, ev_audio_old, ev_audio_new])
        db.flush()
        # Una alerta cuelga del evento viejo: debe SOBREVIVIR a la purga (el evento solo se anonimiza)
        alert = Alert(id=uuid.uuid4(), event_id=ev_old.id, rule_triggered="watchlist_plate", severity="high", created_at=old)
        db.add(alert)
        db.add_all([
            PlateDetected(plate_text="OLDP1", detected_at=old), PlateDetected(plate_text="NEWP1", detected_at=new),
            FaceDetected(detected_at=old), FaceDetected(detected_at=new),
            AudioTranscript(transcript_text="viejo", created_at=old), AudioTranscript(transcript_text="nuevo", created_at=new),
            ZoneOccupancyLog(zone_name="z", count=1, recorded_at=NOW - timedelta(days=400)),
            ZoneOccupancyLog(zone_name="z", count=1, recorded_at=new),
            QueueStatsLog(zone_name="z", length=1, oldest_wait_seconds=1, recorded_at=NOW - timedelta(days=500)),
            QueueStatsLog(zone_name="z", length=1, oldest_wait_seconds=1, recorded_at=new),
        ])
        db.commit()
        ids = (ev_old.id, ev_new.id, ev_face_old.id, ev_audio_old.id, ev_audio_new.id, alert.id)

    state = client.get("/api/retention", headers=ADMIN).json()
    by = {i["data_type"]: i for i in state["items"]}
    assert by["plates"]["days"] == 20 and by["plates"]["is_default"] is False, "lpr activado fijó 20 días"
    assert by["faces"]["days"] == 20 and by["audio_transcripts"]["days"] == 30 and by["audio_transcripts"]["is_default"]
    assert by["plates"]["pending_purge"] == {"plates_detected": 1, "events_placa_anonimizados": 1}, by["plates"]
    assert by["audio_transcripts"]["pending_purge"]["events_audio_sin_texto"] == 1
    with Session() as db:
        assert db.query(PlateDetected).count() == 2, "GET /api/retention no borra nada (vista previa)"

    assert client.put("/api/retention/plates", json={"days": 15}, headers=ADMIN).status_code == 400, "exige motivo"
    assert client.put("/api/retention/plates", json={"days": 0, "reason": "motivo válido"}, headers=ADMIN).status_code == 400
    assert client.put("/api/retention/plates", json={"days": 400, "reason": "motivo válido"}, headers=ADMIN).status_code == 400, "dato personal: máx. 365"
    assert client.put("/api/retention/queues", json={"days": 450, "reason": "informes anuales"}, headers=ADMIN).status_code == 200
    assert client.put("/api/retention/plates", json={"days": 15, "reason": "Política de la cooperativa"}, headers=OPERATOR).status_code == 403
    assert client.put("/api/retention/nada", json={"days": 15, "reason": "motivo válido"}, headers=ADMIN).status_code == 404
    assert client.put("/api/retention/plates", json={"days": 15, "reason": "Política de la cooperativa"}, headers=ADMIN).json()["days"] == 15
    assert client.post("/api/retention/purge", json={}, headers=ADMIN).status_code == 400
    assert client.post("/api/retention/purge", json={"reason": "motivo válido"}, headers=OPERATOR).status_code == 403

    r = client.post("/api/retention/purge", json={"reason": "Cierre de mes"}, headers=ADMIN)
    # placas 1+1, rostros 1+1, audio 1+1, aforo 1, colas 1 (la de 500 días; con 450 de retención)
    assert r.status_code == 200 and r.json()["total"] == 8, r.json()
    with Session() as db:
        assert [p.plate_text for p in db.query(PlateDetected)] == ["NEWP1"]
        assert db.query(FaceDetected).count() == 1 and db.query(AudioTranscript).count() == 1
        assert db.query(ZoneOccupancyLog).count() == 1 and db.query(QueueStatsLog).count() == 1
        old_ev, new_ev, face_ev, audio_old, audio_new = (db.get(Event, i) for i in ids[:5])
        assert old_ev is not None and old_ev.sub_label is None and old_ev.payload == {"scrubbed_by": "retention"}
        assert new_ev.sub_label == "NEW111" and new_ev.payload["recognized_license_plate"] == "NEW111"
        assert face_ev.sub_label is None
        assert "transcript_excerpt" not in audio_old.payload and audio_old.payload["risk_score"] == 0.9
        assert audio_new.payload["transcript_excerpt"] == "buenas tardes"
        assert db.get(Alert, ids[5]) is not None, "la alerta ligada NO se borra"
        assert verify_chain(db, AUDIT_KEY).ok

    with Session() as db:
        before = db.query(AuditLog).count()
        again = purge_and_audit(db, AUDIT_KEY, SYSTEM_ACTOR, reason="Purga programada")
        assert again["total"] == 0 and db.query(AuditLog).count() == before, "idempotente y sin ruido en la bitácora"
    assert "retention.purge" in audit_actions()
    print("OK T2: purga por tipo (borra tablas, anonimiza eventos, conserva alertas), vista previa, idempotente, auditada")


def test_t2_scheduler_wired() -> None:
    import inspect as _inspect

    from . import main as app_main

    src = _inspect.getsource(app_main.lifespan)
    assert "_retention_loop" in src and "retention_purge_interval_hours" in src
    print("OK T2: la purga programada está conectada al arranque del API (lifespan)")


# ------------------------------------------------------------------------------------------------ T4
def test_t4_false_alerts() -> None:
    def add(rule: str, conf: float | None, camera: int | None = None) -> str:
        with Session() as db:
            ev = Event(id=uuid.uuid4(), source="frigate_event", event_type="person", confidence=conf, camera_id=camera,
                       payload={}, started_at=NOW)
            db.add(ev)
            db.flush()
            al = Alert(id=uuid.uuid4(), event_id=ev.id, rule_triggered=rule, severity="high",
                       created_at=NOW - timedelta(hours=1))
            db.add(al)
            db.commit()
            return str(al.id)

    with Session() as db:
        db.add(AlertRule(name="intrusion", title="Intrusión", category="Personas", severity="high", profiles=[], enabled=True))
        db.commit()
    false_ids = [add("intrusion", c, 1) for c in (0.55, 0.62, 0.70, 0.72)]
    conf_ids = [add("intrusion", c, 1) for c in (0.81, 0.90)]
    add("intrusion", 0.60)  # sin revisar
    other = add("loitering", None)

    fb = lambda aid, body, who: client.put(f"/api/alerts/{aid}/feedback", json=body, headers=who)  # noqa: E731
    assert fb(false_ids[0], {"verdict": "false_positive"}, OPERATOR).status_code == 400, "falsa exige motivo"
    assert fb(false_ids[0], {"verdict": "tal vez", "reason": "motivo válido"}, OPERATOR).status_code == 400
    assert fb(false_ids[0], {"verdict": "false_positive", "reason": "Un árbol movido por el viento"}, VIEWER).status_code == 403
    assert fb(uuid.uuid4(), {"verdict": "confirmed"}, OPERATOR).status_code == 404
    for fid in false_ids:
        r = fb(fid, {"verdict": "false_positive", "reason": "Sombra de un árbol"}, OPERATOR)
        assert r.status_code == 200 and r.json()["verdict"] == "false_positive", r.text
    for cid in conf_ids:
        assert fb(cid, {"verdict": "confirmed"}, OPERATOR).status_code == 200
    assert fb(other, {"verdict": "false_positive", "reason": "Cámara movida"}, ADMIN).status_code == 200
    # Corregir un veredicto
    r = fb(conf_ids[0], {"verdict": "confirmed", "reason": "Confirmado por video"}, ADMIN)
    assert r.json()["marked_by"] == "user_admin"
    assert client.get(f"/api/alerts/{false_ids[1]}/feedback", headers=VIEWER).json()["reason"] == "Sombra de un árbol"
    assert client.get(f"/api/alerts/{add('x', 0.5)}/feedback", headers=VIEWER).json() is None
    assert audit_actions().count("alert.feedback") == 8

    rep = client.get("/api/reports/false-alerts?days=7", headers=VIEWER).json()
    rules = {r["rule"]: r for r in rep["rules"]}
    i = rules["intrusion"]
    assert (i["total"], i["false_positive"], i["confirmed"], i["unreviewed"]) == (7, 4, 2, 1), i
    assert i["false_rate_reviewed"] == round(4 / 6, 3) and i["reliable"] is False, "solo 6 revisadas: tasa poco fiable"
    assert i["title"] == "Intrusión" and i["top_cameras"] == [{"camera_id": 1, "false_positive": 4}]
    # confirmadas >= 0.81 -> umbral 0.81 evita las 4 falsas (0.55..0.72) sin perder ninguna confirmada
    assert i["threshold_suggestion"] == {"min_confidence": 0.81, "false_avoided": 4, "confirmed_lost": 0,
                                         "false_total_with_confidence": 4}
    assert rules["loitering"]["threshold_suggestion"] is None, "sin confirmadas no se inventa un umbral"
    assert rep["rules"][0]["rule"] == "intrusion", "la regla con más falsas va primero"
    assert rep["totals"]["false_positive"] == 5
    assert threshold_suggestion([0.9], [0.5]) is None, "si las falsas son más seguras que las confirmadas, no hay umbral útil"

    csv_resp = client.get("/api/reports/false-alerts?days=7&format=csv", headers=VIEWER)
    assert csv_resp.headers["content-type"].startswith("text/csv")
    lines = csv_resp.text.lstrip("﻿").splitlines()
    assert lines[0].startswith("regla,titulo,alertas,falsas")
    assert lines[1].startswith("intrusion,Intrusión,7,4,2,1,0.667,no,0.81"), lines[:2]
    assert client.get("/api/reports/false-alerts?days=0", headers=VIEWER).status_code == 422
    print("OK T4: marcar falsa/confirmada con motivo y bitácora; informe por regla con tasa, cámaras y umbral sugerido; CSV")


# ------------------------------------------------------------------------------------------------ T5
def test_t5_hourly_occupancy_math() -> None:
    from zoneinfo import ZoneInfo

    tz = ZoneInfo("America/El_Salvador")  # UTC-6
    day = datetime(2026, 12, 8, tzinfo=timezone.utc)
    s = [
        (day.replace(hour=14, minute=0), 10),  # 08:00 locales
        (day.replace(hour=14, minute=30), 20),
        (day.replace(hour=15, minute=0), 0),
        (day.replace(hour=18, minute=0), 6),  # 12:00 locales, y luego silencio de horas
    ]
    hours = {h["hour"]: h for h in hourly_occupancy(s, tz, now=day.replace(hour=23))}
    assert hours[8] == {"hour": 8, "avg_count": 15.0, "max_count": 20, "minutes_covered": 60.0}, hours[8]
    assert hours[9]["avg_count"] == 0.0 and hours[9]["minutes_covered"] == 30.0, "tras la muestra en 0 se sostiene 30 min máx."
    assert hours[12]["avg_count"] == 6.0 and hours[12]["minutes_covered"] == 30.0, "un silencio de horas no se rellena"
    assert 10 not in hours and 11 not in hours
    print("OK T5: aforo por hora ponderado por tiempo, en hora local, con tope de 30 min por muestra")


def test_t5_reports_api() -> None:
    base = (NOW - timedelta(days=1)).replace(hour=14, minute=0, second=0, microsecond=0)  # 08:00 hora local
    with Session() as db:
        db.query(ZoneOccupancyLog).delete()
        db.query(QueueStatsLog).delete()
        for minutes, count in ((0, 10), (30, 20), (60, 0)):
            db.add(ZoneOccupancyLog(zone_name="sala", count=count, object_label="person",
                                    recorded_at=base + timedelta(minutes=minutes)))
        db.add(ZoneOccupancyLog(zone_name="sala", count=3, object_label="car", recorded_at=base))
        for minute, length, wait in ((0, 4, 120), (1, 6, 200), (2, 2, None)):
            db.add(QueueStatsLog(zone_name="caja_1", length=length, oldest_wait_seconds=wait or 0, avg_wait_seconds=wait,
                                 recorded_at=base + timedelta(minutes=minute)))
        db.commit()

    occ = client.get("/api/reports/occupancy-hourly?days=7", headers=VIEWER).json()
    assert occ["timezone"] == "America/El_Salvador"
    sala = occ["zones"][0]
    assert sala["zone"] == "sala" and sala["hours"][0]["hour"] == 8 and sala["hours"][0]["avg_count"] == 15.0, sala
    assert sala["peak_hours"] == [8]
    q = client.get("/api/reports/queues-hourly?days=7&zone=caja_1", headers=VIEWER).json()["zones"][0]["hours"][0]
    assert q == {"hour": 8, "samples": 3, "avg_length": 4.0, "max_length": 6, "avg_wait_seconds": 160, "max_wait_seconds": 200}, q

    for url, header in (
        ("occupancy-hourly", "zona,hora,promedio_personas,maximo_personas,minutos_con_datos"),
        ("queues-hourly", "zona,hora,muestras,largo_promedio,largo_maximo,espera_promedio_seg,espera_maxima_seg"),
    ):
        resp = client.get(f"/api/reports/{url}?days=7&format=csv", headers=VIEWER)
        assert resp.status_code == 200 and "attachment" in resp.headers["content-disposition"]
        text_csv = resp.text.lstrip("﻿")
        assert text_csv.splitlines()[0] == header, text_csv
        for forbidden in ("placa", "plate", "rostro", "face", "imagen", "nombre"):
            assert forbidden not in text_csv.lower(), f"el reporte anónimo no debe contener '{forbidden}'"
    assert client.get("/api/reports/occupancy-hourly").status_code == 401
    assert client.get("/api/reports/occupancy-hourly?days=500", headers=VIEWER).status_code == 422
    print("OK T5: aforo/colas por hora y horas pico, CSV con solo columnas agregadas (sin datos de personas)")


# ------------------------------------------------------------------------------------------------ T6
CONFIG = {
    "cameras": {
        "entrada": {"ffmpeg": {"inputs": [{"path": f"rtsp://admin:SuperSecreto123@127.0.0.1:{FAKE_PORT}/stream1"}]}},
        "bodega": {"ffmpeg": {"inputs": [{"path": "rtsp://admin:OtraClave@127.0.0.1:1/stream1"}]}},
    },
    "detectors": {"cpu1": {"type": "cpu"}},
    "lpr": {"enabled": True},
    "face_recognition": {"enabled": False},
}
STATS = {"cameras": {"entrada": {"camera_fps": 5.0}, "bodega": {"camera_fps": 0.0}},
         "detectors": {"cpu1": {"inference_speed": 40}}}


def test_t6_doctor_unit() -> None:
    fake_pw = "SuperSecreto" + "123"  # valor inventado de prueba; se arma por partes para no parecer una credencial real
    assert dx.redact_url(f"rtsp://admin:{fake_pw}@10.0.0.5:554/s") == "rtsp://***@10.0.0.5:554/s"
    assert "SuperSecreto123" not in dx.redact_url(f"rtsp://admin:{fake_pw}@10.0.0.5/s?token=abc")
    status, detail = dx.rtsp_probe(f"rtsp://u:p@127.0.0.1:{FAKE_PORT}/x")
    assert status == dx.OK, detail
    status, detail = dx.rtsp_probe("rtsp://127.0.0.1:1/x", timeout=1)
    assert status == dx.FAIL, detail
    assert dx.rtsp_probe("http://x/")[0] == dx.SKIP

    flow = {c.id: c for c in dx.check_cameras_flow(CONFIG, STATS)}
    assert flow["cameras.flow"].status == dx.FAIL and flow["cameras.flow"].data["cameras_without_video"] == ["bodega"]
    assert dx.check_cameras_flow({"cameras": {}}, STATS)[0].status == dx.FAIL
    assert dx.check_detectors(CONFIG, STATS)[0].status == dx.WARN, "solo CPU → aviso"
    gpu = dx.check_detectors({"detectors": {"g": {"type": "tensorrt"}}}, {"detectors": {"g": {"inference_speed": 12}}})
    assert gpu[0].status == dx.OK

    priv = {c.id: c for c in dx.check_privacy_alignment(CONFIG, {})}
    assert priv["privacy.lpr"].status == dx.FAIL, "Frigate con placas encendido y sin registro → falla"
    assert priv["privacy.face_recognition"].status == dx.OK
    priv = {c.id: c for c in dx.check_privacy_alignment(CONFIG, {"lpr": True, "face_recognition": True})}
    assert priv["privacy.lpr"].status == dx.OK and priv["privacy.face_recognition"].status == dx.WARN

    assert dx.check_host_resources(4, 500)[0].status == dx.FAIL and dx.check_host_resources(12, 500)[0].status == dx.WARN
    assert dx.check_host_resources(16, 100)[1].status == dx.WARN and dx.check_host_resources(16, 900)[1].status == dx.OK
    sec = dx.check_env_secrets(
        {"JWT_SECRET": "changeme", "POSTGRES_PASSWORD": "vigilancia", "API_PORT": "8000"},
        lambda v: v in ("changeme", "vigilancia"),
    )[0]
    assert sec.status == dx.FAIL and sec.data["variables"] == ["JWT_SECRET", "POSTGRES_PASSWORD"]
    assert "changeme" not in sec.detail
    ports = dx.check_published_ports('ports:\n  - "5432:5432"\n  - "127.0.0.1:1883:1883"')[0]
    assert ports.detail.startswith("Abiertos al host: Postgres") and "MQTT" not in ports.detail
    assert dx.summarize([dx.Check("a", "a", dx.OK, ""), dx.Check("b", "b", dx.WARN, "")])["verdict"] == dx.WARN

    def boom(url):
        raise OSError("sin ruta")

    unreachable, _, _ = dx.check_frigate("http://frigate.invalido", fetch=boom)
    assert unreachable[0].status == dx.FAIL and "docker compose ps frigate" in unreachable[0].fix
    print("OK T6: comprobaciones unitarias (RTSP real contra socket local, fps 0, solo-CPU, privacidad vs Frigate, RAM/disco, secretos, puertos)")


def test_t6_doctor_api() -> None:
    assert client.get("/api/doctor", headers=OPERATOR).status_code == 403
    assert client.get("/api/doctor").status_code == 401
    original = dx.http_get_json
    answers = {"/api/version": "0.17.2-test", "/api/config": CONFIG, "/api/stats": STATS}
    dx.http_get_json = lambda url, timeout=4.0: answers[url[url.index("/api/"):]]
    try:
        with Session() as db:
            db.add(AlertRule(name="weapon_detected", title="Arma", category="Armas", severity="critical",
                             requires="Servicio weapon-detector con un modelo entrenado", profiles=[], enabled=True))
            db.commit()
        r = client.get("/api/doctor", headers=ADMIN)
        assert r.status_code == 200, r.text
        assert "SuperSecreto123" not in r.text and "OtraClave" not in r.text, "el informe nunca expone contraseñas RTSP"
        checks = {c["id"]: c for c in r.json()["checks"]}
        assert checks["db.connect"]["status"] == "ok" and checks["db.migrations"]["status"] == "ok"
        assert checks["frigate.reachable"]["status"] == "ok" and "0.17.2-test" in checks["frigate.reachable"]["detail"]
        assert checks["cameras.flow"]["status"] == "fail" and "bodega" in checks["cameras.flow"]["detail"]
        assert checks["rtsp.entrada"]["status"] == "ok" and checks["rtsp.bodega"]["status"] == "fail"
        assert checks["hardware.detector"]["status"] == "warn"
        assert checks["mqtt.reachable"]["status"] == "ok"
        assert checks["rules.models"]["status"] == "warn" and "weapon_detected" in checks["rules.models"]["detail"]
        assert checks["audit.chain"]["status"] == "ok"
        assert checks["site.profile"]["status"] == "warn"
        assert checks["retention.schedule"]["status"] == "ok"
        # lpr está activo en el registro (test T3) y encendido en la config simulada → coherente
        assert checks["privacy.lpr"]["status"] == "ok", checks["privacy.lpr"]
        assert r.json()["summary"]["verdict"] == "fail" and "scripts/doctor.py" in r.json()["not_covered"]

        # Migración 013 sin aplicar → el doctor lo dice y da el comando
        with engine.begin() as conn:
            conn.execute(text("DROP TABLE alert_feedback"))
        miss = {c["id"]: c for c in client.get("/api/doctor", headers=ADMIN).json()["checks"]}["db.migrations"]
        assert miss["status"] == "fail" and "alert_feedback" in miss["detail"] and "013_alert_feedback.sql" in miss["fix"]
        Base.metadata.create_all(engine)
    finally:
        dx.http_get_json = original
    # Frigate caído: el informe igual responde, con el fallo explicado
    down = client.get("/api/doctor", headers=ADMIN)
    assert down.status_code == 200
    fr = {c["id"]: c for c in down.json()["checks"]}["frigate.reachable"]
    assert fr["status"] == "fail" and fr["fix"]
    print("OK T6: GET /api/doctor (solo admin) cubre BD/migraciones, Frigate, cámaras, RTSP, MQTT, reglas sin modelo, auditoría; sin contraseñas")


def test_listas_con_identificadores_uuid() -> None:
    """Regresión hallada con el escenario simulado: Postgres entrega los ids como uuid.UUID y las pantallas de
    alertas/eventos respondían 500 (Pydantic 2 no convierte UUID a str). El orquestador real escribe así."""
    with Session() as db:
        cam = Camera(frigate_name="cam_uuid", display_name="Cámara UUID")
        db.add(cam)
        db.flush()
        ev = Event(id=uuid.uuid4(), source="frigate_event", event_type="person", severity="high", camera_id=cam.id,
                   payload={}, started_at=NOW)
        db.add(ev)
        db.flush()
        al = Alert(id=uuid.uuid4(), event_id=ev.id, rule_triggered="presence_after_hours", severity="high",
                   status="sent", channels_notified=[], created_at=NOW)
        db.add(al)
        db.commit()
        alert_id, event_id, al_uuid = str(al.id), str(ev.id), al.id
    r = client.get("/api/alerts?limit=500", headers=VIEWER)
    assert r.status_code == 200, r.text[:300]
    assert any(a["id"] == alert_id and a["event_id"] == event_id for a in r.json())
    assert client.get(f"/api/alerts/{alert_id}", headers=VIEWER).status_code == 200
    r = client.get("/api/events?limit=50", headers=VIEWER)
    assert r.status_code == 200, r.text[:300]
    assert any(e["id"] == event_id for e in r.json())
    with Session() as db:  # (el POST de notas depende del DEFAULT now() de Postgres; aquí se inserta con fecha)
        db.add(IncidentNote(id=uuid.uuid4(), alert_id=al_uuid, author_id=None, note="Revisado en sitio", created_at=NOW))
        db.commit()
    r = client.get(f"/api/alerts/{alert_id}/notes", headers=VIEWER)
    assert r.status_code == 200 and r.json()[0]["alert_id"] == alert_id, r.text[:300]
    print("OK: alertas, eventos y notas se listan con identificadores UUID (como los escribe el orquestador)")


def test_final_audit_chain() -> None:
    with Session() as db:
        report = verify_chain(db, AUDIT_KEY)
        assert report.ok, report
    print(f"OK: la cadena de auditoría sigue íntegra tras todas las operaciones ({report.entries} entradas)")


if __name__ == "__main__":
    test_t1_frigate_defaults_off()
    test_t1_wizard_and_gate()
    test_t3_plates()
    test_t3_faces()
    test_t2_retention()
    test_t2_scheduler_wired()
    test_t4_false_alerts()
    test_t5_hourly_occupancy_math()
    test_t5_reports_api()
    test_t6_doctor_unit()
    test_t6_doctor_api()
    test_listas_con_identificadores_uuid()
    test_final_audit_chain()
    print("\nTodos los self-tests de la ola 1 pasaron.")
