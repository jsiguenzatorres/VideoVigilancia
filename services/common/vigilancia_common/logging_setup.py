"""Configuración de logging homogénea para todos los microservicios."""

import logging
import os
import sys


def setup_logging(service_name: str) -> logging.Logger:
    level = os.environ.get("LOG_LEVEL", "INFO").upper()
    logging.basicConfig(
        level=level,
        format=f"%(asctime)s [{service_name}] %(levelname)s %(name)s: %(message)s",
        stream=sys.stdout,
    )
    # httpx registra la URL completa de cada petición a nivel INFO. Las de
    # Telegram llevan el token del bot en la ruta (/bot<TOKEN>/sendMessage),
    # así que a INFO terminaría en los logs. Se silencia salvo avisos y errores.
    for ruidoso in ("httpx", "httpcore"):
        logging.getLogger(ruidoso).setLevel(logging.WARNING)
    return logging.getLogger(service_name)
