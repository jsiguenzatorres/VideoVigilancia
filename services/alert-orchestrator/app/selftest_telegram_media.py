"""Pruebas de foto, nombre de cámara y clip de las alertas de Telegram (sin red ni base de datos). Uso:
    docker run --rm -v "C:/Sistemas/Videovigilancia/services:/s" -w /s/alert-orchestrator python:3.12-slim \
      sh -c "pip -q install -r requirements.txt && PYTHONPATH=../common:. python -m app.selftest_telegram_media"
(o con el Python del contenedor alert-orchestrator ya construido)."""

from __future__ import annotations

import logging
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import httpx

from vigilancia_common import AlertSeverity, EventSource, UnifiedAlert, UnifiedEvent

from .config import Settings
from .media import FrigateMedia
from .mqtt_client import build_media_fields
from .notifiers import telegram as tg
from .telegram_clips import ClipBot, RateLimiter, parse_callback

TOKEN = "123456:ABC-SECRETO-NO-DEBE-SALIR"
JPEG = b"\xff\xd8\xff" + b"0" * 200
MP4 = b"\x00" * 4096


def ok(nombre: str) -> None:
    print("OK", nombre)


class Resp:
    def __init__(self, status=200, content=b"", jsn=None):
        self.status_code, self.content, self._json = status, content, jsn
        self.text = content.decode("utf-8", "ignore") if isinstance(content, bytes) else ""

    def json(self):
        return self._json

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError(f"{self.status_code} for url https://api.telegram.org/bot{TOKEN}/x",
                                        request=None, response=self)  # type: ignore[arg-type]


class Red:
    """Sustituye httpx.get/post y anota cada llamada."""

    def __init__(self):
        self.llamadas: list[tuple[str, str, dict]] = []
        self.get_resp = lambda url, **kw: Resp(404)
        self.post_resp = lambda url, **kw: Resp(200, jsn={"ok": True, "result": []})

    def __enter__(self):
        self._g, self._p = httpx.get, httpx.post
        httpx.get = lambda url, **kw: (self.llamadas.append(("GET", url, kw)), self.get_resp(url, **kw))[1]  # type: ignore
        httpx.post = lambda url, **kw: (self.llamadas.append(("POST", url, kw)), self.post_resp(url, **kw))[1]  # type: ignore
        return self

    def __exit__(self, *a):
        httpx.get, httpx.post = self._g, self._p

    def metodos(self):
        return [u.rsplit("/", 1)[-1] for m, u, _ in self.llamadas if m == "POST"]


def settings(**kw) -> Settings:
    base = dict(telegram_bot_token=TOKEN, telegram_default_chat_id="42", frigate_url="http://frigate:5000")
    base.update(kw)
    return Settings(_env_file=None, **base)


def alerta(**kw) -> UnifiedAlert:
    base = dict(alert_id=str(uuid.uuid4()), rule_triggered="camera_covered", source=EventSource.CAMERA_TAMPER,
                camera="bodega", severity=AlertSeverity.HIGH, event_type="camera_covered",
                description="Cámara <tapada>", timestamp=datetime(2026, 12, 18, 14, 0, 9, tzinfo=timezone.utc),
                event_time=datetime(2026, 12, 18, 14, 0, 5, tzinfo=timezone.utc), clip_available=True)
    base.update(kw)
    return UnifiedAlert(**base)


def evento(**kw) -> UnifiedEvent:
    base = dict(source=EventSource.CAMERA_TAMPER, camera="bodega", event_type="camera_covered",
                started_at=datetime(2026, 12, 18, 14, 0, 5, tzinfo=timezone.utc), payload={})
    base.update(kw)
    return UnifiedEvent(**base)


def test_campos_de_camara() -> None:
    cam = SimpleNamespace(frigate_name="bodega", display_name="Bodega", location="nave 2")
    f = build_media_fields(evento(payload={"snapshot_path": "/media/frigate/x.jpg"}), cam, True)
    assert f["camera_label"] == "Bodega — nave 2" and f["clip_available"] and f["snapshot_path"] == "/media/frigate/x.jpg"
    assert f["event_time"] == evento().started_at
    ok("nombre visible + ubicación y event_time = instante del evento")
    cam = SimpleNamespace(frigate_name="bodega", display_name="Bodega", location=None)
    assert build_media_fields(evento(), cam, True)["camera_label"] == "Bodega"
    cam = SimpleNamespace(frigate_name="bodega", display_name="bodega", location=None)  # nombre = técnico, sin lugar
    assert build_media_fields(evento(), cam, True)["camera_label"] is None
    assert build_media_fields(evento(), None, True)["camera_label"] is None
    cam = SimpleNamespace(frigate_name="bodega", display_name="bodega", location="nave 2")
    assert build_media_fields(evento(), cam, True)["camera_label"] == "bodega — nave 2"
    ok("sin nombre visible o sin cámara registrada cae al nombre técnico")
    assert build_media_fields(evento(payload={"snapshot_path": 5}), None, False)["snapshot_path"] is None
    ok("snapshot_path inválido se ignora; clip_available=False para zonas")


def test_texto() -> None:
    tz = ZoneInfo("America/El_Salvador")
    t = tg.format_text(alerta(camera_label="Bodega — nave 2", rule_triggered="camera_covered"), tz)
    assert "Cámara: Bodega — nave 2" in t and "08:00:05 (America/El_Salvador)" in t and "&lt;tapada&gt;" in t, t
    ok("texto: cámara con ubicación, hora del EVENTO con segundos en hora local, HTML escapado")
    t = tg.format_text(alerta(), None)
    assert "Cámara: bodega" in t and "14:00:05 UTC" in t
    ok("texto: sin zona horaria configurada usa UTC y nombre técnico")
    assert "camera_covered" in t  # el guion bajo sale sin romper el HTML


def test_notificador() -> None:
    with Red() as red:
        red.get_resp = lambda url, **kw: Resp(200, JPEG) if url.endswith("latest.jpg") else Resp(404)
        n = tg.TelegramNotifier(settings())
        assert n.send(alerta()) == (True, None)
        assert red.metodos() == ["sendPhoto"]
        kw = [k for m, u, k in red.llamadas if u.endswith("sendPhoto")][0]
        assert len(kw["data"]["caption"]) <= 1024 and "clip:" in kw["data"]["reply_markup"] and kw["files"]["photo"][1] == JPEG
    ok("con foto: sendPhoto con pie, botón de clip y la imagen")

    with Red() as red:  # sin ninguna foto disponible -> texto como antes
        n = tg.TelegramNotifier(settings())
        assert n.send(alerta()) == (True, None) and red.metodos() == ["sendMessage"]
        assert "reply_markup" in [k for m, u, k in red.llamadas if u.endswith("sendMessage")][0]["json"]
    ok("sin foto: sale el texto (con el botón)")

    with Red() as red:  # sendPhoto falla -> cae a texto
        red.get_resp = lambda url, **kw: Resp(200, JPEG)
        red.post_resp = lambda url, **kw: Resp(400, b"bad") if url.endswith("sendPhoto") else Resp(200, jsn={"ok": True})
        assert tg.TelegramNotifier(settings()).send(alerta()) == (True, None)
        assert red.metodos() == ["sendPhoto", "sendMessage"]
    ok("falla el envío de la foto: la alerta sale igual como texto")

    with Red() as red:
        red.get_resp = lambda url, **kw: Resp(200, JPEG)
        n = tg.TelegramNotifier(settings(telegram_send_snapshot=False, telegram_clip_button=False))
        n.send(alerta())
        assert red.metodos() == ["sendMessage"]
        assert not [1 for m, u, _ in red.llamadas if m == "GET"], "no debía consultar Frigate"
        assert "reply_markup" not in red.llamadas[0][2]["json"]
    ok("TELEGRAM_SEND_SNAPSHOT=false y TELEGRAM_CLIP_BUTTON=false: solo texto, sin botón, sin tocar Frigate")

    with Red() as red:
        red.post_resp = lambda url, **kw: Resp(500, b"boom")
        okk, err = tg.TelegramNotifier(settings()).send(alerta(clip_available=False))
        assert not okk and TOKEN not in (err or "") and "500" in err
    ok("el error de Telegram no contiene el token")


def test_foto_origen() -> None:
    with tempfile.TemporaryDirectory() as d:
        media_dir = Path(d, "media"); media_dir.mkdir()
        (media_dir / "cap.jpg").write_bytes(JPEG)
        fuera = Path(d, "secreto.jpg"); fuera.write_bytes(b"NO")
        m = FrigateMedia("http://frigate:5000", str(media_dir))
        assert m.snapshot("bodega", None, None, str(media_dir / "cap.jpg")) == (JPEG, "detector")
        with Red() as red:
            assert m.snapshot("bodega", None, None, str(fuera))[0] is None  # fuera del volumen: no se lee
            assert m.snapshot("bodega", None, None, str(media_dir / ".." / "secreto.jpg"))[0] is None
    ok("la captura del detector se lee; rutas fuera del volumen de medios se rechazan")
    with Red() as red:
        red.get_resp = lambda url, **kw: Resp(200, JPEG) if "/events/abc/snapshot.jpg" in url else Resp(404)
        assert FrigateMedia("http://frigate:5000").snapshot("caja", 1000.0, "abc", None) == (JPEG, "evento")
        red.get_resp = lambda url, **kw: Resp(200, JPEG) if "/recordings/1000.000/snapshot.jpg" in url else Resp(404)
        assert FrigateMedia("http://frigate:5000").snapshot("caja", 1000.0, None, None) == (JPEG, "grabación")
        assert FrigateMedia("http://frigate:5000").snapshot("_system", 1000.0, None, None)[0] is None
    ok("foto: evento de Frigate -> fotograma de la grabación -> en vivo; _system no tiene foto")
    # Frigate caído: una sola llamada fallida y luego nada durante DOWN_SECONDS; el clip sí sigue intentando.
    with Red() as red:
        def caido(url, **kw):
            raise httpx.ConnectError("sin conexión")
        red.get_resp = caido
        m = FrigateMedia("http://frigate:5000")
        assert m.is_frigate_camera("caja") is True  # no se esconde el botón si no se puede consultar
        assert m.snapshot("caja", 1000.0, "abc", None) == (None, "ninguno")
        assert len(red.llamadas) == 1, red.llamadas  # /config falló y cortó; la foto ni lo intentó
        red.llamadas.clear()
        red.get_resp = lambda url, **kw: Resp(200, JPEG)  # Frigate vuelve, pero aún dentro de la ventana
        assert m.snapshot("caja", 1000.0, None, None)[0] is None and not red.llamadas
        m._down_until = 0.0  # pasó la ventana
        assert m.snapshot("caja", 1000.0, None, None) == (JPEG, "grabación")
        red.get_resp = caido
        m._down_until = time.monotonic() + 30
        assert m.clip("caja", 1000.0, 2, 3, wait_seconds=0, now=lambda: 2000.0, sleep=lambda s: None)[0] is None
        assert red.llamadas, "el clip debe intentar aunque el corte rápido esté activo"
    ok("Frigate caído: la foto corta al primer fallo y no reintenta 30 s; el clip no usa ese corte")


def test_clip() -> None:
    reloj = {"t": 1000.0}
    esperas: list[float] = []
    now = lambda: reloj["t"]
    def sleep(s):
        esperas.append(s); reloj["t"] += s
    with Red() as red:
        red.get_resp = lambda url, **kw: Resp(200, MP4)
        video, motivo = FrigateMedia("http://frigate:5000").clip("bodega", 990.0, 2, 3, now=now, sleep=sleep)
        assert video == MP4 and motivo is None
        url = [u for _, u, _ in red.llamadas][0]
        assert url.endswith("/api/bodega/start/988.000/end/993.000/clip.mp4"), url  # -2 s / +3 s
    ok("ventana del clip: 2 s antes y 3 s después del instante del evento")

    reloj["t"] = 1000.0; esperas.clear()
    with Red() as red:  # evento muy reciente: espera a que Frigate cierre el segmento
        red.get_resp = lambda url, **kw: Resp(200, MP4)
        video, _ = FrigateMedia("http://frigate:5000").clip("bodega", 999.0, 2, 3, now=now, sleep=sleep)
        assert video == MP4 and esperas, "debía esperar"
    ok("evento reciente: espera a que el segmento esté listo")

    reloj["t"] = 1000.0
    with Red() as red:
        red.get_resp = lambda url, **kw: Resp(404)
        video, motivo = FrigateMedia("http://frigate:5000").clip("bodega", 900.0, 2, 3, wait_seconds=8, now=now, sleep=sleep)
        assert video is None and "grabación" in motivo
        assert FrigateMedia("http://frigate:5000").clip("_system", 900.0, 2, 3)[0] is None
    ok("sin grabación: se da el motivo; sin cámara no se intenta")


def test_bot() -> None:
    id_ = uuid.uuid4()
    assert parse_callback(f"clip:{id_}") == id_
    assert parse_callback("clip:no-es-uuid") is None and parse_callback("otra:cosa") is None and parse_callback(None) is None
    ok("parseo del callback")

    t = {"v": 0.0}
    rl = RateLimiter(cooldown=30, per_minute=2, now=lambda: t["v"])
    assert rl.allow("a") is None and "espera" in rl.allow("a")
    assert rl.allow("b") is None and "minuto" in rl.allow("c")
    t["v"] = 61
    assert rl.allow("c") is None
    ok("límite: cooldown por alerta y tope por minuto")

    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import sessionmaker
    from . import db as dbmod
    engine = create_engine("sqlite://")
    dbmod.ClipRequest.__table__.create(engine)
    dbmod.SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)

    def registro():
        with dbmod.SessionLocal() as s:
            return [(r.outcome, r.chat_id, r.telegram_user_id, r.camera) for r in s.scalars(select(dbmod.ClipRequest).order_by(dbmod.ClipRequest.id))]

    bot = ClipBot(settings(telegram_allowed_chat_ids="7, 8"), FrigateMedia("http://frigate:5000"))
    assert bot.allowed == {"7", "8", "42"}
    bot._lookup = lambda alert_id: ("bodega", 990.0)  # type: ignore[method-assign]
    cb = lambda chat, aid=id_: {"id": "cbid", "data": f"clip:{aid}", "message": {"chat": {"id": chat}}, "from": {"id": 99}}

    class Capt(logging.Handler):
        def __init__(self): super().__init__(); self.lineas = []
        def emit(self, r): self.lineas.append(r.getMessage())
    capt = Capt(); logging.getLogger("app.telegram_clips").addHandler(capt)

    with Red() as red:
        bot.handle_callback(cb(666))  # chat no autorizado
        assert red.llamadas == [], "no debe responder ni pedir nada a un chat desconocido"
    assert any("NO autorizado" in l for l in capt.lineas)
    ok("chat no autorizado: se ignora y se registra")
    assert registro() == [("chat_no_autorizado", "666", "99", None)], registro()
    ok("auditoría: el intento desde un chat no autorizado queda guardado (chat y usuario)")

    bot._media.clip = lambda *a, **k: (MP4, None)  # type: ignore[method-assign]
    with Red() as red:
        bot.handle_callback(cb(42))
        assert red.metodos() == ["answerCallbackQuery", "sendVideo"], red.metodos()
        assert [k for m, u, k in red.llamadas if u.endswith("sendVideo")][0]["data"]["chat_id"] == 42
    ok("chat autorizado: responde, corta y envía el video")
    assert registro()[-1] == ("enviado", "42", "99", "bodega"), registro()
    ok("auditoría: el clip enviado queda con chat, usuario y cámara")

    with Red() as red:
        bot.handle_callback(cb(42))  # mismo clip otra vez, dentro del cooldown
        assert red.metodos() == ["answerCallbackQuery"] and "espera" in red.llamadas[0][2]["json"]["text"]
    ok("segundo clic inmediato: se limita")
    assert registro()[-1][0] == "limitado" and len(registro()) == 3, registro()

    bot._media.clip = lambda *a, **k: (None, "Frigate no tiene grabación")  # type: ignore[method-assign]
    with Red() as red:
        bot.handle_callback(cb(42, uuid.uuid4()))
        assert red.metodos() == ["answerCallbackQuery", "sendMessage"]
        assert "No pude sacar el clip: Frigate no tiene grabación" in red.llamadas[1][2]["json"]["text"]
    ok("sin grabación: el chat recibe el motivo")
    assert registro()[-1][0] == "sin_clip", registro()
    dbmod.SessionLocal = None  # sin base: registrar falla pero la atención sigue (no revienta)
    with Red() as red:
        bot._media.clip = lambda *a, **k: (MP4, None)  # type: ignore[method-assign]
        bot.handle_callback(cb(42, uuid.uuid4()))
        assert red.metodos() == ["answerCallbackQuery", "sendVideo"]
    ok("si la base falla, el clip se entrega igual y el error queda en el log")
    dbmod.SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)

    with Red() as red:
        red.post_resp = lambda url, **kw: Resp(500, b"x")
        bot.handle_callback(cb(42, uuid.uuid4()))
    assert not any(TOKEN in l for l in capt.lineas), "el token apareció en un log"
    ok("ningún log contiene el token")


if __name__ == "__main__":
    for t in (test_campos_de_camara, test_texto, test_notificador, test_foto_origen, test_clip, test_bot):
        t()
    print("\nSelf-tests de foto/clip pasaron.")
