"""Control de flota: lógica inversa a watchlist.py. Ahí lo sospechoso es que
una placa SÍ esté en una lista (vigilancia); aquí lo sospechoso es que NO
esté en la lista de placas autorizadas para ese andén/cámara (control de
acceso). Ver postgres/init/002_reinforcements.sql (tabla authorized_fleet) y
docs/aforo-y-flota.md."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from vigilancia_common import UnifiedEvent

from ..db import AuthorizedFleet


def check_unauthorized_fleet_plate(session: Session, event: UnifiedEvent, camera_id: int | None) -> bool:
    if event.event_type != "plate" or not event.sub_label:
        return False

    def _scope():
        return (AuthorizedFleet.camera_id == camera_id) | (AuthorizedFleet.camera_id.is_(None))

    # Si esa cámara (ni ninguna regla global) tiene flota configurada, el
    # control no se aplica todavía — evita que "sin configurar" se
    # interprete como "toda placa es sospechosa".
    has_any_rule = session.scalar(select(AuthorizedFleet.id).where(AuthorizedFleet.active.is_(True), _scope()))
    if has_any_rule is None:
        return False

    is_authorized = session.scalar(
        select(AuthorizedFleet.id).where(
            AuthorizedFleet.plate_text == event.sub_label,
            AuthorizedFleet.active.is_(True),
            _scope(),
        )
    )
    return is_authorized is None
