"""Asistente «doctor» de instalación — se corre en la PC servidor:

    python scripts/doctor.py                      # revisa el equipo, Docker, Frigate, RTSP, MQTT, .env
    python scripts/doctor.py --json               # salida para máquinas
    python scripts/doctor.py --frigate-url http://localhost:5000 --mqtt-host localhost

Comprueba lo que el panel (GET /api/doctor) no ve desde dentro de su contenedor: RAM, disco libre, Docker,
secretos de ejemplo en .env y puertos publicados; y repite las de red (Frigate, RTSP, MQTT).
Código de salida: 0 todo ok, 1 hay avisos, 2 hay fallos. Solo biblioteca estándar; no imprime contraseñas."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "services" / "common"))

from vigilancia_common import doctor as dx  # noqa: E402
from vigilancia_common.security import is_insecure_secret  # noqa: E402

DETECTOR_MODELS = {
    "weapon-detector": "armas",
    "fire-smoke-detector": "fuego y humo",
    "face-cover-detector": "rostro cubierto",
}


def read_env(path: Path) -> dict[str, str]:
    pairs: dict[str, str] = {}
    if not path.exists():
        return pairs
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, _, value = line.partition("=")
            pairs[key.strip()] = value.strip().strip('"').strip("'")
    return pairs


def check_docker() -> list[dx.Check]:
    if not shutil.which("docker"):
        return [dx.Check("docker.cli", "Docker instalado", dx.FAIL, "No se encontró el comando `docker`.", "Instala Docker Desktop (WSL2).")]
    try:
        out = subprocess.run(["docker", "compose", "ps", "--format", "json"], cwd=ROOT, capture_output=True,
                             text=True, timeout=20, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return [dx.Check("docker.daemon", "Docker responde", dx.FAIL, f"No se pudo consultar Docker ({exc.__class__.__name__}).",
                         "Abre Docker Desktop y espera a que diga «Running».")]
    if out.returncode != 0:
        return [dx.Check("docker.daemon", "Docker responde", dx.FAIL, (out.stderr or "docker compose ps falló").strip()[:200],
                         "Abre Docker Desktop y espera a que diga «Running».")]
    services = []
    for line in out.stdout.splitlines():
        try:
            services.append(json.loads(line))
        except ValueError:
            continue
    if not services:
        return [dx.Check("docker.services", "Servicios levantados", dx.FAIL, "Ningún contenedor del proyecto está corriendo.",
                         "Desde la raíz del repo: docker compose up -d")]
    down = sorted(s.get("Service", "?") for s in services if s.get("State") != "running")
    if down:
        return [dx.Check("docker.services", "Servicios levantados", dx.FAIL, f"Detenidos: {', '.join(down)}.",
                         "Mira el motivo con `docker compose logs <servicio>`.", {"down": down})]
    return [dx.Check("docker.services", "Servicios levantados", dx.OK, f"{len(services)} contenedor(es) corriendo.")]


def check_models() -> list[dx.Check]:
    missing = [label for svc, label in DETECTOR_MODELS.items()
               if not list((ROOT / "services" / svc / "models").glob("*.onnx"))]
    if missing:
        return [dx.Check("models.present", "Modelos de detección propios", dx.WARN,
                         f"Sin modelo .onnx (en desarrollo): {', '.join(missing)}.",
                         "Esas detecciones no funcionan hasta entrenar/colocar su modelo (ver scripts/*_model/README.md). No las ofrezcas como listas.",
                         {"sin_modelo": missing})]
    return [dx.Check("models.present", "Modelos de detección propios", dx.OK, "Hay modelo para armas, fuego/humo y rostro cubierto.")]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--frigate-url", default="http://localhost:5000")
    ap.add_argument("--mqtt-host", default="localhost")
    ap.add_argument("--mqtt-port", type=int, default=1883)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--skip-docker", action="store_true", help="no consultar Docker (p. ej. en un equipo sin él)")
    args = ap.parse_args()

    checks: list[dx.Check] = []
    checks += dx.check_host_resources(dx.total_ram_gb(), shutil.disk_usage(ROOT).free / 1024**3)
    if not args.skip_docker:
        checks += check_docker()
    frigate_checks, config, stats = dx.check_frigate(args.frigate_url)
    checks += frigate_checks
    if config is not None:
        checks += dx.check_cameras_flow(config, stats)
        checks += dx.check_rtsp(config)
        checks += dx.check_detectors(config, stats)
        # Sin acceso a la base desde aquí: se compara contra «apagado» y se avisa si Frigate lo tiene encendido.
        checks += dx.check_privacy_alignment(config, {})
    ok, detail = dx.tcp_reachable(args.mqtt_host, args.mqtt_port)
    checks.append(dx.Check("mqtt.reachable", "Broker MQTT alcanzable", dx.OK if ok else dx.FAIL,
                           f"{args.mqtt_host}:{args.mqtt_port}: {detail}.", None if ok else "Revisa el contenedor mosquitto."))
    env_file = ROOT / ".env"
    if env_file.exists():
        checks += dx.check_env_secrets(read_env(env_file), is_insecure_secret)
    else:
        checks.append(dx.Check("env.exists", "Archivo .env", dx.FAIL, "No existe .env.", "Copia .env.example a .env y corre scripts/generate_secrets.py."))
    compose = ROOT / "docker-compose.yml"
    if compose.exists():
        checks += dx.check_published_ports(compose.read_text(encoding="utf-8", errors="replace"))
    checks += check_models()

    summary = dx.summarize(checks)
    if args.json:
        print(json.dumps({"summary": summary, "checks": [c.as_dict() for c in checks]}, ensure_ascii=False, indent=2))
    else:
        icon = {dx.OK: "[ OK ]", dx.WARN: "[AVISO]", dx.FAIL: "[FALLA]", dx.SKIP: "[ -- ]"}
        for c in checks:
            print(f"{icon[c.status]} {c.title}: {c.detail}")
            if c.fix and c.status in (dx.WARN, dx.FAIL):
                print(f"         -> {c.fix}")
        print(f"\nResumen: {summary[dx.OK]} bien, {summary[dx.WARN]} avisos, {summary[dx.FAIL]} fallos, {summary[dx.SKIP]} sin comprobar.")
    return 2 if summary[dx.FAIL] else 1 if summary[dx.WARN] else 0


if __name__ == "__main__":
    sys.exit(main())
