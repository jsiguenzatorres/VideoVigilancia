"""Crea el primer usuario administrador. Ejecutar una vez, con el stack
levantado (requiere que api-backend/requirements.txt esté instalado, o
correrlo dentro del contenedor):

    # La imagen del api-backend solo trae app/, no scripts/: se copia el script y se corre con PYTHONPATH.
    docker compose cp scripts/seed_admin_user.py api-backend:/tmp/seed_admin_user.py
    docker compose exec -it -e PYTHONPATH=/app api-backend python /tmp/seed_admin_user.py --username admin --email admin@tuempresa.com
    # o localmente si tienes las dependencias instaladas:
    python scripts/seed_admin_user.py --username admin --email admin@tuempresa.com

Pide la contraseña de forma interactiva (no la pases por argumento para que
no quede en el historial de la shell)."""

from __future__ import annotations

import argparse
import getpass
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "services", "api-backend"))

from sqlalchemy import select  # noqa: E402

from app.db import SessionLocal  # noqa: E402
from app.models import Role, User  # noqa: E402
from app.security.password import hash_password  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--username", required=True)
    parser.add_argument("--email", required=True)
    args = parser.parse_args()

    password = getpass.getpass("Contraseña para el usuario admin: ")
    if len(password) < 8:
        raise SystemExit("La contraseña debe tener al menos 8 caracteres.")

    session = SessionLocal()
    try:
        admin_role = session.scalar(select(Role).where(Role.name == "admin"))
        if admin_role is None:
            raise SystemExit("No existe el rol 'admin' — ¿corriste postgres/init/001_schema.sql?")

        existing = session.scalar(select(User).where(User.username == args.username))
        if existing is not None:
            raise SystemExit(f"El usuario '{args.username}' ya existe.")

        user = User(
            username=args.username,
            email=args.email,
            password_hash=hash_password(password),
            role_id=admin_role.id,
        )
        session.add(user)
        session.commit()
        print(f"Usuario admin '{args.username}' creado correctamente.")
    finally:
        session.close()


if __name__ == "__main__":
    main()
