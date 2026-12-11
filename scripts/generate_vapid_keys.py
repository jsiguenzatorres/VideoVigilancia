"""Genera un par de claves VAPID para notificaciones Web Push (estándar
abierto RFC 8030/8292 — sin ningún servicio de terceros ni costo).

Requiere `py_vapid` (se instala junto con `pywebpush`, ya en
services/alert-orchestrator/requirements.txt):

    pip install pywebpush

Uso:
    python scripts/generate_vapid_keys.py

Copia la salida a tu `.env`:
    VAPID_PRIVATE_KEY=...   # alert-orchestrator (NUNCA la expongas al frontend)
    VAPID_PUBLIC_KEY=...    # alert-orchestrator Y api-backend (esta sí es pública)
"""

from __future__ import annotations

import base64

from cryptography.hazmat.primitives import serialization
from py_vapid import Vapid02


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def main() -> None:
    vapid = Vapid02()
    vapid.generate_keys()

    public_raw = vapid.public_key.public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    private_value = vapid.private_key.private_numbers().private_value
    private_raw = private_value.to_bytes(32, "big")

    print("Par de claves VAPID generado. Copia esto a tu .env:\n")
    print(f"VAPID_PRIVATE_KEY={_b64url(private_raw)}")
    print(f"VAPID_PUBLIC_KEY={_b64url(public_raw)}")
    print(
        "\nVAPID_PRIVATE_KEY solo la necesita alert-orchestrator (es la que firma los "
        "envíos). VAPID_PUBLIC_KEY la necesitan alert-orchestrator Y api-backend "
        "(la sirve en GET /api/push/vapid-public-key para que el navegador se suscriba)."
    )


if __name__ == "__main__":
    main()
