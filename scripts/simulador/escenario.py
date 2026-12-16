"""Escenario simulado: una tienda con 4 cámaras ficticias (entrada, bodega, estacionamiento, caja).

Qué hace
  1. Levanta (modo nativo, sin Docker) un broker MQTT local, el api-backend y el alert-orchestrator REALES del
     proyecto, con una base SQLite temporal.
  2. Publica por MQTT, con el formato documentado de Frigate (frigate/events, frigate/reviews) y el de los
     detectores propios, lo que "verían" las cuatro cámaras.
  3. Verifica por la API que salieron las alertas esperadas (y que NO salieron las que no debían), y recorre los
     flujos de la ola 1: privacidad, falsa alerta, informe, retención, diagnóstico.

Qué NO prueba: Frigate, la detección real de personas/placas/rostros, el video ni las cámaras. Los eventos son
inventados por este script (no vienen de imágenes). Sirve para comprobar lo que pasa DESPUÉS de que Frigate
detecta algo: reglas, alertas, API, panel, privacidad y retención.

Uso
  python scripts/simulador/escenario.py                  # corre todo y verifica (sale 1 si algo falla)
  python scripts/simulador/escenario.py --mantener       # al terminar deja API y orquestador vivos (panel: ver docs)
  python scripts/simulador/escenario.py --api http://localhost:8000 --mqtt localhost:1883 --token-env TOKEN_ADMIN
        # contra un stack de Docker ya levantado (omite los pasos que necesitan la base directa); el broker de
        # Docker exige usuario: toma MQTT_USERNAME y MQTT_PASSWORD del entorno, como los servicios

Requiere (en el entorno de Python): paho-mqtt, amqtt, y las dependencias de services/api-backend y
services/alert-orchestrator (ver sus requirements.txt)."""

from __future__ import annotations

import argparse
import json
import os
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import paho.mqtt.client as mqtt

RAIZ = Path(__file__).resolve().parents[2]
PY = sys.executable
TZ_SITIO = "America/El_Salvador"
CAMARAS = {
    "entrada": "Entrada principal",
    "bodega": "Bodega",
    "estacionamiento": "Estacionamiento",
    "caja": "Caja",
}
PLACA_VIGILADA = "P123456"
PLACA_VISITANTE = "P777888"

resultados: list[tuple[bool, str]] = []


def verificar(condicion: bool, texto: str) -> bool:
    resultados.append((bool(condicion), texto))
    print(("  OK    " if condicion else "  FALLA ") + texto, flush=True)
    return bool(condicion)


# ---------------------------------------------------------------------------------------------------------
# Infraestructura (modo nativo)
# ---------------------------------------------------------------------------------------------------------
def puerto_abierto(host: str, puerto: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex((host, puerto)) == 0


def esperar(cond, segundos: float, que: str) -> bool:
    fin = time.time() + segundos
    while time.time() < fin:
        try:
            if cond():
                return True
        except Exception:  # noqa: BLE001
            pass
        time.sleep(0.4)
    print(f"  (no apareció a tiempo: {que})", flush=True)
    return False


class Nativo:
    def __init__(self, trabajo: Path, puerto_mqtt: int, puerto_api: int):
        self.trabajo, self.puerto_mqtt, self.puerto_api = trabajo, puerto_mqtt, puerto_api
        self.procesos: list[subprocess.Popen] = []
        self.db = trabajo / "escenario.sqlite"
        self.env_base = {
            **os.environ,
            "PYTHONUTF8": "1",
            "JWT_SECRET": "escenario-jwt-" + uuid.uuid4().hex,
            "AUDIT_HMAC_KEY": "escenario-audit-" + uuid.uuid4().hex,
            "DATABASE_URL": "sqlite:///" + self.db.as_posix(),
            "MQTT_HOST": "127.0.0.1",
            "MQTT_PORT": str(puerto_mqtt),
            "FRIGATE_URL": "http://127.0.0.1:59999",  # no hay Frigate: el diagnóstico debe decirlo
            "RETENTION_PURGE_INTERVAL_HOURS": "0",
        }

    def _lanzar(self, nombre: str, args: list[str], env_extra: dict, cwd: Path | None = None) -> subprocess.Popen:
        log = open(self.trabajo / f"{nombre}.log", "w", encoding="utf-8")  # noqa: SIM115
        p = subprocess.Popen(args, cwd=cwd, env={**self.env_base, **env_extra}, stdout=log, stderr=subprocess.STDOUT)
        self.procesos.append(p)
        return p

    def arrancar(self) -> None:
        if not puerto_abierto("127.0.0.1", self.puerto_mqtt):
            self._lanzar("broker", [PY, str(RAIZ / "scripts/simulador/broker_local.py"), str(self.puerto_mqtt)], {})
            assert esperar(lambda: puerto_abierto("127.0.0.1", self.puerto_mqtt), 20, "broker MQTT")
        subprocess.run([PY, str(RAIZ / "scripts/simulador/sembrar.py"), str(self.trabajo)],
                       env=self.env_base, check=True, capture_output=True)
        pp = os.pathsep.join([str(RAIZ / "services/api-backend"), str(RAIZ / "services/common")])
        self._lanzar("api", [PY, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(self.puerto_api),
                             "--log-level", "warning"], {"PYTHONPATH": pp}, cwd=RAIZ / "services/api-backend")
        assert esperar(lambda: http("GET", f"http://127.0.0.1:{self.puerto_api}/health")[0] == 200, 40, "API")
        po = os.pathsep.join([str(RAIZ / "services/alert-orchestrator"), str(RAIZ / "services/common")])
        self._lanzar("orquestador", [PY, "-m", "app.main"],
                     {"PYTHONPATH": po, "RULES_PATH": str(RAIZ / "services/alert-orchestrator/app/rules/rules.yml")},
                     cwd=RAIZ / "services/alert-orchestrator")
        assert esperar(lambda: "Conectado a MQTT" in (self.trabajo / "orquestador.log").read_text(encoding="utf-8"),
                       40, "orquestador conectado a MQTT")

    def parar(self) -> None:
        for p in self.procesos:
            p.terminate()
        for p in self.procesos:
            try:
                p.wait(timeout=8)
            except subprocess.TimeoutExpired:
                p.kill()

    def sql(self, consulta: str, params: tuple = ()) -> list[tuple]:
        con = sqlite3.connect(self.db, timeout=15)
        try:
            cur = con.execute(consulta, params)
            filas = cur.fetchall()
            con.commit()
            return filas
        finally:
            con.close()


# ---------------------------------------------------------------------------------------------------------
# HTTP y MQTT
# ---------------------------------------------------------------------------------------------------------
def http(metodo: str, url: str, cuerpo: dict | None = None, token: str | None = None) -> tuple[int, object]:
    datos = json.dumps(cuerpo).encode() if cuerpo is not None else None
    req = urllib.request.Request(url, data=datos, method=metodo)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            crudo = r.read().decode("utf-8", errors="replace")
            return r.status, (json.loads(crudo) if crudo[:1] in "[{" else crudo)
    except urllib.error.HTTPError as e:
        crudo = e.read().decode("utf-8", errors="replace")
        try:
            return e.code, json.loads(crudo)
        except json.JSONDecodeError:
            return e.code, crudo


class Camaras:
    """Publica lo que 'verían' las cámaras. Formatos: frigate/events y frigate/reviews según la documentación
    pública de Frigate; el resto, el contrato de docs/mqtt-contract.md."""

    def __init__(self, host: str, puerto: int, usuario: str = "", clave: str = ""):
        self.c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="simulador-" + uuid.uuid4().hex[:6])
        if usuario:  # el Mosquitto de Docker exige usuario y contraseña (allow_anonymous false)
            self.c.username_pw_set(usuario, clave)
        conectado = threading.Event()
        self.c.on_connect = lambda c, u, f, rc, p=None: conectado.set() if not rc.is_failure else None
        self.c.connect(host, puerto)
        self.c.loop_start()
        if not conectado.wait(10):
            self.cerrar()
            raise SystemExit(f"El broker MQTT {host}:{puerto} rechazó la conexión (¿faltan MQTT_USERNAME/MQTT_PASSWORD?)")

    def cerrar(self) -> None:
        self.c.loop_stop()
        self.c.disconnect()

    def _pub(self, topic: str, payload) -> None:
        texto = payload if isinstance(payload, str) else json.dumps(payload)
        self.c.publish(topic, texto, qos=1).wait_for_publish(5)

    @staticmethod
    def _objeto(camara: str, etiqueta: str, zona: str, **extra) -> dict:
        t = time.time()
        base = {
            "id": f"{t:.6f}-{uuid.uuid4().hex[:6]}", "camera": camara, "frame_time": t, "label": etiqueta,
            "sub_label": None, "top_score": 0.82, "false_positive": False, "start_time": t, "end_time": None,
            "score": 0.78, "box": [412, 133, 560, 290], "area": 21800, "ratio": 0.9, "region": [380, 100, 600, 320],
            "stationary": False, "motionless_count": 0, "position_changes": 1, "current_zones": [zona],
            "entered_zones": [zona], "has_clip": True, "has_snapshot": True, "attributes": {},
            "current_attributes": [], "pending_loitering": False,
        }
        base.update(extra)
        return base

    def frigate_evento(self, camara: str, etiqueta: str, zona: str, **extra) -> None:
        obj = self._objeto(camara, etiqueta, zona, **extra)
        self._pub("frigate/events", {"type": "new", "before": {**obj, "top_score": 0.5}, "after": obj})

    def frigate_review(self, camara: str, nivel: int, severidad: str = "alert") -> None:
        t = time.time()
        self._pub("frigate/reviews", {"type": "new", "before": {}, "after": {
            "id": f"{t:.6f}-rev{uuid.uuid4().hex[:4]}", "camera": camara, "start_time": t, "end_time": None,
            "severity": severidad, "thumb_path": "/media/frigate/clips/review/x.webp",
            "data": {"cameras": [camara], "objects": ["person"], "zones": [], "audio": [],
                     "detections": [uuid.uuid4().hex[:8]]},
            "metadata": {"title": "Persona merodeando", "scene": "Una persona camina frente a la puerta.",
                         "confidence": 0.8, "potential_threat_level": nivel}}})

    def frigate_disponible(self, estado: str) -> None:
        self._pub("frigate/available", estado)

    def detector(self, servicio: str, camara: str, tipo: str, carga: dict) -> None:
        self._pub(f"vigilancia/{servicio}/{camara}/{tipo}", carga)

    def ahora(self) -> str:
        return datetime.now(timezone.utc).isoformat()


# ---------------------------------------------------------------------------------------------------------
# Escenario
# ---------------------------------------------------------------------------------------------------------
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default=None, help="URL de una API ya levantada (omite el modo nativo)")
    ap.add_argument("--mqtt", default=None, help="host:puerto de un broker ya levantado")
    ap.add_argument("--token-env", default="TOKEN_ADMIN", help="variable de entorno con un token de administrador")
    ap.add_argument("--mantener", action="store_true", help="no apagar API/orquestador al terminar (modo nativo)")
    ap.add_argument("--puerto-api", type=int, default=8000)
    ap.add_argument("--puerto-mqtt", type=int, default=18830)
    a = ap.parse_args()

    nativo: Nativo | None = None
    if a.api:
        api, token = a.api.rstrip("/"), os.environ.get(a.token_env, "")
        host, _, p = (a.mqtt or "localhost:1883").partition(":")
        mqtt_host, mqtt_puerto = host, int(p or 1883)
        if not token:
            print(f"Falta el token de administrador en la variable {a.token_env}.")
            return 2
    else:
        trabajo = Path(tempfile.mkdtemp(prefix="escenario-videovigilancia-"))
        nativo = Nativo(trabajo, a.puerto_mqtt, a.puerto_api)
        print(f"Carpeta de trabajo (logs y base): {trabajo}", flush=True)
        nativo.arrancar()
        api, mqtt_host, mqtt_puerto = f"http://127.0.0.1:{a.puerto_api}", "127.0.0.1", a.puerto_mqtt
        token = (trabajo / "token_admin.txt").read_text().strip()

    def get(ruta):  # noqa: ANN001
        return http("GET", api + ruta, token=token)

    def enviar(metodo, ruta, cuerpo=None):  # noqa: ANN001
        return http(metodo, api + ruta, cuerpo, token)

    # Contra un stack de Docker la base ya puede tener alertas (p. ej. service_offline de un detector sin
    # modelo): se cuentan solo las creadas durante esta corrida.
    inicio = datetime.now(timezone.utc) - timedelta(seconds=2)

    def alertas() -> list[dict]:
        _, lista = get("/api/alerts?limit=500")
        if not isinstance(lista, list):
            return []
        def creada(x: dict) -> datetime:
            t = datetime.fromisoformat(x["created_at"])
            return t if t.tzinfo else t.replace(tzinfo=timezone.utc)  # SQLite (modo nativo) la entrega sin zona

        return [x for x in lista if creada(x) >= inicio]

    def hay(regla: str, minimo: int = 1) -> bool:
        return sum(1 for x in alertas() if x["rule_triggered"] == regla) >= minimo

    cam = Camaras(mqtt_host, mqtt_puerto, os.environ.get("MQTT_USERNAME", ""), os.environ.get("MQTT_PASSWORD", ""))
    try:
        # ---------------------------------------------------------------- 1. Configuración del sitio
        print("\n[1] Configuración del sitio (por la API, como lo haría el administrador)")
        for frigate_name, nombre in CAMARAS.items():
            enviar("POST", "/api/cameras", {"frigate_name": frigate_name, "display_name": nombre})
        ahora_local = datetime.now(ZoneInfo(TZ_SITIO))
        ini = (ahora_local + timedelta(hours=3)).strftime("%H:%M")
        fin = (ahora_local + timedelta(hours=4)).strftime("%H:%M")
        st, r = enviar("PUT", "/api/site/hours", {
            "timezone": TZ_SITIO, "reason": "Escenario simulado: horario de operación lejos de la hora actual",
            "windows": [{"days": ["mon", "tue", "wed", "thu", "fri", "sat", "sun"], "start": ini, "end": fin}]})
        verificar(st == 200, f"horario de operación guardado (ahora estamos FUERA de {ini}-{fin}) [{st}]")

        # Privacidad: sin activar, agregar una placa vigilada debe rechazarse
        st, _ = enviar("POST", "/api/plates/watchlist",
                       {"plate_text": PLACA_VIGILADA, "reason": "Vehículo sospechoso reportado por vecinos"})
        verificar(st == 409, f"placas vigiladas rechazadas mientras el reconocimiento de placas NO está activado [{st}]")
        st, r = enviar("PUT", "/api/privacy/features/lpr", {
            "enabled": True, "purpose": "Detectar vehículos reportados como sospechosos en el estacionamiento",
            "legal_basis": "interes_legitimo",
            "legal_basis_detail": "Aviso visible en el acceso del estacionamiento; titular del local",
            "responsible": "Administración del local", "retention_days": 30, "legal_review_confirmed": True,
            "reason": "Escenario simulado"})
        verificar(st == 200 and "frigate_action_required" in (r if isinstance(r, dict) else {}),
                  f"asistente de privacidad activó placas y avisa el paso manual en Frigate [{st}]")
        st, _ = enviar("POST", "/api/plates/watchlist",
                       {"plate_text": PLACA_VIGILADA, "reason": "Vehículo sospechoso reportado por vecinos"})
        if st == 409:  # corrida repetida sobre la misma base: la placa ya quedó de antes y la API no la duplica
            _, lista = get("/api/plates/watchlist")
            ya = any(x.get("plate_text") == PLACA_VIGILADA for x in (lista if isinstance(lista, list) else []))
            verificar(ya, f"placa vigilada ya estaba en la lista (corrida repetida) y no se duplicó [{st}]")
        else:
            verificar(st in (200, 201), f"placa vigilada agregada con motivo [{st}]")

        # ---------------------------------------------------------------- 2. Lo que ven las cámaras
        print("\n[2] Las cámaras 'ven' cosas (eventos inventados con el formato de Frigate)")
        cam.frigate_evento("bodega", "person", "bodega_interior")                      # persona fuera de horario
        cam.frigate_evento("estacionamiento", "car", "acceso",
                           sub_label=PLACA_VIGILADA)                                    # placa vigilada
        cam.frigate_evento("estacionamiento", "car", "acceso",
                           sub_label=PLACA_VISITANTE)                                   # placa normal: no debe alertar
        cam.frigate_review("entrada", nivel=2)                                          # amenaza crítica (GenAI)
        cam.frigate_review("caja", nivel=1)                                             # sospechosa
        cam.detector("camera-tamper-detector", "bodega", "detection", {
            "camera": "bodega", "tamper_type": "covered", "duration_seconds": 12.0, "frame_ts": cam.ahora(),
            "metrics": {"dark_ratio": 0.97}})
        cam.detector("audio-risk", "entrada", "alert", {
            "camera": "entrada", "frigate_event_id": "1.0-abc", "trigger_label": "speech",
            "transcript_excerpt": "...auxilio, ayuda...", "matched_keywords": ["auxilio", "ayuda"],
            "risk_score": 0.85, "timestamp": cam.ahora()})
        cam.detector("occupancy-monitor", "caja", "queue-alert", {
            "zone": "caja", "kind": "length", "length": 9, "oldest_wait_seconds": 420, "avg_wait_seconds": 300,
            "threshold": 6, "timestamp": cam.ahora()})
        cam.detector("occupancy-monitor", "entrada", "alert", {
            "zone": "entrada", "object_label": "person", "count": 31, "threshold": 25, "timestamp": cam.ahora()})
        cam._pub("vigilancia/manual/panic", {"camera": "caja", "source": "boton_panico_simulado",
                                              "timestamp": cam.ahora()})
        cam.frigate_disponible("offline")

        esperadas = {
            "presence_after_hours": "persona en bodega fuera de horario",
            "plate_watchlist_match": "placa vigilada en estacionamiento",
            "critical_threat_genai": "amenaza crítica (GenAI) en entrada",
            "suspicious_activity_genai": "actividad sospechosa (GenAI) en caja",
            "camera_covered": "cámara de bodega tapada",
            "audio_risk_high": "audio de riesgo en entrada",
            "queue_too_long": "cola larga en caja",
            "capacity_exceeded": "aforo excedido en entrada",
            "panic_button": "botón de pánico",
            "service_offline": "Frigate fuera de línea",
        }
        esperar(lambda: all(hay(k) for k in esperadas), 30, "todas las alertas esperadas")
        for regla, texto in esperadas.items():
            verificar(hay(regla), f"alerta «{regla}»: {texto}")
        total = len(alertas())
        verificar(total == len(esperadas),
                  f"sin alertas de más: {total} alertas para {len(esperadas)} situaciones "
                  f"(la placa de visitante no debe alertar)")

        # Repetir el mismo evento dentro del tiempo de espera de la regla no genera otra alerta
        antes = sum(1 for x in alertas() if x["rule_triggered"] == "plate_watchlist_match")
        cam.frigate_evento("estacionamiento", "car", "acceso", sub_label=PLACA_VIGILADA)
        time.sleep(3)
        despues = sum(1 for x in alertas() if x["rule_triggered"] == "plate_watchlist_match")
        verificar(despues == antes, f"la misma placa otra vez dentro del cooldown no repite la alerta ({antes} → {despues})")

        # Un mensaje mal formado no debe tumbar al orquestador: se manda basura y luego un evento válido
        cam._pub("vigilancia/audio-risk/entrada/alert", {"esto": "no cumple el contrato"})
        cam._pub("frigate/events", "esto no es json")
        time.sleep(1)
        cam._pub("vigilancia/manual/panic", {"camera": "entrada", "source": "boton_panico_simulado",
                                              "timestamp": cam.ahora()})
        time.sleep(1.5)
        if nativo:
            vivo = nativo.procesos[-1].poll() is None
            verificar(vivo, "el orquestador sigue vivo después de recibir mensajes mal formados")
        verificar(sum(1 for x in alertas() if x["rule_triggered"] == "panic_button") >= 2,
                  "y sigue alertando: el pánico posterior a la basura sí generó alerta")

        # ---------------------------------------------------------------- 3. Falsas alertas
        print("\n[3] Falsas alertas (el operador revisa)")
        lista = alertas()
        por_regla = {x["rule_triggered"]: x for x in lista}
        def falsas_bodega() -> int:
            st_, inf_ = get("/api/reports/false-alerts?days=7")
            filas = inf_.get("rules", []) if st_ == 200 and isinstance(inf_, dict) else []
            return next((r["false_positive"] for r in filas if r["rule"] == "presence_after_hours"), 0)

        falsas_antes = falsas_bodega()  # la base puede traer falsas alertas de corridas anteriores
        st, _ = enviar("PUT", f"/api/alerts/{por_regla['presence_after_hours']['id']}/feedback",
                       {"verdict": "false_positive", "reason": "Era el vigilante haciendo la ronda"})
        verificar(st == 200, f"alerta de bodega marcada como falsa con motivo [{st}]")
        st, _ = enviar("PUT", f"/api/alerts/{por_regla['plate_watchlist_match']['id']}/feedback", {"verdict": "confirmed"})
        verificar(st == 200, f"alerta de placa confirmada [{st}]")
        st, inf = get("/api/reports/false-alerts?days=7")
        reglas = {r["rule"]: r for r in inf["rules"]} if st == 200 else {}
        verificar(st == 200 and reglas.get("presence_after_hours", {}).get("false_positive") == falsas_antes + 1,
                  f"el informe de falsas alertas cuenta la de bodega ({falsas_antes} → {falsas_antes + 1})")
        verificar(reglas.get("presence_after_hours", {}).get("reliable") is False,
                  "con una sola revisión el informe NO la da por fiable")

        # ---------------------------------------------------------------- 4. Retención
        print("\n[4] Retención: lo vencido pierde el nombre/la placa, la alerta se conserva")
        if nativo:
            ev = nativo.sql("select id, sub_label from events where event_type='plate' order by started_at limit 1")
            verificar(bool(ev) and ev[0][1] == PLACA_VIGILADA, "el evento de placa guardado por el orquestador tiene la placa")
            hace = (datetime.now(timezone.utc) - timedelta(days=45)).isoformat(sep=" ")
            nativo.sql("update events set started_at=? where event_type='plate'", (hace,))
            st, prev = get("/api/retention")
            verificar(st == 200, f"vista previa de retención [{st}]")
            st, res = enviar("POST", "/api/retention/purge", {"reason": "Escenario simulado: probar la purga"})
            verificar(st == 200, f"purga manual ejecutada [{st}]")
            n_sin = nativo.sql("select count(*) from events where event_type='plate' and sub_label is not null")[0][0]
            n_alertas = nativo.sql("select count(*) from alerts where rule_triggered='plate_watchlist_match'")[0][0]
            verificar(n_sin == 0, "ningún evento de placa vencido conserva la placa")
            verificar(n_alertas >= 1, "la alerta de placa sigue existiendo después de la purga")
        else:
            print("  (omitido: este paso necesita la base directa; ver modo nativo)")

        # ---------------------------------------------------------------- 5. Diagnóstico
        print("\n[5] Diagnóstico de instalación")
        st, dx = get("/api/doctor")
        if st == 200:
            texto = json.dumps(dx, ensure_ascii=False)
            verificar("frigate" in texto.lower(), "el diagnóstico menciona a Frigate")
            verificar("mqtt" in texto.lower(), "el diagnóstico revisa MQTT")
        else:
            verificar(False, f"GET /api/doctor respondió {st}")
    finally:
        cam.cerrar()
        if nativo and not a.mantener:
            nativo.parar()

    fallas = [t for ok, t in resultados if not ok]
    print(f"\nResumen: {len(resultados) - len(fallas)} de {len(resultados)} verificaciones correctas.")
    for t in fallas:
        print("  FALLA:", t)
    if nativo:
        print(f"Logs y base en: {nativo.trabajo}")
    return 1 if fallas else 0


if __name__ == "__main__":
    sys.exit(main())
