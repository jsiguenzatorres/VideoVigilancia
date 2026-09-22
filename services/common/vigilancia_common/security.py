"""Utilidades de seguridad compartidas entre servicios propios.

El objetivo es fallar rápido y con un mensaje claro si un servicio arranca
con un secreto que sigue siendo el placeholder de `.env.example` — en vez de
arrancar "silenciosamente inseguro" (JWT_SECRET adivinable, etc.) y que el
problema se descubra en un incidente de seguridad en vez de en el arranque."""

from __future__ import annotations

_KNOWN_INSECURE_DEFAULTS = {
    "",
    "changeme",
    "changeme-genera-una-clave-larga-y-aleatoria",
    "vigilancia",  # password por defecto de postgres en .env.example
}


def is_insecure_secret(value: str | None) -> bool:
    """True si `value` es None/vacío o coincide con un placeholder conocido
    de .env.example — señal de que nadie lo reemplazó por un valor real."""
    if not value:
        return True
    return value.strip().lower() in _KNOWN_INSECURE_DEFAULTS


def require_secret(value: str | None, name: str, *, allow_insecure: bool) -> str:
    """Falla rápido (RuntimeError) si `value` es un placeholder inseguro,
    salvo que `allow_insecure` esté activado explícitamente (para desarrollo
    local sin TLS/exposición real — ver ALLOW_INSECURE_SECRETS en .env.example).
    Nunca lo actives en un despliegue que exponga la API fuera de tu red local."""
    if is_insecure_secret(value) and not allow_insecure:
        raise RuntimeError(
            f"{name} no está configurado con un valor seguro (sigue en el placeholder de "
            f".env.example). Genera uno real con `python scripts/generate_secrets.py` (o "
            f"`openssl rand -hex 32` a mano) y ajústalo en tu .env antes de arrancar. Para "
            f"desarrollo local puedes forzar el arranque con ALLOW_INSECURE_SECRETS=true en "
            f".env, pero NUNCA lo actives en un despliegue expuesto fuera de tu red local."
        )
    return value or ""
