"""Utilidades compartidas por los routers de la ola 1 (privacidad, retención, falsas alertas)."""

from __future__ import annotations

import hashlib

from fastapi import HTTPException, status

MIN_REASON = 5


def clean_reason(reason: str | None, *, required: bool = True) -> str | None:
    """Normaliza el motivo; si es obligatorio y falta o es muy corto, responde 400 en español."""
    reason = (reason or "").strip() or None
    if required and (reason is None or len(reason) < MIN_REASON):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"Indica el motivo (mínimo {MIN_REASON} caracteres): este cambio queda registrado en la bitácora.",
        )
    return reason


def mask_plate(plate: str) -> str:
    """'ABC1234' -> 'A*****4'. La bitácora es de solo inserción y no se puede borrar:
    por eso NO guarda la placa completa al registrar su eliminación, solo una versión
    enmascarada y una huella corta que permite reconocer el mismo valor si hiciera falta."""
    plate = (plate or "").strip()
    if len(plate) <= 2:
        return "*" * len(plate)
    return plate[0] + "*" * (len(plate) - 2) + plate[-1]


def short_fingerprint(value: str) -> str:
    return hashlib.sha256((value or "").strip().upper().encode("utf-8")).hexdigest()[:12]
