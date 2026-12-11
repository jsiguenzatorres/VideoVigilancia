"""Informes: (1) falsas alertas por regla, con sugerencia de umbral; (2) reportes operativos anónimos
(aforo por hora, colas y esperas, horas pico). Los de (2) son conteos agregados por zona y hora: no
incluyen rostros, placas, imágenes ni identificadores de personas. Todos exportables a CSV con ?format=csv."""

from __future__ import annotations

import csv
import io
import math
from collections import defaultdict
from datetime import datetime, timedelta, timezone, tzinfo
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Alert, AlertFeedback, AlertRule, Event, QueueStatsLog, SiteProfile, ZoneOccupancyLog
from ..security.rbac import require_role

router = APIRouter(prefix="/api/reports", tags=["reports"])

DEFAULT_TZ = "America/El_Salvador"
# Un conteo de aforo se asume vigente hasta la siguiente muestra, con este tope: si el servicio dejó
# de reportar más de 30 min, ese tramo no se cuenta (mejor un hueco que inventar ocupación).
MAX_SAMPLE_HOLD = timedelta(minutes=30)
MIN_REVIEWED_FOR_RATE = 10  # con menos veredictos, la tasa de falsas se muestra pero marcada como poco fiable
ANY_ROLE = ("admin", "operator", "viewer")


def _site_tz(db: Session) -> tzinfo:
    site = db.get(SiteProfile, 1)
    name = (site.operating_hours or {}).get("timezone") if site and site.operating_hours else None
    for candidate in (name, DEFAULT_TZ):
        if not candidate:
            continue
        try:
            return ZoneInfo(candidate)
        except Exception:  # noqa: BLE001 - sin base tzdata (Windows) o nombre inválido
            continue
    return timezone(timedelta(hours=-6))  # El Salvador no usa horario de verano


def _aware(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def _csv_response(filename: str, header: list[str], rows: list[list]) -> Response:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(header)
    writer.writerows(rows)
    return Response(
        content="\ufeff" + buf.getvalue(),  # BOM: Excel abre bien las tildes
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# --------------------------------------------------------------------------------------------
# Falsas alertas
# --------------------------------------------------------------------------------------------


def threshold_suggestion(false_conf: list[float], confirmed_conf: list[float]) -> dict | None:
    """Umbral de `min_confidence` más alto que NO habría perdido ninguna alerta confirmada del periodo,
    y cuántas falsas habría evitado. Es una sugerencia para que una persona edite rules.yml: no se aplica sola."""
    if not confirmed_conf or not false_conf:
        return None
    safe = math.floor(min(confirmed_conf) * 100) / 100  # toda confirmada queda >= safe
    avoided = sum(1 for c in false_conf if c < safe)
    if safe <= 0 or avoided == 0:
        return None
    return {"min_confidence": safe, "false_avoided": avoided, "confirmed_lost": 0,
            "false_total_with_confidence": len(false_conf)}


def build_false_alert_report(db: Session, days: int) -> dict:
    since = datetime.now(timezone.utc) - timedelta(days=days)
    rows = db.execute(
        select(Alert.rule_triggered, Alert.id, Event.confidence, Event.camera_id, AlertFeedback.verdict)
        .outerjoin(Event, Event.id == Alert.event_id)
        .outerjoin(AlertFeedback, AlertFeedback.alert_id == Alert.id)
        .where(Alert.created_at >= since)
    ).all()
    titles = {r.name: r.title for r in db.scalars(select(AlertRule)).all()}

    per_rule: dict[str, dict] = defaultdict(
        lambda: {"total": 0, "false_positive": 0, "confirmed": 0, "false_conf": [], "confirmed_conf": [],
                 "false_cameras": defaultdict(int)}
    )
    for rule, _aid, conf, camera_id, verdict in rows:
        r = per_rule[rule]
        r["total"] += 1
        if verdict == "false_positive":
            r["false_positive"] += 1
            r["false_cameras"][camera_id] += 1
            if conf is not None:
                r["false_conf"].append(float(conf))
        elif verdict == "confirmed":
            r["confirmed"] += 1
            if conf is not None:
                r["confirmed_conf"].append(float(conf))

    items = []
    for rule, r in per_rule.items():
        reviewed = r["false_positive"] + r["confirmed"]
        rate = round(r["false_positive"] / reviewed, 3) if reviewed else None
        items.append({
            "rule": rule,
            "title": titles.get(rule, rule),
            "total": r["total"],
            "false_positive": r["false_positive"],
            "confirmed": r["confirmed"],
            "unreviewed": r["total"] - reviewed,
            "false_rate_reviewed": rate,
            "reliable": reviewed >= MIN_REVIEWED_FOR_RATE,
            "top_cameras": [
                {"camera_id": cid, "false_positive": n}
                for cid, n in sorted(r["false_cameras"].items(), key=lambda kv: -kv[1])[:3]
            ],
            "threshold_suggestion": threshold_suggestion(r["false_conf"], r["confirmed_conf"]),
        })
    items.sort(key=lambda i: (-i["false_positive"], -i["total"], i["rule"]))
    totals = {k: sum(i[k] for i in items) for k in ("total", "false_positive", "confirmed", "unreviewed")}
    return {
        "days": days,
        "since": since.isoformat(),
        "totals": totals,
        "rules": items,
        "note": (
            "La tasa solo cuenta alertas que una persona revisó (marcó falsa o confirmada); las no revisadas no "
            f"entran. Con menos de {MIN_REVIEWED_FOR_RATE} revisadas por regla la tasa no es fiable. La "
            "sugerencia de umbral es un cálculo sobre tus propias alertas revisadas: edítala en rules.yml "
            "(`min_confidence`) con criterio; el sistema no la aplica solo."
        ),
    }


@router.get("/false-alerts")
def false_alerts(
    days: int = Query(default=30, ge=1, le=365),
    format: str = Query(default="json", pattern="^(json|csv)$"),
    db: Session = Depends(get_db),
    _user=Depends(require_role(*ANY_ROLE)),
):
    report = build_false_alert_report(db, days)
    if format == "csv":
        rows = [
            [i["rule"], i["title"], i["total"], i["false_positive"], i["confirmed"], i["unreviewed"],
             "" if i["false_rate_reviewed"] is None else i["false_rate_reviewed"],
             "si" if i["reliable"] else "no",
             i["threshold_suggestion"]["min_confidence"] if i["threshold_suggestion"] else ""]
            for i in report["rules"]
        ]
        return _csv_response(
            f"falsas-alertas-{days}d.csv",
            ["regla", "titulo", "alertas", "falsas", "confirmadas", "sin_revisar", "tasa_falsas_revisadas",
             "tasa_confiable", "umbral_sugerido_min_confidence"],
            rows,
        )
    return report


# --------------------------------------------------------------------------------------------
# Aforo y colas (anónimos)
# --------------------------------------------------------------------------------------------


def _hour_bins(start: datetime, end: datetime, tz: tzinfo):
    """Parte [start, end) en tramos que caen dentro de una misma hora local -> (hora 0-23, segundos)."""
    cur = start
    while cur < end:
        local = cur.astimezone(tz)
        next_hour = (local.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)).astimezone(timezone.utc)
        seg_end = min(end, next_hour)
        yield local.hour, (seg_end - cur).total_seconds()
        cur = seg_end


def hourly_occupancy(samples: list[tuple[datetime, int]], tz: tzinfo, now: datetime) -> list[dict]:
    """Promedio PONDERADO POR TIEMPO y máximo de personas por hora del día, a partir de muestras
    (cada una vale hasta la siguiente, con tope MAX_SAMPLE_HOLD)."""
    samples = sorted((_aware(t), c) for t, c in samples)
    acc: dict[int, dict] = defaultdict(lambda: {"weighted": 0.0, "seconds": 0.0, "max": 0})
    for i, (t, count) in enumerate(samples):
        nxt = samples[i + 1][0] if i + 1 < len(samples) else now
        end = min(nxt, t + MAX_SAMPLE_HOLD)
        if end <= t:
            continue
        for hour, secs in _hour_bins(t, end, tz):
            a = acc[hour]
            a["weighted"] += count * secs
            a["seconds"] += secs
            a["max"] = max(a["max"], count)
    return [
        {"hour": h, "avg_count": round(a["weighted"] / a["seconds"], 2), "max_count": a["max"],
         "minutes_covered": round(a["seconds"] / 60, 1)}
        for h, a in sorted(acc.items()) if a["seconds"] > 0
    ]


def _peaks(hours: list[dict], key: str, top: int = 3) -> list[int]:
    ranked = sorted((h for h in hours if h[key] > 0), key=lambda h: (-h[key], h["hour"]))
    return sorted(h["hour"] for h in ranked[:top])


@router.get("/occupancy-hourly")
def occupancy_hourly(
    days: int = Query(default=30, ge=1, le=92),
    zone: str | None = None,
    label: str = "person",
    format: str = Query(default="json", pattern="^(json|csv)$"),
    db: Session = Depends(get_db),
    _user=Depends(require_role(*ANY_ROLE)),
):
    now = datetime.now(timezone.utc)
    stmt = select(ZoneOccupancyLog.zone_name, ZoneOccupancyLog.recorded_at, ZoneOccupancyLog.count).where(
        ZoneOccupancyLog.recorded_at >= now - timedelta(days=days), ZoneOccupancyLog.object_label == label
    )
    if zone:
        stmt = stmt.where(ZoneOccupancyLog.zone_name == zone)
    by_zone: dict[str, list] = defaultdict(list)
    for name, at, count in db.execute(stmt).all():
        by_zone[name].append((at, count))

    tz = _site_tz(db)
    zones = []
    for name in sorted(by_zone):
        hours = hourly_occupancy(by_zone[name], tz, now)
        zones.append({"zone": name, "hours": hours, "peak_hours": _peaks(hours, "avg_count")})

    if format == "csv":
        rows = [[z["zone"], h["hour"], h["avg_count"], h["max_count"], h["minutes_covered"]]
                for z in zones for h in z["hours"]]
        return _csv_response(f"aforo-por-hora-{days}d.csv",
                             ["zona", "hora", "promedio_personas", "maximo_personas", "minutos_con_datos"], rows)
    return {
        "days": days, "timezone": str(tz), "label": label, "zones": zones,
        "note": "Conteos agregados por zona y hora local; sin imágenes ni identificación de personas. "
                "Es lo que reporta Frigate: no se ha validado contra un conteo manual en el sitio.",
    }


@router.get("/queues-hourly")
def queues_hourly(
    days: int = Query(default=30, ge=1, le=92),
    zone: str | None = None,
    format: str = Query(default="json", pattern="^(json|csv)$"),
    db: Session = Depends(get_db),
    _user=Depends(require_role(*ANY_ROLE)),
):
    now = datetime.now(timezone.utc)
    stmt = select(
        QueueStatsLog.zone_name, QueueStatsLog.recorded_at, QueueStatsLog.length,
        QueueStatsLog.oldest_wait_seconds, QueueStatsLog.avg_wait_seconds,
    ).where(QueueStatsLog.recorded_at >= now - timedelta(days=days))
    if zone:
        stmt = stmt.where(QueueStatsLog.zone_name == zone)

    tz = _site_tz(db)
    acc: dict[str, dict[int, dict]] = defaultdict(lambda: defaultdict(
        lambda: {"n": 0, "len_sum": 0, "len_max": 0, "wait_sum": 0, "wait_n": 0, "oldest_max": 0}))
    for name, at, length, oldest, avg_wait in db.execute(stmt).all():
        a = acc[name][_aware(at).astimezone(tz).hour]
        a["n"] += 1
        a["len_sum"] += length
        a["len_max"] = max(a["len_max"], length)
        a["oldest_max"] = max(a["oldest_max"], oldest or 0)
        if avg_wait is not None:
            a["wait_sum"] += avg_wait
            a["wait_n"] += 1

    zones = []
    for name in sorted(acc):
        hours = [
            {"hour": h, "samples": a["n"], "avg_length": round(a["len_sum"] / a["n"], 2), "max_length": a["len_max"],
             "avg_wait_seconds": round(a["wait_sum"] / a["wait_n"]) if a["wait_n"] else None,
             "max_wait_seconds": a["oldest_max"]}
            for h, a in sorted(acc[name].items())
        ]
        zones.append({"zone": name, "hours": hours, "peak_hours": _peaks(hours, "avg_length")})

    if format == "csv":
        rows = [[z["zone"], h["hour"], h["samples"], h["avg_length"], h["max_length"],
                 "" if h["avg_wait_seconds"] is None else h["avg_wait_seconds"], h["max_wait_seconds"]]
                for z in zones for h in z["hours"]]
        return _csv_response(f"colas-por-hora-{days}d.csv",
                             ["zona", "hora", "muestras", "largo_promedio", "largo_maximo",
                              "espera_promedio_seg", "espera_maxima_seg"], rows)
    return {
        "days": days, "timezone": str(tz), "zones": zones,
        "note": "Conteos agregados; la espera promedio es el promedio de las esperas terminadas que reporta "
                "occupancy-monitor en cada ventana (promedio de promedios), no un cronometraje individual.",
    }
