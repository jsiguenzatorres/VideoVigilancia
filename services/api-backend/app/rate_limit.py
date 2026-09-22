"""Limiter compartido (slowapi, Apache-2.0) — en un módulo aparte para que
tanto app/main.py (registro global) como los routers (decorador por-endpoint,
ej. login) puedan importarlo sin crear un import circular con app.main."""

from __future__ import annotations

from slowapi import Limiter
from slowapi.util import get_remote_address

limiter = Limiter(key_func=get_remote_address)
