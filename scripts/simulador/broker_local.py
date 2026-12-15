"""Broker MQTT mínimo para probar sin Docker (solo para el escenario simulado; en producción se usa
Mosquitto del docker-compose). Uso: python scripts/simulador/broker_local.py [puerto]   (por defecto 18830)"""

import asyncio
import logging
import sys

from amqtt.broker import Broker

PUERTO = int(sys.argv[1]) if len(sys.argv) > 1 else 18830
CONFIG = {
    "listeners": {"default": {"type": "tcp", "bind": f"127.0.0.1:{PUERTO}"}},
    "sys_interval": 0,
    "auth": {"allow-anonymous": True, "plugins": ["auth_anonymous"]},
    "topic-check": {"enabled": False},
}


async def main() -> None:
    logging.basicConfig(level=logging.WARNING)
    broker = Broker(CONFIG)
    await broker.start()
    print(f"broker MQTT local escuchando en 127.0.0.1:{PUERTO}", flush=True)
    await asyncio.Event().wait()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
