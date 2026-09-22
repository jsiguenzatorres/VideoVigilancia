"""Genera (o rota) los secretos críticos del proyecto: JWT_SECRET,
POSTGRES_PASSWORD y FRIGATE_RTSP_PASSWORD, y genera UNA vez AUDIT_HMAC_KEY
(si sigue en el placeholder; nunca la rota). Ver docs/seguridad.md.

Uso:
    python scripts/generate_secrets.py            # imprime los valores nuevos
    python scripts/generate_secrets.py --only-audit-key --write
                                                    # SOLO crea AUDIT_HMAC_KEY (para una instalación que
                                                    # ya corre: no toca JWT/Postgres/RTSP)
    python scripts/generate_secrets.py --write     # además los escribe en .env
                                                    # (reemplaza SOLO esas claves,
                                                    # deja el resto del archivo intacto)

AUDIT_HMAC_KEY protege la bitácora de auditoría: solo se escribe si aún es el
placeholder, porque rotarla invalidaría la verificación de todas las entradas
ya registradas. Guarda una copia fuera del servidor.

Rotar JWT_SECRET invalida todas las sesiones activas del dashboard (los
usuarios deberán volver a hacer login). Rotar POSTGRES_PASSWORD requiere
también actualizar la contraseña en el propio Postgres ya corriendo
(`ALTER USER ... PASSWORD ...`) o recrear el volumen — no lo hagas en un
Postgres con datos que quieras conservar sin coordinar ambos pasos.
"""

from __future__ import annotations

import argparse
import re
import secrets
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
ENV_PATH = REPO_ROOT / ".env"

KEYS_TO_ROTATE = ("JWT_SECRET", "POSTGRES_PASSWORD", "FRIGATE_RTSP_PASSWORD")
KEYS_GENERATE_ONCE = ("AUDIT_HMAC_KEY",)
PLACEHOLDER = "changeme-genera-una-clave-larga-y-aleatoria"


def generate_values() -> dict[str, str]:
    return {key: secrets.token_hex(32) for key in KEYS_TO_ROTATE + KEYS_GENERATE_ONCE}


def _current_env_value(text: str, key: str) -> str | None:
    match = re.search(rf"^{re.escape(key)}=(.*)$", text, flags=re.MULTILINE)
    return match.group(1).strip() if match else None


def write_to_env(values: dict[str, str]) -> None:
    if not ENV_PATH.exists():
        raise SystemExit(
            f"No existe {ENV_PATH} — copia .env.example a .env primero "
            "(`cp .env.example .env` / `copy .env.example .env`)."
        )

    text = ENV_PATH.read_text(encoding="utf-8")
    for key, value in list(values.items()):
        if key in KEYS_GENERATE_ONCE and _current_env_value(text, key) not in (None, "", PLACEHOLDER):
            del values[key]  # ya tiene una clave real: no se toca
            print(f"{key}: ya configurada, no se modifica (rotarla invalidaría la bitácora).")
            continue
        pattern = re.compile(rf"^{re.escape(key)}=.*$", flags=re.MULTILINE)
        replacement = f"{key}={value}"
        if pattern.search(text):
            text = pattern.sub(replacement, text)
        else:
            text += f"\n{replacement}\n"

    ENV_PATH.write_text(text, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--write", action="store_true", help="Escribe los valores directamente en .env (si existe)"
    )
    parser.add_argument(
        "--only-audit-key", action="store_true",
        help="Genera solo AUDIT_HMAC_KEY (instalaciones existentes: no rota JWT_SECRET/POSTGRES_PASSWORD)",
    )
    args = parser.parse_args()

    values = generate_values()
    if args.only_audit_key:
        values = {key: values[key] for key in KEYS_GENERATE_ONCE}

    if args.write:
        write_to_env(values)
        print(f"Secretos rotados y escritos en {ENV_PATH}:")
    else:
        print("Nuevos secretos (usa --write para guardarlos directamente en .env):")

    for key, value in values.items():
        print(f"  {key}={value}")

    print(
        "\nDespués de esto: reinicia los servicios afectados "
        "(`docker compose up -d --force-recreate api-backend alert-orchestrator postgres frigate`). "
        "Rotar JWT_SECRET cierra la sesión de todos los usuarios del dashboard. Si rotas "
        "POSTGRES_PASSWORD con un Postgres que ya tiene datos, actualiza también la "
        "contraseña dentro de Postgres (`ALTER USER ... PASSWORD ...`) antes de reiniciar, "
        "o los demás servicios no podrán conectarse."
    )


if __name__ == "__main__":
    main()
