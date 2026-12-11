"""Genera (o añade a) el archivo de contraseñas de Mosquitto
(mosquitto/config/passwd) usando la propia herramienta oficial
`mosquitto_passwd` — vía Docker, para no tener que reimplementar el formato
de hash (PBKDF2-SHA512) a mano.

Requiere Docker Desktop corriendo y una terminal interactiva (pide la
contraseña igual que scripts/seed_admin_user.py: no la pases por argumento
para que no quede en el historial de la shell).

Uso:
    python scripts/generate_mqtt_credentials.py --username vigilancia

Después, pon el mismo usuario/contraseña en tu .env:
    MQTT_USERNAME=vigilancia
    MQTT_PASSWORD=<la que acabas de escribir>

Y reinicia mosquitto + todos los servicios que hablan MQTT:
    docker compose up -d --force-recreate mosquitto alert-orchestrator weapon-detector audio-risk gdrive-backup api-backend
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
MOSQUITTO_CONFIG_DIR = REPO_ROOT / "mosquitto" / "config"
PASSWD_FILE = MOSQUITTO_CONFIG_DIR / "passwd"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--username", required=True)
    args = parser.parse_args()

    MOSQUITTO_CONFIG_DIR.mkdir(parents=True, exist_ok=True)

    # -c crea el archivo desde cero (¡borra usuarios existentes!) — solo la
    # primera vez. Para añadir/actualizar un usuario sobre un archivo que ya
    # existe, se omite -c.
    create_flag = ["-c"] if not PASSWD_FILE.exists() else []

    cmd = [
        "docker",
        "run",
        "--rm",
        "-it",
        "-v",
        f"{MOSQUITTO_CONFIG_DIR}:/mosquitto/config",
        "eclipse-mosquitto:2",
        "mosquitto_passwd",
        *create_flag,
        "/mosquitto/config/passwd",
        args.username,
    ]

    print(f"Generando credenciales para '{args.username}' en {PASSWD_FILE} ...")
    print("(mosquitto_passwd te pedirá la contraseña dos veces)")
    result = subprocess.run(cmd)
    if result.returncode != 0:
        raise SystemExit(
            "Falló mosquitto_passwd (¿Docker Desktop está corriendo? "
            "¿esta terminal soporta modo interactivo -it?)."
        )

    print(
        f"\nListo. Ahora en tu .env:\n"
        f"  MQTT_USERNAME={args.username}\n"
        f"  MQTT_PASSWORD=<la contraseña que acabas de escribir>\n\n"
        "Y reinicia mosquitto + los servicios que hablan MQTT:\n"
        "  docker compose up -d --force-recreate mosquitto alert-orchestrator "
        "weapon-detector audio-risk gdrive-backup api-backend"
    )


if __name__ == "__main__":
    main()
