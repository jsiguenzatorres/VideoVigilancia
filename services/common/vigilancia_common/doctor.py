"""Asistente «doctor» de instalación: comprobaciones que no necesitan Docker ni dependencias externas
(solo biblioteca estándar), para usarse tanto desde el API (GET /api/doctor) como desde la línea de
comandos (scripts/doctor.py).

Cada comprobación devuelve un `Check` con estado ok | warn | fail | skip, qué se vio y cómo arreglarlo.
Reglas de diseño:
  * Nunca se devuelven contraseñas: toda URL pasa por `redact_url` antes de salir en un resultado.
  * Una comprobación que no puede correr (p. ej. Frigate no responde) no tumba a las demás.
  * Las respuestas de Frigate se leen de forma tolerante: lo que no esté, se reporta como «sin dato».
LÍMITE HONESTO: la lectura de /api/stats y /api/config de Frigate se escribió contra la documentación
y se probó con respuestas simuladas; no se ha corrido contra una instancia real de Frigate."""

from __future__ import annotations

import json
import socket
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import asdict, dataclass, field

OK, WARN, FAIL, SKIP = "ok", "warn", "fail", "skip"

MIN_RAM_GB = 8
RECOMMENDED_RAM_GB = 16
MIN_FREE_DISK_GB = 200  # la guía pide 1 TB de disco; menos de 200 GB libres ya es riesgo de quedarse sin grabar


@dataclass
class Check:
    id: str
    title: str
    status: str
    detail: str
    fix: str | None = None
    data: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return asdict(self)


def summarize(checks: list[Check]) -> dict:
    counts = {OK: 0, WARN: 0, FAIL: 0, SKIP: 0}
    for c in checks:
        counts[c.status] += 1
    verdict = FAIL if counts[FAIL] else WARN if counts[WARN] else OK
    return {**counts, "verdict": verdict}


def redact_url(url: str) -> str:
    """rtsp://usuario:clave@host:554/x -> rtsp://***@host:554/x (sin usuario ni clave)."""
    try:
        parts = urllib.parse.urlsplit(url)
    except ValueError:
        return "<url inválida>"
    if parts.username or parts.password:
        host = parts.hostname or ""
        if ":" in host:  # IPv6
            host = f"[{host}]"
        netloc = "***@" + host + (f":{parts.port}" if parts.port else "")
        return urllib.parse.urlunsplit((parts.scheme, netloc, parts.path, "", ""))
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))


# ---------------------------------------------------------------------------------------------
# Red
# ---------------------------------------------------------------------------------------------


def tcp_reachable(host: str, port: int, timeout: float = 3.0) -> tuple[bool, str]:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True, "conectó"
    except socket.timeout:
        return False, "sin respuesta (tiempo agotado)"
    except OSError as exc:
        return False, exc.strerror or exc.__class__.__name__


def rtsp_probe(url: str, timeout: float = 4.0) -> tuple[str, str]:
    """Handshake RTSP mínimo (OPTIONS). 200 o 401 = la cámara/servidor RTSP está vivo (401 solo pide
    credenciales y no las probamos). Devuelve (estado, detalle) con estado ok|fail|skip."""
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("rtsp", "rtsps"):
        return SKIP, f"no es una URL RTSP ({parts.scheme or 'sin esquema'})"
    host, port = parts.hostname, parts.port or 554
    if not host:
        return FAIL, "la URL no tiene host"
    safe = urllib.parse.urlunsplit((parts.scheme, f"{host}:{port}", parts.path or "/", "", ""))
    try:
        with socket.create_connection((host, port), timeout=timeout) as sock:
            sock.settimeout(timeout)
            sock.sendall(f"OPTIONS {safe} RTSP/1.0\r\nCSeq: 1\r\nUser-Agent: vigilancia-doctor\r\n\r\n".encode())
            head = sock.recv(256).decode("latin-1", errors="replace").splitlines()
    except socket.timeout:
        return FAIL, f"{host}:{port} no respondió a tiempo"
    except OSError as exc:
        return FAIL, f"{host}:{port} no accesible ({exc.strerror or exc.__class__.__name__})"
    status_line = head[0] if head else ""
    if " 200 " in status_line + " " or " 401 " in status_line + " ":
        return OK, f"{host}:{port} responde RTSP ({status_line.strip()})"
    return FAIL, f"{host}:{port} respondió algo que no es RTSP: {status_line.strip()[:60]!r}"


def http_get_json(url: str, timeout: float = 4.0):
    with urllib.request.urlopen(url, timeout=timeout) as resp:  # noqa: S310 - URL configurada por el admin
        return json.loads(resp.read().decode("utf-8"))


# ---------------------------------------------------------------------------------------------
# Frigate
# ---------------------------------------------------------------------------------------------

Fetch = Callable[[str], object]


def check_frigate(base_url: str, fetch: Fetch | None = None) -> tuple[list[Check], dict | None, dict | None]:
    """Devuelve (checks, config, stats). `fetch(url)->json` es inyectable para pruebas."""
    fetch = fetch or http_get_json
    base = base_url.rstrip("/")
    checks: list[Check] = []

    try:
        version = fetch(f"{base}/api/version")
    except (urllib.error.URLError, OSError, ValueError) as exc:
        checks.append(Check(
            "frigate.reachable", "Frigate responde", FAIL, f"No se pudo leer {base}/api/version ({exc}).",
            "Revisa que el contenedor esté arriba (docker compose ps frigate) y FRIGATE_URL del API.",
        ))
        return checks, None, None
    checks.append(Check("frigate.reachable", "Frigate responde", OK, f"Versión {str(version).strip()}."))

    config = stats = None
    try:
        config = fetch(f"{base}/api/config")
    except (urllib.error.URLError, OSError, ValueError) as exc:
        checks.append(Check("frigate.config", "Configuración de Frigate legible", WARN,
                            f"No se pudo leer /api/config ({exc}).", "Sin ella no se pueden revisar cámaras ni detectores."))
    try:
        stats = fetch(f"{base}/api/stats")
    except (urllib.error.URLError, OSError, ValueError) as exc:
        checks.append(Check("frigate.stats", "Estadísticas de Frigate legibles", WARN,
                            f"No se pudo leer /api/stats ({exc}).", None))
    return checks, config if isinstance(config, dict) else None, stats if isinstance(stats, dict) else None


def check_cameras_flow(config: dict | None, stats: dict | None) -> list[Check]:
    """¿Frigate recibe video de cada cámara? camera_fps = 0 es el síntoma típico de RTSP caído/clave mala."""
    if not config or not config.get("cameras"):
        return [Check("cameras.configured", "Cámaras configuradas en Frigate", FAIL,
                      "Frigate no tiene cámaras configuradas.", "Agrega al menos una cámara en frigate/config/config.<variante>.yml.")]
    names = sorted(config["cameras"])
    out = [Check("cameras.configured", "Cámaras configuradas en Frigate", OK, f"{len(names)} cámara(s): {', '.join(names)}.")]
    cam_stats = (stats or {}).get("cameras") or {}
    if not stats:
        out.append(Check("cameras.flow", "Video llegando de las cámaras", SKIP, "Sin estadísticas de Frigate para comprobarlo."))
        return out
    silent = [n for n in names if float((cam_stats.get(n) or {}).get("camera_fps") or 0) <= 0]
    if silent:
        out.append(Check(
            "cameras.flow", "Video llegando de las cámaras", FAIL,
            f"Sin video (0 fps): {', '.join(silent)}.",
            "Revisa IP, usuario/clave y ruta RTSP de esa cámara (FRIGATE_RTSP_PASSWORD en .env) y que la PC alcance la red de cámaras.",
            {"cameras_without_video": silent},
        ))
    else:
        out.append(Check("cameras.flow", "Video llegando de las cámaras", OK, "Todas las cámaras reportan fps > 0."))
    return out


def rtsp_inputs(config: dict | None) -> list[tuple[str, str]]:
    """(cámara, url_rtsp) de cada input de Frigate, tal como la lee Frigate (puede traer credenciales)."""
    found: list[tuple[str, str]] = []
    if not config:
        return found
    for cam, body in (config.get("cameras") or {}).items():
        for inp in ((body or {}).get("ffmpeg") or {}).get("inputs") or []:
            path = (inp or {}).get("path")
            if isinstance(path, str) and path.startswith(("rtsp://", "rtsps://")):
                found.append((cam, path))
    return found


def check_rtsp(config: dict | None, probe: Callable[[str], tuple[str, str]] = rtsp_probe) -> list[Check]:
    inputs = rtsp_inputs(config)
    if not inputs:
        return [Check("rtsp.probe", "Cámaras RTSP alcanzables", SKIP, "No hay entradas RTSP legibles en la config de Frigate.")]
    out, seen = [], set()
    for cam, url in inputs:
        key = redact_url(url)
        if key in seen:
            continue
        seen.add(key)
        status, detail = probe(url)
        out.append(Check(
            f"rtsp.{cam}", f"RTSP de «{cam}»", status, f"{key}: {detail}",
            None if status in (OK, SKIP) else "Comprueba con VLC la URL de la cámara desde esta PC; verifica IP fija, puerto 554 y credenciales.",
        ))
    return out


def check_detectors(config: dict | None, stats: dict | None) -> list[Check]:
    detectors = (config or {}).get("detectors") or {}
    if not detectors:
        return [Check("hardware.detector", "Acelerador de detección", SKIP, "Sin dato de detectores en la config de Frigate.")]
    types = sorted({str((d or {}).get("type", "?")) for d in detectors.values()})
    speeds = {n: (d or {}).get("inference_speed") for n, d in ((stats or {}).get("detectors") or {}).items()}
    slow = {n: s for n, s in speeds.items() if isinstance(s, (int, float)) and s > 100}
    if types == ["cpu"]:
        return [Check("hardware.detector", "Acelerador de detección", WARN,
                      "Frigate detecta con CPU, que él mismo desaconseja para producción.",
                      "Sirve para probar con pocas cámaras; para producción usa NVIDIA (tensorrt), Intel (openvino) o un mini-PC Linux.",
                      {"types": types, "inference_speed_ms": speeds})]
    if slow:
        return [Check("hardware.detector", "Acelerador de detección", WARN,
                      f"Detección lenta (>100 ms por inferencia): {slow}.", "Baja fps/resolución del stream de detección o añade aceleración.",
                      {"types": types, "inference_speed_ms": speeds})]
    return [Check("hardware.detector", "Acelerador de detección", OK, f"Detectores: {', '.join(types)}.",
                  data={"types": types, "inference_speed_ms": speeds})]


def check_privacy_alignment(config: dict | None, registered: dict[str, bool]) -> list[Check]:
    """Frigate vs. el registro de Privacidad: Frigate NO debería reconocer rostros/placas sin finalidad registrada."""
    if config is None:
        return [Check("privacy.alignment", "Privacidad: Frigate vs registro", SKIP, "Sin la config de Frigate no se puede comparar.")]
    out = []
    for feature, label in (("face_recognition", "Reconocimiento facial"), ("lpr", "Reconocimiento de placas")):
        in_frigate = bool((config.get(feature) or {}).get("enabled"))
        in_registry = bool(registered.get(feature))
        if in_frigate and not in_registry:
            out.append(Check(
                f"privacy.{feature}", f"{label}: registro de finalidad", FAIL,
                f"{label} está ENCENDIDO en Frigate pero no hay finalidad ni base legal registradas.",
                "Completa el asistente en Privacidad (admin) o apágalo en frigate/config/*.yml. Ver docs/privacidad.md.",
            ))
        elif in_registry and not in_frigate:
            out.append(Check(
                f"privacy.{feature}", f"{label}: registro de finalidad", WARN,
                f"{label} está registrado como activo pero sigue APAGADO en Frigate.",
                f"Pon `{feature}.enabled: true` en la config de Frigate y reinicia, o desactívalo en Privacidad.",
            ))
        else:
            out.append(Check(f"privacy.{feature}", f"{label}: registro de finalidad", OK,
                             "Encendido y registrado." if in_frigate else "Apagado (valor por defecto)."))
    return out


# ---------------------------------------------------------------------------------------------
# Equipo (CLI)
# ---------------------------------------------------------------------------------------------


def total_ram_gb() -> float | None:
    try:
        with open("/proc/meminfo", encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("MemTotal:"):
                    return int(line.split()[1]) / 1024 / 1024
    except OSError:
        pass
    try:  # Windows
        import ctypes

        class _Mem(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("sullAvailExtendedVirtual", ctypes.c_ulonglong)]

        mem = _Mem()
        mem.dwLength = ctypes.sizeof(_Mem)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem))  # type: ignore[attr-defined]
        return mem.ullTotalPhys / 1024**3
    except Exception:  # noqa: BLE001
        return None


def check_host_resources(ram_gb: float | None, free_disk_gb: float | None) -> list[Check]:
    out = []
    if ram_gb is None:
        out.append(Check("host.ram", "Memoria RAM del equipo", SKIP, "No se pudo leer la RAM."))
    elif ram_gb < MIN_RAM_GB:
        out.append(Check("host.ram", "Memoria RAM del equipo", FAIL, f"{ram_gb:.1f} GB: por debajo del mínimo ({MIN_RAM_GB} GB).",
                         "Amplía la RAM: Docker + Frigate + servicios de IA no caben."))
    elif ram_gb < RECOMMENDED_RAM_GB:
        out.append(Check("host.ram", "Memoria RAM del equipo", WARN, f"{ram_gb:.1f} GB: alcanza para pocas cámaras; se recomiendan {RECOMMENDED_RAM_GB} GB.",
                         "Con más de 2-3 cámaras o funciones de IA activas, amplía a 16 GB."))
    else:
        out.append(Check("host.ram", "Memoria RAM del equipo", OK, f"{ram_gb:.1f} GB."))
    if free_disk_gb is None:
        out.append(Check("host.disk", "Disco libre", SKIP, "No se pudo leer el disco."))
    elif free_disk_gb < MIN_FREE_DISK_GB:
        out.append(Check("host.disk", "Disco libre", WARN, f"{free_disk_gb:.0f} GB libres: la grabación continua puede llenar esto en días.",
                         "Usa un disco más grande (la guía pide 1 TB) o baja record.continuous.days en Frigate."))
    else:
        out.append(Check("host.disk", "Disco libre", OK, f"{free_disk_gb:.0f} GB libres."))
    return out


def check_env_secrets(env_pairs: dict[str, str], is_insecure: Callable[[str], bool]) -> list[Check]:
    """Detecta secretos con valor de ejemplo SIN imprimirlos: solo los nombres de las variables."""
    sensitive = ("SECRET", "PASSWORD", "TOKEN", "HMAC", "KEY")
    weak = sorted(k for k, v in env_pairs.items() if any(s in k.upper() for s in sensitive) and v and is_insecure(v))
    if weak:
        return [Check("env.secrets", "Secretos del .env", FAIL, f"Con valor de ejemplo: {', '.join(weak)}.",
                      "Corre `python scripts/generate_secrets.py` y no uses valores «changeme» en un equipo real.",
                      {"variables": weak})]
    return [Check("env.secrets", "Secretos del .env", OK, "Ningún secreto conserva un valor de ejemplo.")]


def check_published_ports(compose_text: str) -> list[Check]:
    risky = []
    for port, name in (("5432", "Postgres"), ("1883", "MQTT")):
        for line in compose_text.splitlines():
            stripped = line.strip().strip("-").strip().strip('"').strip("'")
            if stripped.endswith(f"{port}:{port}") and not stripped.startswith("127.0.0.1"):
                risky.append(f"{name} ({port})")
                break
    if risky:
        return [Check("net.ports", "Puertos publicados a toda la red", WARN, f"Abiertos al host: {', '.join(risky)}.",
                      "Limítalos a 127.0.0.1 en docker-compose.yml o filtra con el firewall (docs/seguridad.md).")]
    return [Check("net.ports", "Puertos publicados a toda la red", OK, "Postgres y MQTT no figuran abiertos a toda la red.")]
