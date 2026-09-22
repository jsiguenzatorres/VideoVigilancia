# Aforo por zona y control de flota

Dos funciones agregadas para el caso de uso de terminal de transporte
urbano municipal (piloto), que reutilizan infraestructura que ya existía en
el proyecto en vez de construir algo paralelo.

## Aforo por zona (`occupancy-monitor`)

Gestión de capacidad en zonas de alta afluencia (sala de espera, andenes) —
lee directamente `frigate/<zona>/<objeto>/active`, el topic MQTT nativo que
Frigate ya publica (pensado originalmente para sensores de Home Assistant,
ver `docs.frigate.video/integrations/mqtt/`). No hay ningún modelo ni
entrenamiento propio: Frigate ya cuenta objetos por zona, este servicio solo
lo persiste (`zone_occupancy_log`) y lo convierte en una alerta cuando se
supera un umbral configurado.

Setup: `OCCUPANCY_ZONES=zona:objeto:umbral` en `.env` (ej.
`sala_espera:person:80`), la zona debe existir en el bloque `zones:` de
`frigate/config/config.<variante>.yml`. Arranca con
`docker compose --profile occupancy up -d occupancy-monitor`. Detalle
completo en `services/occupancy-monitor/README.md`.

Consulta desde la API: `GET /api/occupancy` (último conteo por zona),
`GET /api/occupancy/<zona>/history` (histórico).

### Colas y tiempo de espera (mismo servicio)

Para cajas, ventanillas y andenes: `QUEUE_ZONES=caja_1:8:10` (zona, largo máximo, espera máxima en minutos).
Mide cuántas personas esperan y cuánto lleva la más antigua, sin modelo ni tracker propio: Frigate ya rastrea a
cada persona y dice en qué zona está. Alertas `queue_too_long` y `wait_too_long`; el dashboard (`/aforo`) muestra
largo, espera más larga, promedio y atendidos. Configuración de la zona en Frigate (con `loitering_time`) y
límites en `services/occupancy-monitor/README.md`.

```yaml
# frigate/config/config.<variante>.yml — zona sobre donde espera la gente
cameras:
  agencia_caja:
    zones:
      caja_1:
        coordinates: 0.10,0.90,0.10,0.40,0.55,0.40,0.55,0.90
        objects: [person]
        loitering_time: 20    # solo cuenta a quien lleva 20 s ahí; ponlo también en QUEUE_LOITERING_OFFSET_SECONDS
```

## Control de flota por andén/ruta (`authorized_fleet`)

Lo inverso de `watchlist_plates`: en vez de "avisar si veo ESTA placa"
(sospechosa), es "avisar si NO veo una placa autorizada" en un andén/ruta
que sí tiene control de acceso configurado. Reutiliza el LPR nativo de
Frigate que ya corre — no es un servicio nuevo, es una regla nueva
(`unauthorized_vehicle_in_bay` en `services/alert-orchestrator/app/rules/rules.yml`)
sobre el mismo flujo de eventos `frigate_event`/`plate` que ya existía.

Gestión vía API (`services/api-backend/app/routers/fleet.py`):

```bash
# autorizar una placa para un andén específico (camera_id) o global (sin camera_id)
POST /api/fleet   {"plate_text": "ABC1234", "route_name": "Ruta 12", "camera_id": 3}
GET  /api/fleet
DELETE /api/fleet/{id}
```

**Importante**: si una cámara/andén no tiene NINGUNA fila activa en
`authorized_fleet` (ni específica ni global), el control simplemente no se
aplica ahí — evita que "todavía no configuré la flota de este andén" se
interprete como "toda placa es sospechosa". Actívalo andén por andén según
vayas confirmando las rutas/flotas reales con el municipio.

## Objetos abandonados

Ver `services/abandoned-object-detector/README.md` — es un microservicio
nuevo (a diferencia de las dos funciones de arriba), documentado aparte por
su tamaño.

## Por qué esto y no algo más sofisticado

Para el piloto, la prioridad fue reutilizar lo que Frigate y el pipeline de
reglas ya hacen bien (conteo de zonas, LPR, motor de reglas con cooldown)
en vez de construir sistemas paralelos. Esto significa menos superficie
nueva que mantener, pero también menos flexibilidad que un VMS comercial
dedicado a conteo de aforo (que suele dar mapas de calor, series temporales
más ricas, predicción de flujo) — si el municipio necesita eso a futuro, es
una capa de analítica aparte sobre `zone_occupancy_log`, no un cambio a lo
que ya existe.
