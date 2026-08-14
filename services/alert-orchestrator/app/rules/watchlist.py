"""Lookups contra las listas de vigilancia (placas y rostros en lista negra)
usados por el motor de reglas para condiciones "watchlist_match: true"."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from vigilancia_common import UnifiedEvent

from ..db import KnownFace, WatchlistPlate


def check_watchlist_match(session: Session, event: UnifiedEvent) -> bool:
    if event.event_type == "plate" and event.sub_label:
        stmt = select(WatchlistPlate).where(
            WatchlistPlate.plate_text == event.sub_label,
            WatchlistPlate.active.is_(True),
        )
        return session.scalar(stmt) is not None

    if event.event_type == "face" and event.sub_label:
        stmt = select(KnownFace).where(
            KnownFace.frigate_face_name == event.sub_label,
            KnownFace.category == "blacklist",
            KnownFace.active.is_(True),
        )
        return session.scalar(stmt) is not None

    return False
