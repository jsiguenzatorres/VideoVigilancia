from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

import jwt
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from vigilancia_common import require_secret

from .config import Settings
from .rate_limit import limiter
from .retention import SYSTEM_ACTOR, purge_and_audit
from .routers import (
    alerts,
    audit,
    auth,
    cameras,
    doctor,
    events,
    faces,
    fleet,
    hours,
    incidents,
    occupancy,
    plates,
    privacy,
    push,
    queue,
    reports,
    retention,
    rules,
    users,
)
from .security.jwt import decode_access_token
from .ws import manager, start_mqtt_bridge, stop_mqtt_bridge

logger = logging.getLogger(__name__)

settings = Settings()

# Falla rápido si JWT_SECRET sigue en el placeholder de .env.example — ver
# docs/seguridad.md. Rotar con `python scripts/generate_secrets.py`.
require_secret(settings.jwt_secret, "JWT_SECRET", allow_insecure=settings.allow_insecure_secrets)
require_secret(settings.audit_hmac_key, "AUDIT_HMAC_KEY", allow_insecure=settings.allow_insecure_secrets)

if "*" in settings.cors_origins:
    logger.warning(
        "API_CORS_ORIGINS incluye '*' (todos los orígenes) — restríngelo al dominio real "
        "de tu dashboard antes de exponer esta API fuera de tu red local (ver docs/seguridad.md)."
    )

def _purge_once() -> None:
    from .db import SessionLocal

    with SessionLocal() as db:
        outcome = purge_and_audit(
            db, settings.audit_hmac_key, SYSTEM_ACTOR, reason="Purga programada por política de retención"
        )
    if outcome["total"]:
        logger.info("Purga de retención: %s filas afectadas", outcome["total"])


async def _retention_loop(interval_hours: int) -> None:
    """Purga datos personales vencidos cada `interval_hours` (RETENTION_PURGE_INTERVAL_HOURS).
    Un fallo (p. ej. migración 012 sin aplicar) se registra y se reintenta en el siguiente ciclo."""
    while True:
        try:
            await asyncio.to_thread(_purge_once)
        except Exception:  # noqa: BLE001
            logger.exception("Falló la purga programada de retención")
        await asyncio.sleep(interval_hours * 3600)


@asynccontextmanager
async def lifespan(app: FastAPI):
    start_mqtt_bridge(settings, asyncio.get_event_loop())
    purge_task = None
    if settings.retention_purge_interval_hours > 0:
        purge_task = asyncio.create_task(_retention_loop(settings.retention_purge_interval_hours))
    yield
    if purge_task:
        purge_task.cancel()
    stop_mqtt_bridge()


app = FastAPI(title="Vigilancia API", version="0.1.0", lifespan=lifespan)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(alerts.router)
app.include_router(audit.router)
app.include_router(auth.router)
app.include_router(cameras.router)
app.include_router(doctor.router)
app.include_router(events.router)
app.include_router(faces.router)
app.include_router(fleet.router)
app.include_router(hours.router)
app.include_router(incidents.router)
app.include_router(occupancy.router)
app.include_router(plates.router)
app.include_router(privacy.router)
app.include_router(push.router)
app.include_router(queue.router)
app.include_router(reports.router)
app.include_router(retention.router)
app.include_router(rules.router)
app.include_router(users.router)


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.websocket("/ws/events")
async def ws_events(websocket: WebSocket, token: str) -> None:
    """Reenvía en vivo vigilancia/alert-orchestrator/alerts (ver
    docs/mqtt-contract.md) a cada cliente conectado — evita que el dashboard
    tenga que hacer polling sobre GET /api/events. Autenticado con el mismo
    JWT del login, pasado como query param (`wss://.../ws/events?token=...`)
    porque el WebSocket API del navegador no permite mandar el header
    Authorization en el handshake."""
    try:
        decode_access_token(token)
    except jwt.PyJWTError:
        await websocket.close(code=4401)
        return

    await manager.connect(websocket)
    try:
        while True:
            # No se espera nada del cliente; solo se usa para detectar el cierre.
            await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(websocket)
