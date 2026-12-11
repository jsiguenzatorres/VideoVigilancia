"""Self-test de /api/site/profile, /api/alert-rules y /api/audit-log contra
SQLite en memoria (sin Postgres). Corre desde services/api-backend con:
    PYTHONPATH=../common python -m app.selftest_rules_audit

SQLite no tiene los triggers de solo inserción de 003_alert_rules_audit.sql:
aquí se prueba justamente la segunda barrera, la cadena HMAC (cambios hechos
"por debajo" de la API tienen que ser detectados por /api/audit-log/verify)."""

from __future__ import annotations

import os
import uuid

os.environ.update(
    JWT_SECRET="selftest-jwt-secret-0123456789",
    AUDIT_HMAC_KEY="selftest-audit-key-0123456789",
    DATABASE_URL="sqlite://",
)

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from .audit import verify_chain  # noqa: E402
from .db import get_db  # noqa: E402
from .main import app  # noqa: E402
from .models import AlertRule, AuditLog, Base, Camera, QueueStatsLog  # noqa: E402
from .security.jwt import create_access_token  # noqa: E402

ALL = ["transporte_publico", "centro_educativo", "cooperativa_banco", "casa_habitacion", "tienda", "negocio", "otro"]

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


def seed() -> None:
    with Session() as db:
        db.add_all(
            [
                AlertRule(name="panic_button", title="Botón de pánico", category="Emergencia", severity="critical",
                          locked=True, profiles=ALL, enabled=True),
                AlertRule(name="weapon_detected", title="Arma detectada", category="Armas", severity="critical",
                          profiles=["centro_educativo", "tienda"], enabled=True),
                AlertRule(name="face_blacklist_match", title="Lista negra", category="Personas", severity="high",
                          profiles=["transporte_publico"], enabled=True),
                AlertRule(name="audio_risk_high", title="Audio de riesgo", category="Audio", severity="high",
                          profiles=["tienda"], enabled=True),
                AlertRule(name="presence_after_hours", title="Presencia fuera de horario", category="Personas",
                          severity="high", profiles=["tienda"], enabled=True, uses_operating_hours=True),
            ]
        )
        db.add(Camera(frigate_name="cajero", display_name="Cajero 24h"))
        db.commit()


def auth(role: str) -> dict:
    return {"Authorization": "Bearer " + create_access_token(str(uuid.uuid4()), f"user_{role}", role)}


ADMIN, OPERATOR, VIEWER = auth("admin"), auth("operator"), auth("viewer")


def rules_by_name() -> dict:
    return {r["name"]: r for r in client.get("/api/alert-rules", headers=VIEWER).json()}


def audit_count() -> int:
    with Session() as db:
        return db.query(AuditLog).count()


def test_initial_state_has_no_profile() -> None:
    profile = client.get("/api/site/profile", headers=VIEWER).json()
    assert profile["business_type"] is None and profile["business_type_label"] is None
    counts = {t["id"]: t["recommended_count"] for t in profile["business_types"]}
    assert counts["tienda"] == 4 and counts["transporte_publico"] == 2 and counts["otro"] == 1, counts
    rules = rules_by_name()
    assert all(r["enabled"] and r["recommended"] is None and not r["customized"] for r in rules.values())
    print("OK: sin tipo elegido todo está activo y nada figura como 'personalizado'")


def test_only_admin_can_change() -> None:
    body = {"business_type": "tienda", "reason": "configuración inicial"}
    assert client.put("/api/site/profile", json=body, headers=OPERATOR).status_code == 403
    assert client.put("/api/site/profile", json=body, headers=VIEWER).status_code == 403
    assert client.patch("/api/alert-rules/weapon_detected", json={"enabled": False, "reason": "prueba larga"},
                        headers=OPERATOR).status_code == 403
    assert client.get("/api/audit-log", headers=OPERATOR).status_code == 403
    assert client.get("/api/audit-log/verify", headers=VIEWER).status_code == 403
    assert client.get("/api/audit-log").status_code == 401
    assert audit_count() == 0
    print("OK: operador/viewer no pueden cambiar ni leer la bitácora; sin token = 401")


def test_apply_profile() -> None:
    bad_type = client.put("/api/site/profile", json={"business_type": "nave_espacial", "reason": "motivo válido"},
                          headers=ADMIN)
    assert bad_type.status_code == 400 and isinstance(bad_type.json()["detail"], str)
    no_reason = client.put("/api/site/profile", json={"business_type": "centro_educativo"}, headers=ADMIN)
    assert no_reason.status_code == 400 and "motivo" in no_reason.json()["detail"]
    assert audit_count() == 0, "los intentos rechazados no dejan entradas"

    ok = client.put("/api/site/profile", json={"business_type": "centro_educativo", "reason": "Colegio piloto"},
                    headers=ADMIN)
    assert ok.status_code == 200, ok.text
    assert ok.json()["business_type_label"] == "Centro educativo" and ok.json()["applied_by"] == "user_admin"

    rules = rules_by_name()
    assert rules["panic_button"]["enabled"], "las bloqueadas siempre quedan activas"
    assert rules["weapon_detected"]["enabled"] and rules["weapon_detected"]["recommended"] is True
    assert not rules["face_blacklist_match"]["enabled"] and rules["face_blacklist_match"]["recommended"] is False
    assert not rules["audio_risk_high"]["enabled"]
    assert not any(r["customized"] for r in rules.values())

    entry = client.get("/api/audit-log", headers=ADMIN).json()[0]
    assert entry["action"] == "profile.applied" and entry["reason"] == "Colegio piloto"
    assert entry["new_value"] == {
        "business_type": "centro_educativo", "enabled": [], "disabled": ["audio_risk_high", "face_blacklist_match", "presence_after_hours"],
    }, entry
    assert entry["old_value"] == {"business_type": None}
    print("OK: aplicar perfil activa/desactiva según la sugerencia y lo registra con el detalle")


def test_toggle_rules() -> None:
    before = audit_count()
    no_reason = client.patch("/api/alert-rules/weapon_detected", json={"enabled": False}, headers=ADMIN)
    assert no_reason.status_code == 400 and "motivo" in no_reason.json()["detail"]
    short = client.patch("/api/alert-rules/weapon_detected", json={"enabled": False, "reason": "no"}, headers=ADMIN)
    assert short.status_code == 400
    assert client.patch("/api/alert-rules/panic_button", json={"enabled": False, "reason": "quiero probar"},
                        headers=ADMIN).status_code == 409, "una regla bloqueada no se desactiva"
    assert client.patch("/api/alert-rules/no_existe", json={"enabled": True}, headers=ADMIN).status_code == 404
    assert audit_count() == before, "ningún intento rechazado deja rastro ni cambia estado"
    assert rules_by_name()["weapon_detected"]["enabled"]

    off = client.patch("/api/alert-rules/weapon_detected",
                       json={"enabled": False, "reason": "Sin modelo entrenado todavía"}, headers=ADMIN)
    assert off.status_code == 200 and off.json()["enabled"] is False and off.json()["customized"] is True
    on = client.patch("/api/alert-rules/audio_risk_high", json={"enabled": True}, headers=ADMIN)
    assert on.status_code == 200 and on.json()["enabled"] and on.json()["customized"], "activar no exige motivo"
    assert audit_count() == before + 2

    again = client.patch("/api/alert-rules/audio_risk_high", json={"enabled": True}, headers=ADMIN)
    assert again.status_code == 200 and audit_count() == before + 2, "sin cambio real no se registra nada"

    log = client.get("/api/audit-log", headers=ADMIN).json()
    assert [e["action"] for e in log[:2]] == ["rule.enabled", "rule.disabled"], "más reciente primero"
    assert log[1]["target"] == "rule:weapon_detected" and log[1]["reason"] == "Sin modelo entrenado todavía"
    assert log[1]["old_value"] == {"enabled": True}
    only = client.get("/api/audit-log?action=rule.disabled", headers=ADMIN).json()
    assert len(only) == 1 and only[0]["target"] == "rule:weapon_detected"
    assert len(client.get("/api/audit-log?limit=1&offset=1", headers=ADMIN).json()) == 1
    print("OK: desactivar exige motivo, bloqueadas → 409, rechazos sin rastro, sin-cambio no se registra")


def test_chain_verifies_and_detects_tampering() -> None:
    report = client.get("/api/audit-log/verify", headers=ADMIN).json()
    total = audit_count()
    assert report["ok"] and report["entries"] == total and report["first_invalid_id"] is None, report
    assert report["head_hash"] == client.get("/api/audit-log", headers=ADMIN).json()[0]["entry_hash"]

    with Session() as db:
        assert not verify_chain(db, "otra-clave-distinta").ok, "sin la clave real no se puede validar/recalcular"

    def tamper(sql: str, params: dict, expect_id: int, label: str) -> None:
        with engine.begin() as conn:
            conn.execute(text(sql), params)
        result = client.get("/api/audit-log/verify", headers=ADMIN).json()
        assert not result["ok"] and result["first_invalid_id"] == expect_id, (label, result)

    with Session() as db:
        first = db.query(AuditLog).order_by(AuditLog.id).first()
        second = db.query(AuditLog).order_by(AuditLog.id).offset(1).first()

    def set_column(column: str, value, row_id: int) -> None:
        with engine.begin() as conn:
            conn.execute(text(f"UPDATE audit_log SET {column} = :v WHERE id = :i"), {"v": value, "i": row_id})

    def verify() -> dict:
        return client.get("/api/audit-log/verify", headers=ADMIN).json()

    set_column("reason", "editado a escondidas", first.id)
    result = verify()
    assert not result["ok"] and result["first_invalid_id"] == first.id, result
    set_column("reason", first.reason, first.id)
    assert verify()["ok"], "restaurado el valor original vuelve a validar"

    set_column("actor_username", "otro", second.id)
    result = verify()
    assert not result["ok"] and result["first_invalid_id"] == second.id, result
    set_column("actor_username", second.actor_username, second.id)

    with engine.begin() as conn:
        conn.execute(text("DELETE FROM audit_log WHERE id = :i"), {"i": second.id})
    result = verify()
    assert not result["ok"] and result["first_invalid_id"] == second.id + 1, result
    print("OK: verify valida la cadena y detecta edición, cambio de autor y borrado intermedio")


HOURS = {"timezone": "America/El_Salvador", "closed_dates": ["2026-12-25", "2026-12-01/2027-01-15"],
         "windows": [{"days": ["fri", "mon", "tue"], "start": "06:30", "end": "17:30"}], "reason": "Horario del colegio"}


def test_operating_hours() -> None:
    before = audit_count()
    empty = client.get("/api/site/hours", headers=VIEWER).json()
    assert empty == {"configured": False, "timezone": None, "windows": [], "closed_dates": []}
    assert client.put("/api/site/hours", json=HOURS, headers=OPERATOR).status_code == 403
    assert client.post("/api/site/hours/clear", json={"reason": "no debería"}, headers=VIEWER).status_code == 403

    for bad, fragment in (
        ({**HOURS, "windows": [{"days": ["mon"], "start": "08:00", "end": "08:00"}]}, "ambigua"),
        ({**HOURS, "windows": [{"days": ["lun"], "start": "08:00", "end": "09:00"}]}, "días inválidos"),
        ({**HOURS, "windows": [{"days": [], "start": "08:00", "end": "09:00"}]}, "al menos un día"),
        ({**HOURS, "windows": [{"days": ["mon"], "start": "8am", "end": "09:00"}]}, "hora inválida"),
        ({**HOURS, "windows": []}, "al menos una ventana"),
        ({**HOURS, "timezone": "Marte/Olimpo"}, "zona horaria desconocida"),
        ({**HOURS, "closed_dates": ["25-12-2026"]}, "closed_dates"),
    ):
        r = client.put("/api/site/hours", json=bad, headers=ADMIN)
        assert r.status_code == 400 and fragment in r.json()["detail"], (fragment, r.status_code, r.text)
    no_reason = client.put("/api/site/hours", json={**HOURS, "reason": None}, headers=ADMIN)
    assert no_reason.status_code == 400 and "motivo" in no_reason.json()["detail"]
    assert audit_count() == before, "los rechazos no dejan rastro"

    ok = client.put("/api/site/hours", json=HOURS, headers=ADMIN)
    assert ok.status_code == 200, ok.text
    assert ok.json()["configured"] and ok.json()["windows"][0]["days"] == ["mon", "tue", "fri"], "días en orden de semana"
    assert client.get("/api/site/hours", headers=VIEWER).json() == ok.json()
    assert audit_count() == before + 1
    entry = client.get("/api/audit-log?action=hours.updated", headers=ADMIN).json()[0]
    assert entry["target"] == "site:hours" and entry["old_value"] is None and entry["reason"] == "Horario del colegio"
    assert entry["new_value"]["timezone"] == "America/El_Salvador"

    same = client.put("/api/site/hours", json=HOURS, headers=ADMIN)
    assert same.status_code == 200 and audit_count() == before + 1, "sin cambio real no se registra"

    changed = {**HOURS, "windows": [{"days": ["mon"], "start": "07:00", "end": "16:00"}], "reason": "Ajuste de horario"}
    assert client.put("/api/site/hours", json=changed, headers=ADMIN).status_code == 200
    upd = client.get("/api/audit-log?action=hours.updated", headers=ADMIN).json()[0]
    assert upd["old_value"]["windows"][0]["start"] == "06:30" and upd["new_value"]["windows"][0]["start"] == "07:00"

    assert client.post("/api/site/hours/clear", json={}, headers=ADMIN).status_code == 400, "quitar exige motivo"
    cleared = client.post("/api/site/hours/clear", json={"reason": "El cliente cambia de local"}, headers=ADMIN)
    assert cleared.status_code == 200 and cleared.json()["configured"] is False
    last = client.get("/api/audit-log", headers=ADMIN).json()[0]
    assert last["action"] == "hours.cleared" and last["new_value"] is None and last["old_value"]["windows"]
    count = audit_count()
    assert client.post("/api/site/hours/clear", json={"reason": "otra vez"}, headers=ADMIN).status_code == 200
    assert audit_count() == count, "quitar un horario que no existe no registra nada"
    print("OK: horario de operación (validación, roles, motivo obligatorio, sin-cambio, quitar, bitácora)")


def test_camera_flag_is_audited() -> None:
    cams = client.get("/api/cameras", headers=VIEWER).json()
    cam = next(c for c in cams if c["frigate_name"] == "cajero")
    assert cam["monitor_after_hours"] is True, "por defecto las cámaras vigilan fuera de horario"
    before = audit_count()

    assert client.put(f"/api/cameras/{cam['id']}", json={"monitor_after_hours": False}, headers=VIEWER).status_code == 403
    r = client.put(f"/api/cameras/{cam['id']}", json={"monitor_after_hours": False, "location": "Sucursal centro"},
                   headers=OPERATOR)
    assert r.status_code == 200 and r.json()["monitor_after_hours"] is False
    entry = client.get("/api/audit-log?action=camera.updated", headers=ADMIN).json()[0]
    assert entry["target"] == "camera:cajero" and entry["actor_username"] == "user_operator"
    assert entry["old_value"] == {"monitor_after_hours": True, "location": None}
    assert entry["new_value"] == {"monitor_after_hours": False, "location": "Sucursal centro"}
    assert audit_count() == before + 1

    client.put(f"/api/cameras/{cam['id']}", json={"monitor_after_hours": False}, headers=OPERATOR)
    assert audit_count() == before + 1, "reenviar el mismo valor no registra nada"
    print("OK: cambios en cámaras (incluida 'fuera de horario') quedan en la bitácora, solo si hay cambio real")


def test_rules_expose_hours_dependency() -> None:
    rules = rules_by_name()
    assert rules["presence_after_hours"]["uses_operating_hours"] is True
    assert rules["weapon_detected"]["uses_operating_hours"] is False
    print("OK: el catálogo expone qué reglas dependen del horario de operación")


def test_queue_endpoints() -> None:
    from datetime import datetime, timedelta, timezone

    t0 = datetime(2026, 9, 22, 10, 0, tzinfo=timezone.utc)
    with Session() as db:
        for i in range(5):  # caja_1: 5 muestras, la más reciente = 4 en cola
            db.add(QueueStatsLog(zone_name="caja_1", length=i, oldest_wait_seconds=60 * i, avg_wait_seconds=None if i == 0 else 100 + i,
                                 served_recent=i, max_length=8, max_wait_seconds=600, recorded_at=t0 + timedelta(minutes=i)))
        db.add(QueueStatsLog(zone_name="ventanilla", length=2, oldest_wait_seconds=30, avg_wait_seconds=45, served_recent=7,
                             max_length=None, max_wait_seconds=None, recorded_at=t0))
        db.commit()

    assert client.get("/api/queue").status_code == 401
    latest = client.get("/api/queue", headers=VIEWER).json()
    assert [z["zone_name"] for z in latest] == ["caja_1", "ventanilla"], "una fila por zona, ordenadas"
    caja = latest[0]
    assert (caja["length"], caja["oldest_wait_seconds"], caja["avg_wait_seconds"], caja["served_recent"]) == (4, 240, 104, 4), caja
    assert (caja["max_length"], caja["max_wait_seconds"]) == (8, 600)
    assert latest[1]["max_length"] is None and latest[1]["max_wait_seconds"] is None, "criterio desactivado = null"

    hist = client.get("/api/queue/caja_1/history?limit=3", headers=OPERATOR).json()
    assert [h["length"] for h in hist] == [4, 3, 2], "más reciente primero, respeta limit"
    assert client.get("/api/queue/no_existe/history", headers=VIEWER).json() == []
    assert client.get("/api/queue/caja_1/history?limit=0", headers=VIEWER).status_code == 422
    print("OK: /api/queue (última muestra por zona) y /history (más reciente primero)")


if __name__ == "__main__":
    seed()
    test_initial_state_has_no_profile()
    test_only_admin_can_change()
    test_apply_profile()
    test_toggle_rules()
    test_operating_hours()
    test_camera_flag_is_audited()
    test_rules_expose_hours_dependency()
    test_queue_endpoints()
    test_chain_verifies_and_detects_tampering()
    print("\nTodos los self-tests pasaron.")
