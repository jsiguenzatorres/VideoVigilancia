"""Horarios con nombre (ventanas por día + feriados) compartidos por alert-orchestrator
(que los evalúa) y api-backend (que valida el horario de operación que edita el admin)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time as dtime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")

# Nombre reservado: el horario de operación del sitio, editable en el dashboard
# (no se define en rules.yml). Ver alert-orchestrator/app/rules/engine.py.
SITE_SCHEDULE = "operating_hours"


@dataclass(frozen=True)
class _Window:
    days: frozenset[int]  # días en los que la ventana EMPIEZA (0 = lunes)
    start: dtime
    end: dtime  # si end <= start la ventana cruza la medianoche


@dataclass(frozen=True)
class Schedule:
    """Horas en las que un lugar está en uso ("abierto"). Fuera de ellas
    is_open() devuelve False — ej. un colegio de 06:30 a 17:30 de lunes a viernes."""

    tz: ZoneInfo
    windows: tuple[_Window, ...]
    closed: tuple[tuple[date, date], ...] = ()  # días completos cerrados (feriados, vacaciones)

    def is_open(self, now: datetime) -> bool:
        local = now.astimezone(self.tz)
        today, t = local.date(), local.time()
        yesterday = today - timedelta(days=1)
        for w in self.windows:
            if w.end > w.start:
                if today.weekday() in w.days and w.start <= t < w.end and not self._is_closed(today):
                    return True
            else:
                if today.weekday() in w.days and t >= w.start and not self._is_closed(today):
                    return True
                if yesterday.weekday() in w.days and t < w.end and not self._is_closed(yesterday):
                    return True
        return False

    def _is_closed(self, day: date) -> bool:
        return any(first <= day <= last for first, last in self.closed)


def _parse_time(value, where: str) -> dtime:
    if isinstance(value, int):
        # PyYAML lee 17:30 sin comillas como sexagesimal (1050), no como hora.
        raise ValueError(f'{where}: la hora se leyó como el número {value}; escríbela entre comillas, ej. "17:30"')
    try:
        return datetime.strptime(str(value), "%H:%M").time()
    except ValueError:
        raise ValueError(f'{where}: hora inválida {value!r}, usa el formato "HH:MM"') from None


def _parse_closed(item, where: str) -> tuple[date, date]:
    if isinstance(item, datetime):  # datetime es subclase de date: va primero
        return item.date(), item.date()
    if isinstance(item, date):  # YAML convierte 2026-12-25 sin comillas en date
        return item, item
    try:
        first, _, last = str(item).partition("/")
        start = date.fromisoformat(first)
        end = date.fromisoformat(last) if last else start
    except ValueError:
        raise ValueError(f"{where}.closed_dates: {item!r} no es 'YYYY-MM-DD' ni 'YYYY-MM-DD/YYYY-MM-DD'") from None
    if end < start:
        raise ValueError(f"{where}.closed_dates: el rango {item!r} termina antes de empezar")
    return start, end


def parse_schedule(name: str, raw, where: str | None = None) -> Schedule:
    """Construye un Schedule desde el dict de rules.yml o del JSON guardado en la
    base. Lanza ValueError con un mensaje legible ante cualquier dato inválido."""
    where = where or f"schedules.{name}"
    if not isinstance(raw, dict) or not raw.get("timezone"):
        # Sin zona horaria explícita un horario quedaría corrido horas en silencio.
        raise ValueError(f"{where}: falta 'timezone' (ej. America/El_Salvador)")
    try:
        tz = ZoneInfo(raw["timezone"])
    except (ZoneInfoNotFoundError, ValueError):
        raise ValueError(f"{where}: zona horaria desconocida {raw['timezone']!r}") from None

    windows = []
    for i, w in enumerate(raw.get("windows") or []):
        wwhere = f"{where}.windows[{i}]"
        days = w.get("days", list(DAYS))
        bad = [d for d in days if d not in DAYS]
        if bad:
            raise ValueError(f"{wwhere}: días inválidos {bad}; usa {list(DAYS)}")
        if not days:
            raise ValueError(f"{wwhere}: elige al menos un día")
        start, end = _parse_time(w.get("start"), wwhere), _parse_time(w.get("end"), wwhere)
        if start == end:
            raise ValueError(f"{wwhere}: 'start' y 'end' son iguales, la ventana es ambigua")
        windows.append(_Window(frozenset(DAYS.index(d) for d in days), start, end))
    if not windows:
        raise ValueError(f"{where}: define al menos una ventana en 'windows'")

    closed = tuple(_parse_closed(item, where) for item in raw.get("closed_dates") or [])
    return Schedule(tz=tz, windows=tuple(windows), closed=closed)
