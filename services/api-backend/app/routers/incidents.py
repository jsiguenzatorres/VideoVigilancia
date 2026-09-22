from __future__ import annotations

import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from vigilancia_common import Topics

from .. import ws
from ..schemas import PanicRequest
from ..security.rbac import CurrentUser, get_current_user

router = APIRouter(prefix="/api/incidents", tags=["incidents"])


@router.post("/panic", status_code=status.HTTP_202_ACCEPTED)
def trigger_panic(
    body: PanicRequest,
    user: CurrentUser = Depends(get_current_user),
) -> dict:
    """Botón de pánico: cualquier usuario autenticado (operador en turno,
    incluso viewer) puede activarlo — en una emergencia real no queremos que
    un problema de permisos bloquee la alerta. Publica en
    vigilancia/manual/panic, que alert-orchestrator ya escucha y trata como
    un UnifiedEvent(source=manual, event_type=panic_button) con severidad
    crítica y cooldown de 10s (ver rules.yml)."""
    payload = json.dumps(
        {
            "triggered_by": user.username,
            "camera": body.camera,
            "note": body.note,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
    )

    ok = ws.publish(Topics.MANUAL_PANIC, payload, qos=1)
    if not ok:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="No se pudo publicar la alerta (sin conexión a MQTT en este momento) — usa un canal alterno (radio/teléfono) de inmediato.",
        )
    return {"status": "panic_triggered"}
