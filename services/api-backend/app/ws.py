"""Relay en tiempo real de vigilancia/alert-orchestrator/alerts hacia el
dashboard vía WebSocket (/ws/events), para no depender de hacer polling sobre
GET /api/events. Un solo cliente MQTT (hilo interno de paho-mqtt) reenvía
cada alerta a todos los WebSocket conectados — se usa
`run_coroutine_threadsafe` porque el callback de paho-mqtt corre en su propio
hilo, fuera del event loop de asyncio donde vive FastAPI.

Se usa `connect_async` (no el `connect` bloqueante que usan los demás
servicios) para que, si Mosquitto no está disponible al arrancar, la API
siga sirviendo HTTP con normalidad — paho reintenta la conexión MQTT solo en
segundo plano en vez de tumbar el proceso completo."""

from __future__ import annotations

import asyncio
import logging
import uuid

import paho.mqtt.client as mqtt
from fastapi import WebSocket
from vigilancia_common import Topics

from .config import Settings

logger = logging.getLogger(__name__)


class ConnectionManager:
    def __init__(self) -> None:
        self._connections: set[WebSocket] = set()

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self._connections.add(websocket)

    def disconnect(self, websocket: WebSocket) -> None:
        self._connections.discard(websocket)

    async def broadcast(self, message: str) -> None:
        dead: list[WebSocket] = []
        for websocket in self._connections:
            try:
                await websocket.send_text(message)
            except Exception:
                dead.append(websocket)
        for websocket in dead:
            self._connections.discard(websocket)


manager = ConnectionManager()
_mqtt_client: mqtt.Client | None = None


def start_mqtt_bridge(settings: Settings, loop: asyncio.AbstractEventLoop) -> None:
    global _mqtt_client

    def on_connect(c, userdata, flags, reason_code, properties=None):
        logger.info("api-backend: conectado a MQTT (%s), suscribiendo a %s", reason_code, Topics.ALERTS)
        c.subscribe(Topics.ALERTS)

    def on_message(c, userdata, msg):
        payload = msg.payload.decode("utf-8", errors="replace")
        asyncio.run_coroutine_threadsafe(manager.broadcast(payload), loop)

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"api-backend-ws-{uuid.uuid4().hex[:8]}")
    if settings.mqtt_username:
        client.username_pw_set(settings.mqtt_username, settings.mqtt_password)
    client.on_connect = on_connect
    client.on_message = on_message

    client.connect_async(settings.mqtt_host, settings.mqtt_port, keepalive=60)
    client.loop_start()

    _mqtt_client = client


def stop_mqtt_bridge() -> None:
    global _mqtt_client
    if _mqtt_client is not None:
        _mqtt_client.loop_stop()
        _mqtt_client.disconnect()
        _mqtt_client = None


def publish(topic: str, payload: str, qos: int = 1) -> bool:
    """Publica en el broker MQTT reutilizando el mismo cliente del puente de
    WebSocket (ver routers/incidents.py, botón de pánico). Devuelve False si
    el cliente todavía no se conectó (ej. arranque en curso) — quien llama
    decide cómo manejar ese caso (para el botón de pánico, se prefiere
    devolver un error explícito al operador antes que fallar en silencio)."""
    if _mqtt_client is None or not _mqtt_client.is_connected():
        return False
    _mqtt_client.publish(topic, payload, qos=qos)
    return True
