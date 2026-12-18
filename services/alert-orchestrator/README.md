# alert-orchestrator

Único punto que decide severidad y despacha notificaciones. Consume MQTT de Frigate (`frigate/events`, `frigate/reviews`) y de los microservicios propios (`vigilancia/weapon-detector/+/detection`, `vigilancia/audio-risk/+/alert`), evalúa `app/rules/rules.yml`, persiste en Postgres y notifica por Telegram/email/webhook/Home Assistant.

## Configurar

Variables relevantes en `.env` (raíz del proyecto): `TELEGRAM_BOT_TOKEN`, `TELEGRAM_DEFAULT_CHAT_ID`, `SMTP_*`, `ALERT_WEBHOOK_URL`, `HOME_ASSISTANT_URL`/`HOME_ASSISTANT_TOKEN`, y el mapeo `SEVERITY_*_CHANNELS`.

Reglas de negocio: edita `app/rules/rules.yml` (no requiere rebuild, se monta como volumen en docker-compose.yml).

## Catálogo de alertas, tipo de organización y activación

`rules.yml` es el **universo** de alertas. Cada regla declara `title`, `category`, `requires`, `locked` y `profiles` (para qué tipos de organización se sugiere; ver `vigilancia_common.BUSINESS_TYPES`). Al arrancar, el orquestador vuelca ese catálogo a la tabla `alert_rules` **sin tocar el `enabled`** de lo ya existente; el admin elige el tipo de organización y activa/desactiva alertas desde el dashboard (`/reglas`, con bitácora protegida). El orquestador lee el estado cada ~10 s: no hace falta reiniciar.

- Sin tipo elegido (instalación previa) **todas las alertas siguen activas**, como antes.
- Una regla nueva que llega en una actualización nace activa, o según la sugerencia del tipo si ya hay uno elegido.
- Una alerta desactivada **calla** el evento: no notifica ni lo degrada a otra regla de menor severidad.
- Si `alert_rules` no existe (migración 003 sin aplicar), el orquestador lo registra en el log y sigue con todo activo.
- Para sugerir una alerta nueva a un tipo de organización, agrégalo en su `profiles` y reinicia el orquestador.

## Horario de operación del sitio y cámaras de 24 h

`operating_hours` es un nombre de horario **reservado**: no se define en `rules.yml` sino que lo edita el admin en el dashboard (`/reglas`, con motivo y bitácora) y vive en `site_profile.operating_hours`. Una regla lo usa con `outside_schedule: operating_hours` (o `in_schedule`). Mientras no esté configurado **esas reglas no disparan** — mejor que alertar a toda hora por algo que el cliente aún no definió; el dashboard avisa en ámbar qué alertas están esperando el horario.

La condición `after_hours_camera: true` excluye las cámaras marcadas como de 24 h (`cameras.monitor_after_hours = false`, casilla "Vigilar fuera de horario" en Cámaras): un cajero automático o un patio de buses no deben alertar cada noche.

Regla incluida: `presence_after_hours` (persona detectada fuera del horario; sugerida para transporte, colegio, cooperativa/banco, tienda y negocio). En sitios con vigilante nocturno acota con zonas de Frigate o desactívala. Requiere aplicar `postgres/init/004_operating_hours.sql`; sin ella el orquestador **sigue alertando** (las alertas de horario simplemente no disparan) y lo deja en el log.

## Corroboración entre eventos (`recent_event`)

Una regla puede exigir que en la **misma cámara** haya ocurrido otro evento hace poco, por ejemplo "posible pelea" + grito en el último minuto → severidad alta:

```yaml
when:
  source: behavior
  event_type: fight
  recent_event:
    within_seconds: 60
    match:                                   # basta uno; dentro de cada uno, source y event_type se cumplen ambos
      - {source: audio_risk}
      - {source: frigate_event, event_type: [scream, yell]}
```

Cuenta cualquier evento evaluado, haya alertado o no (un grito sin regla propia igual corrobora). Solo se recuerda la ventana más larga que use alguna regla. La regla corroborada va **antes** que la simple (gana la primera que coincide); si el cliente apaga la simple, quedan solo las corroboradas. Un `recent_event` mal escrito impide arrancar.

## Horarios, zonas y permanencia

Las reglas pueden depender de **cuándo** y **dónde** ocurre algo (intrusión fuera de horario, persona en una zona restringida). Sintaxis y ejemplo completo en el encabezado de `app/rules/rules.yml`:

- `schedules:` define horarios con nombre (zona horaria obligatoria, ventanas por día, ventanas que cruzan la medianoche, feriados/vacaciones en `closed_dates`). Se evalúan contra el momento en que llega el evento, no contra su `start_time`.
- `zone:` (una o varias) exige que el objeto esté o haya pasado por esa zona de Frigate. Las zonas se definen en `frigate/config/config.*.yml`; el nombre es el mismo.
- **Permanencia** ("más de 3 min en la cabina"): se configura en Frigate con `loitering_time` de la zona — Frigate solo mete al objeto en la zona pasado ese tiempo, y publica un `update` en `frigate/events` cuando eso ocurre. La regla solo pide `zone:`.
- Una condición desconocida o un horario inexistente hacen que el servicio **no arranque** (antes se ignoraban en silencio y la regla disparaba siempre).

Self-test (sin MQTT ni Postgres; requiere las dependencias del servicio): desde `services/alert-orchestrator`, `PYTHONPATH=../common python -m app.selftest_rules`.

## Pendiente / siguiente iteración

- `HomeAssistantNotifier` usa el servicio genérico `notify.notify` — ajústalo a tu integración real de HA (ej. `notify.mobile_app_xxx`).
- Notificaciones push (WebPush/VAPID) no implementadas — se puede delegar en el sistema nativo de Frigate o construir uno propio.
- El parseo de `frigate/events`/`frigate/reviews` en `app/mqtt_client.py` está basado en el esquema público documentado de Frigate pero **no verificado contra una instancia real**. Confirma con `mosquitto_sub -t "frigate/#" -v` durante la Fase 1 y ajusta si algún campo no calza (especialmente dónde queda `potential_threat_level` dentro de `frigate/reviews`).
- Los eventos que persiste este servicio no rellenan `camera_id` (requiere un registro de cámaras con `frigate_name`, que todavía no existe — ver `services/api-backend`). El nombre de cámara sí viaja como texto en `events.payload`/en cada `UnifiedAlert`, así que no se pierde información, solo falta el FK para reportes relacionales.

## Verificar localmente (con el stack levantado)

```powershell
mosquitto_sub -h localhost -p 1883 -t "vigilancia/#" -v
docker compose exec postgres psql -U vigilancia -d vigilancia -c "select * from alerts order by created_at desc limit 5;"
```

## Telegram: cámara, foto y clip

Cada alerta dice la cámara con su nombre visible y ubicación (tabla `cameras`), y la hora **del evento** con segundos en hora local del sitio (`UnifiedAlert.event_time`: `start_time` del evento de Frigate; `frame_ts` de los detectores; el momento en que el monitor declara la alerta en aforo/cola). Lleva una foto (captura del detector, snapshot del evento de Frigate, fotograma de la grabación o fotograma en vivo; si nada está disponible sale solo el texto) y un botón «Ver clip 5 s» que atiende `app/telegram_clips.py` por long polling de `getUpdates` (sin webhook). Detalles de privacidad y variables en `docs/privacidad.md` §6 y `.env.example`.

Notas: `scripts/configurar_telegram.py` también usa `getUpdates`; con el orquestador corriendo, Telegram responde 409 a uno de los dos: ejecútalo con el orquestador detenido. Self-test: `PYTHONPATH=../common:. python -m app.selftest_telegram_media` (en un contenedor Python 3.12).

