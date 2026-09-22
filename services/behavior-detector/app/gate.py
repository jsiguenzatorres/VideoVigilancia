"""Compuerta de análisis: el detector de personas corre a ~8 fps, así que solo se usa cuando Frigate
dice que hay gente en la cámara (tópico `frigate/<cámara>/person`, el conteo que Frigate publica para Home
Assistant). Si nunca llega un conteo — nombre de tópico distinto al esperado (no está verificado contra un
Frigate real), Frigate caído — tras `fallback_seconds` se abre para siempre y se avisa en el log: mejor
gastar CPU que dejar de vigilar en silencio."""

from __future__ import annotations

import logging

logger = logging.getLogger("behavior-detector")


class PresenceGate:
    def __init__(self, camera: str, min_people: int, started_at: float, grace_seconds: float = 10.0,
                 fallback_seconds: float = 120.0):
        self._camera = camera
        self._min = min_people
        self._grace = grace_seconds
        self._fallback = fallback_seconds
        self._started = started_at
        self._count: int | None = None
        self._open_until = float("-inf")
        self._forced_open = False

    def on_count(self, count: int, now: float) -> None:
        self._count = count
        if count >= self._min:
            self._open_until = float("inf")
        elif self._open_until == float("inf"):
            self._open_until = now + self._grace  # sigue un poco más: el conteo de Frigate va con retraso

    def is_open(self, now: float) -> bool:
        if self._forced_open:
            return True
        if self._count is None:
            if now - self._started >= self._fallback:
                self._forced_open = True
                logger.warning(
                    "No llegó ningún conteo de Frigate para '%s' en %.0f s (tópico frigate/%s/person): se analiza "
                    "siempre. Revisa el nombre del tópico con `mosquitto_sub -t \"frigate/%s/#\" -v`.",
                    self._camera, self._fallback, self._camera, self._camera,
                )
                return True
            return False
        return now <= self._open_until
