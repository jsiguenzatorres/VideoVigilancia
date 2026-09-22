# Notificaciones push (Web Push / VAPID)

Notificaciones nativas del navegador (Chrome/Firefox/Edge), sin depender de
ningún servicio de terceros (nada de Firebase Cloud Messaging ni similares)
ni de ningún costo — Web Push es un estándar abierto (RFC 8030/8292) que el
propio navegador entrega directamente.

## Cómo funciona

```
alert-orchestrator (WebPushNotifier)
        │  1. lee users.push_subscription de Postgres (una por usuario activo)
        │  2. firma el mensaje con VAPID_PRIVATE_KEY
        ▼
  Servidor push del navegador del usuario (Google/Mozilla/Microsoft —
  parte de la infraestructura del propio navegador, no nuestra)
        │
        ▼
  Service worker del dashboard (frontend/public/sw.js) → notificación del SO
```

1. El usuario abre el dashboard, hace login, y pulsa "Activar notificaciones
   push" (`frontend/src/push.js`). El navegador pide permiso, se suscribe
   usando la clave pública VAPID (`GET /api/push/vapid-public-key`), y el
   frontend guarda esa suscripción en el backend (`POST /api/push/subscribe`,
   autenticado — se guarda en `users.push_subscription`).
2. Cuando `alert-orchestrator` dispara una alerta y el canal `webpush` está
   en `SEVERITY_*_CHANNELS` para esa severidad, `WebPushNotifier`
   (`services/alert-orchestrator/app/notifiers/webpush.py`) lee todas las
   suscripciones activas y envía la notificación firmada con
   `VAPID_PRIVATE_KEY` vía `pywebpush`.
3. El service worker del navegador la muestra como notificación nativa del
   sistema operativo, incluso con el dashboard cerrado (mientras el
   navegador siga corriendo en segundo plano, según el SO).

## Setup

```bash
python scripts/generate_vapid_keys.py
```

Copia la salida a tu `.env` (ambas claves van en el mismo `.env` raíz que
usan todos los servicios vía `env_file: .env` en `docker-compose.yml`):

```
VAPID_PRIVATE_KEY=...
VAPID_PUBLIC_KEY=...
```

Reinicia `alert-orchestrator` y `api-backend`. Entra al dashboard, haz login,
y pulsa "Activar notificaciones push".

## Limitaciones conocidas

- Una suscripción por usuario (`users.push_subscription` es una sola
  columna JSONB, no una lista) — si el mismo usuario activa push en dos
  navegadores/dispositivos distintos, solo queda registrado el último. Para
  soportar múltiples dispositivos por usuario habría que mover esto a una
  tabla `push_subscriptions` (uno-a-muchos) — no se hizo en este scaffold
  porque el caso de uso típico (una persona, un teléfono) no lo necesita
  todavía; es una extensión sencilla si hace falta.
- Las suscripciones expiran o se invalidan (el usuario borra datos del
  navegador, desinstala, etc.) — `pywebpush` lanza `WebPushException` en ese
  caso, que hoy solo se loguea como warning. No hay limpieza automática de
  suscripciones muertas en `users.push_subscription` (quedaría reintentando
  contra un endpoint muerto hasta que el usuario vuelva a "Activar
  notificaciones push"). Aceptable para el volumen de alertas de este
  sistema; revisar si se vuelve ruidoso en los logs.
- Ya lo cubre `webhook` de forma más flexible si necesitas retries o Push
  a apps móviles nativas de terceros: usa `ALERT_WEBHOOK_URL` para
  reenviar a un servicio que sí maneje eso (ej. ntfy.sh, ¡también gratis
  y open source!, o tu propio backend).
