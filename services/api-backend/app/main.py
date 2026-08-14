from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import Settings
from .routers import auth, cameras, events, plates, users

settings = Settings()

app = FastAPI(title="Vigilancia API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(cameras.router)
app.include_router(events.router)
app.include_router(plates.router)
app.include_router(users.router)


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


# TODO (Fase 5): endpoint /ws/events (websocket) que reenvíe en vivo
# vigilancia/alert-orchestrator/alerts al frontend, en vez de que el
# dashboard tenga que hacer polling sobre GET /api/events.
