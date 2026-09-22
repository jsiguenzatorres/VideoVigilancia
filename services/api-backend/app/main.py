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
from .routers import (
    alerts,
    audit,
    auth,
    cameras,
    events,
    fleet,
    hours,
    incidents,
    occupancy,
    plates,
    push,
    queue,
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

@asynccontextmanager
async def lifespan(app: FastAPI):
    start_mqtt_bridge(settings, asyncio.get_event_loop())
    yield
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
app.include_router(events.router)
app.include_router(fleet.router)
app.include_router(hours.router)
app.include_router(incidents.router)
app.include_router(occupancy.router)
app.include_router(plates.router)
app.include_router(push.router)
app.include_router(queue.router)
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
