"""Prepara la base SQLite del escenario simulado (tablas del api-backend) y escribe un token de administrador
de PRUEBA. Lo llama escenario.py; no se usa en producción.

    python scripts/simulador/sembrar.py <carpeta_de_trabajo>

Lee JWT_SECRET y AUDIT_HMAC_KEY del entorno (los pone escenario.py con valores de prueba)."""

import os
import sys
import uuid
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "services" / "api-backend"))
sys.path.insert(0, str(RAIZ / "services" / "common"))

trabajo = Path(sys.argv[1])
os.environ["DATABASE_URL"] = "sqlite:///" + (trabajo / "escenario.sqlite").as_posix()

from app.db import engine  # noqa: E402
from app.models import Base  # noqa: E402
from app.security.jwt import create_access_token  # noqa: E402

# En Postgres las columnas de fecha NOT NULL traen DEFAULT now() (postgres/init/*.sql); los modelos del api no lo
# declaran. Se replica aquí para que el orquestador (que no manda created_at) pueda escribir en SQLite.
from sqlalchemy import DateTime, DefaultClause, text as _text  # noqa: E402

for tabla in Base.metadata.tables.values():
    for col in tabla.columns:
        if isinstance(col.type, DateTime) and not col.nullable and col.server_default is None and col.default is None:
            DefaultClause(_text("CURRENT_TIMESTAMP"))._set_parent(col)

Base.metadata.create_all(engine)

# El orquestador escribe columnas que viven en el esquema SQL real (postgres/init/*.sql) pero que los modelos del
# api-backend no declaran (el api no las usa). En Postgres existen; en esta base SQLite de prueba se agregan a mano.
from sqlalchemy import inspect, text  # noqa: E402

with engine.begin() as con:
    columnas = {c["name"] for c in inspect(con).get_columns("events")}
    if "frigate_event_id" not in columnas:
        con.execute(text("ALTER TABLE events ADD COLUMN frigate_event_id VARCHAR(64)"))
(trabajo / "token_admin.txt").write_text(create_access_token(str(uuid.uuid4()), "admin_escenario", "admin"))
print("base y token de prueba listos")
