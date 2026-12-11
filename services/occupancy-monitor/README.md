# occupancy-monitor

Aforo por zona para gestión de capacidad (salas de espera, andenes) y **colas con tiempo de espera**
(cajas, ventanillas, andenes) — lee los topics MQTT nativos de Frigate
(`frigate/<zona>/<objeto>` para el conteo y `frigate/events` para seguir a cada persona; Frigate ya los
publica, ver `docs.frigate.video/integrations/mqtt/`). No requiere
ningún modelo ni entrenamiento propio — reutiliza la detección de objetos
que Frigate ya hace.

## Configuración

`OCCUPANCY_ZONES` (`.env`): `zona:objeto:umbral` separadas por coma, ej.
`sala_espera:person:80,anden_1:person:30`. La zona debe existir en el bloque
`zones:` de alguna cámara en `frigate/config/config.<variante>.yml` — este
servicio no descubre zonas por sí solo, hay que decirle explícitamente
cuáles mirar (mismo patrón que `WEAPON_DETECTOR_CAMERAS`).

Es un servicio **opcional** (arranca si hay `OCCUPANCY_ZONES` o `QUEUE_ZONES`): no arranca con `docker compose up -d` solo
(está detrás del profile `occupancy` para no crashear en loop si
`OCCUPANCY_ZONES` está vacío, que es el estado por defecto). Actívalo con:

```bash
docker compose --profile occupancy up -d occupancy-monitor
```

## Cambio importante: qué conteo se lee

Antes se leía `frigate/<zona>/<objeto>/active`. Frigate lo documenta como el conteo de objetos **activos**
(en movimiento), y el tópico sin `/active` como el de **todos** los objetos: una sala de espera con gente
sentada o una cola de gente parada quedaba subcontada. Ahora el defecto es el conteo total
(`OCCUPANCY_COUNT_TOPIC=all`); `active` sigue disponible. **No está verificado contra un Frigate real** (su
doc no lo dice con todas las letras): compara con `mosquitto_sub -h localhost -p 1883 -t "frigate/#" -v`
con gente quieta dentro de la zona.

## Qué hace

- **Aforo:** persiste cada conteo en `zone_occupancy_log` (histórico consultable vía
  `GET /api/occupancy` y `GET /api/occupancy/<zona>/history` en `api-backend`).
- Si el conteo supera el umbral configurado, publica en
  `vigilancia/occupancy-monitor/<zona>/alert`, que `alert-orchestrator` ya
  consume (regla `capacity_exceeded`, severidad `medium` por defecto — ajusta
  en `services/alert-orchestrator/app/rules/rules.yml` si tu caso amerita
  otra severidad).
- Respeta un cooldown (`OCCUPANCY_ALERT_COOLDOWN_SECONDS`, 300s por defecto)
  para no reenviar la misma alerta en cada cambio de conteo — Frigate
  publica estos topics muy seguido.

## Colas y tiempo de espera

`QUEUE_ZONES=caja_1:8:10,ventanilla:5:15` = zona, **largo máximo** (personas) y **espera máxima** (minutos); `0`
desactiva un criterio (igual se sigue midiendo). Frigate ya rastrea a cada persona con un id: una persona
**empieza a esperar** cuando aparece en la zona (`current_zones` de `frigate/events`) y **deja de esperar** cuando
sale de ella (pasó a ser atendida) o su evento termina. Sale de ahí, sin tracker propio:

| Métrica | Significado |
|---|---|
| En cola | personas esperando ahora |
| Espera más larga | la de quien lleva más tiempo esperando (0 si nadie espera) |
| Espera promedio | de las esperas terminadas en los últimos 30 min |
| Atendidos | personas que terminaron de esperar en esos 30 min |

- Alertas (`queue_too_long`, `wait_too_long`, severidad media, apagables por separado desde `/reglas`): el largo debe
  superar el máximo `QUEUE_LENGTH_SUSTAIN_SECONDS` (30 s) seguidos; la espera, alcanzar el máximo. Cooldown de 10 min.
- Una muestra por minuto en `queue_stats_log` (migración `007_queue_stats.sql`), que se ve en el dashboard, en `/aforo`
  (`GET /api/queue`, `GET /api/queue/<zona>/history`).

**La zona de Frigate hace la mitad del trabajo:** dibújala sobre donde la gente espera y ponle `loitering_time`
(ej. 20 s en `frigate/config/config.*.yml`) para que quien solo pasa no cuente como cola; pon esos mismos segundos
en `QUEUE_LOITERING_OFFSET_SECONDS` porque esa espera previa no se ve.

Límites: Frigate solo publica cuando algo cambia, así que **no se puede descartar** a alguien "por llevar rato sin
actualizarse": si se pierde un `end`, esa persona sigue contando hasta que el conteo de la zona baje a 0 (se limpia
sola) o cumpla 3 h. Tras reiniciar el servicio, quien ya estaba en la fila cuenta desde ese momento. Si una persona se
sale de la fila y vuelve a entrar, su espera se reinicia. Con dos filas en una misma zona no se distinguen.

## Limitación conocida

No hay una tabla `zones` propia en el esquema — se reutiliza `cameras` como
identificador de ubicación genérico (una fila "pseudo-cámara" por zona, ver
`app/db.py`). Funciona bien para persistir y consultar el histórico, pero si
más adelante necesitas reportes que distingan claramente cámaras reales de
zonas, conviene una tabla dedicada.

## No verificado en esta sesión

La lógica de parseo/umbral/cooldown, y la de colas (`python -m app.selftest_queue` con `PYTHONPATH=../common`), se validó con mensajes MQTT sintéticos
(sin un Frigate real corriendo). Antes de confiar en esto: levanta el stack
con al menos una zona configurada y compara contra
`mosquitto_sub -h localhost -p 1883 -t "frigate/+/+/active" -v` para
confirmar que el nombre de zona y el payload (entero plano) coinciden con lo
que este servicio espera.
