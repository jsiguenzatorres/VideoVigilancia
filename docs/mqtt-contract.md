# Contrato MQTT

Convención de naming: todo lo que publican los microservicios propios usa el prefijo `vigilancia/`. El namespace `frigate/` es de **solo lectura** para nosotros — nunca se publica ahí.

Las constantes de topics y los modelos Pydantic de los payloads viven en `services/common/vigilancia_common/` (`mqtt_topics.py`, `schemas_events.py`) y los importan todos los servicios propios para no duplicar el contrato.

## Topics de Frigate consumidos (solo lectura)

| Topic | Publica | Consumen | Contenido |
|---|---|---|---|
| `frigate/events` | Frigate | alert-orchestrator, audio-risk | Eventos de tracked objects (person, car, placa, rostro, audio) |
| `frigate/reviews` | Frigate | alert-orchestrator | Review items, incluye `severity` y (si `review.genai` está activo) `potential_threat_level` |
| `frigate/stats` | Frigate | api-backend | Salud/estadísticas del sistema |
| `frigate/<camera>/audio/transcription` | Frigate | audio-risk | Resultado de una transcripción bajo demanda |
| `frigate/available` | Frigate | todos (opcional) | Last Will and Testament — `online`/`offline` |

## Topics propios publicados (namespace `vigilancia/`)

| Topic | Publica | Consumen | QoS | Retain |
|---|---|---|---|---|
| `vigilancia/weapon-detector/<camera>/detection` | weapon-detector | alert-orchestrator, api-backend | 1 | No |
| `vigilancia/weapon-detector/<camera>/status` | weapon-detector (LWT) | alert-orchestrator | 1 | Sí |
| `vigilancia/audio-risk/<camera>/alert` | audio-risk | alert-orchestrator, api-backend | 1 | No |
| `vigilancia/audio-risk/<camera>/status` | audio-risk (LWT) | alert-orchestrator | 1 | Sí |
| `vigilancia/alert-orchestrator/alerts` | alert-orchestrator | api-backend (websocket), gdrive-backup, Home Assistant | 1 | No |
| `vigilancia/gdrive-backup/status` | gdrive-backup | api-backend | 0 | No |
| `vigilancia/system/health/<service>` | todos (heartbeat cada 30s) | api-backend | 0 | Sí |

## Payloads

### `vigilancia/weapon-detector/<camera>/detection`

```json
{
  "camera": "entrada_principal",
  "label": "pistol",
  "confidence": 0.87,
  "bbox": [412, 133, 560, 290],
  "frame_ts": "2026-08-11T14:32:07.123Z",
  "snapshot_path": "/media/frigate/exports/weapon-detector/entrada_principal_20260811_143207.jpg"
}
```

### `vigilancia/audio-risk/<camera>/alert`

```json
{
  "camera": "patio_trasero",
  "frigate_event_id": "1691234567.123456-abcdef",
  "trigger_label": "speech",
  "transcript_excerpt": "...auxilio, ayuda...",
  "matched_keywords": ["auxilio", "ayuda"],
  "risk_score": 0.75,
  "timestamp": "2026-08-11T14:33:01.000Z"
}
```

Nota: para clases de audio no verbales de alto riesgo (`scream`, `gunshot`, `explosion`, `glass`, `alarm`, `siren`), `audio-risk` publica inmediatamente sin pasar por transcripción — `trigger_label` sería por ejemplo `gunshot` y `transcript_excerpt`/`matched_keywords` van vacíos, con `risk_score` fijo según tabla de pesos (`services/audio-risk/app/config.py`).

### `vigilancia/camera-tamper-detector/<camera>/detection`

Publicado por `camera-tamper-detector` (visión clásica, sin IA) al confirmar un sabotaje; se repite cada `TAMPER_REPEAT_SECONDS` mientras persista.

```json
{
  "camera": "cajero",
  "tamper_type": "covered",
  "duration_seconds": 25.0,
  "frame_ts": "2026-09-22T10:00:00Z",
  "metrics": {"std": 3.2, "sharpness": 1.1, "baseline_sharpness": 168.0, "edge_density": 0.0, "baseline_edge_density": 0.08},
  "snapshot_path": "/media/frigate/exports/camera-tamper-detector/cajero_covered_20260922_100000.jpg"
}
```

`tamper_type`: `covered` | `defocused` | `moved` | `no_signal` (en `no_signal` no hay `metrics` ni snapshot). `alert-orchestrator` lo convierte a `event_type = camera_<tipo>` y cada tipo tiene su propia regla.

### `vigilancia/behavior-detector/<camera>/detection`

Publicado por `behavior-detector` (heurística sobre las cajas de persona, sin modelo propio).

```json
{
  "camera": "patio",
  "kind": "fight",
  "people": 3,
  "duration_seconds": 3.0,
  "bbox": [212, 80, 604, 420],
  "frame_ts": "2026-09-22T10:00:00Z",
  "metrics": {"agitation": 0.81, "pair_speed": 0.2, "samples": 20.0},
  "snapshot_path": "/media/frigate/exports/behavior-detector/patio_fight_20260922_100000.jpg"
}
```

`kind`: `fight` (posible pelea; `people` = personas junto al par) | `person_down` | `close_pair` (dos personas juntas en una cámara de cajero). `alert-orchestrator` usa `event_type = kind`. Las reglas `fight_with_scream` y `person_down_after_fight` usan la condición `recent_event` (grito o pelea reciente en la misma cámara).

### `vigilancia/face-cover-detector/<camera>/detection`

Publicado por `face-cover-detector` cuando se confirma en el tiempo (varias detecciones dentro de una ventana) una clase de **rostro cubierto** que el sitio decidió que alerta. No identifica a nadie.

```json
{
  "camera": "cajero",
  "label": "balaclava",
  "confidence": 0.81,
  "bbox": [412, 120, 598, 330],
  "hits": 3,
  "window_seconds": 5.0,
  "frame_ts": "2026-09-22T10:00:00Z",
  "snapshot_path": "/media/frigate/exports/face-cover-detector/cajero_20260922_100000.jpg"
}
```

`label` es la clase del modelo tal como se entrenó (ej. `balaclava`, `full-face helmet`). `alert-orchestrator` usa `event_type = face_covered` (regla `face_covered`, severidad media).

### `vigilancia/physical/<dispositivo>/event`

Publicado por `zigbee-bridge` a partir de los mensajes de Zigbee2MQTT (contactos de puerta y salud de los dispositivos). `<dispositivo>` es el nombre (friendly name) en Zigbee2MQTT.

```json
{
  "device": "puerta_bodega",
  "kind": "door_opened",
  "camera": "bodega",
  "location": "Bodega",
  "detail": null,
  "timestamp": "2026-09-22T22:00:00Z"
}
```

`kind`: `door_opened` | `door_left_open` | `sensor_offline` | `sensor_battery_low`. `camera` es la cámara que cubre el lugar (opcional, viaja en el payload); `alert-orchestrator` usa el **nombre del dispositivo** como "cámara" del evento para que el enfriamiento sea por puerta/sensor, `event_type = kind` y `label = location`. Cada `kind` tiene su regla (`door_opened_after_hours`, `door_left_open`, `sensor_offline`, `sensor_battery_low`). Si el coordinador cae, `device = "zigbee2mqtt"`.

### `vigilancia/manual/panic`

Botón de pánico. Lo publican el `api-backend` (botón del dashboard) y `zigbee-bridge` (botones físicos), con el mismo formato, así que ambos usan la regla bloqueada `panic_button`:

```json
{"triggered_by": "boton:boton_cajero", "camera": "cajero", "note": "Botón físico 'boton_cajero' (Cajero 1): emergency", "timestamp": "2026-09-22T22:00:00+00:00"}
```

`triggered_by` es el usuario del dashboard, o `boton:<dispositivo>` si viene de un botón físico. `camera` puede ser `null`.

### Tópicos de Zigbee2MQTT que consume `zigbee-bridge`

Solo lectura, y solo los de los dispositivos listados en `zigbee/devices.yml` (`base_topic` por defecto `zigbee2mqtt`): `zigbee2mqtt/bridge/state`, `zigbee2mqtt/<dispositivo>` (estado: `action`, `contact`, `battery`, `battery_low`) y `zigbee2mqtt/<dispositivo>/availability`. Escribe en `zigbee2mqtt/<sirena>/set`. Los mensajes **retenidos** nunca disparan un pánico ni una apertura de puerta.

### `vigilancia/occupancy-monitor/<zona>/queue-alert`

Publicado por `occupancy-monitor` cuando una cola supera su largo máximo (sostenido `QUEUE_LENGTH_SUSTAIN_SECONDS`) o una persona alcanza la espera máxima. Termina en `queue-alert`, no en `/alert` (que es el del aforo).

```json
{
  "zone": "caja_1",
  "kind": "length",
  "length": 9,
  "oldest_wait_seconds": 412,
  "avg_wait_seconds": 300,
  "threshold": 8,
  "timestamp": "2026-09-22T10:00:00Z"
}
```

`kind`: `length` (`threshold` en personas) | `wait` (`threshold` en segundos). `alert-orchestrator` usa `event_type = queue_<kind>` y cada uno tiene su regla (`queue_too_long`, `wait_too_long`).

### `vigilancia/fire-smoke-detector/<camera>/detection`

Publicado por `fire-smoke-detector` cuando una clase se **confirma en el tiempo** (varias detecciones dentro de una ventana, no un solo fotograma).

```json
{
  "camera": "bodega",
  "label": "fire",
  "confidence": 0.83,
  "bbox": [412, 220, 598, 401],
  "hits": 3,
  "window_seconds": 10.0,
  "frame_ts": "2026-09-22T10:00:00Z",
  "snapshot_path": "/media/frigate/exports/fire-smoke-detector/bodega_fire_20260922_100000.jpg"
}
```

`label`: `fire` | `smoke`; `confidence` es la más alta de la ventana y `bbox` corresponde a esa detección. `alert-orchestrator` usa `event_type = label` y cada uno tiene su regla (`fire_detected` crítica, `smoke_detected` alta).

### `vigilancia/alert-orchestrator/alerts`

Evento unificado y enriquecido — es lo que consumen el dashboard y Home Assistant.

```json
{
  "alert_id": "b1e2c3d4-...",
  "rule_triggered": "weapon_detected",
  "source": "weapon_detector",
  "camera": "entrada_principal",
  "severity": "critical",
  "event_type": "weapon",
  "threat_level": null,
  "description": "Arma detectada en entrada_principal",
  "clip_url": "http://api-backend:8000/media/clips/....mp4",
  "snapshot_url": "http://api-backend:8000/media/snapshots/....jpg",
  "timestamp": "2026-08-11T14:32:08.500Z"
}
```

## Consumo desde el dashboard

`api-backend` expone `vigilancia/alert-orchestrator/alerts` también como
WebSocket (`GET /ws/events?token=<JWT del login>`, ver
`services/api-backend/app/ws.py`) — reenvía cada alerta tal cual llega por
MQTT, en JSON, a todos los clientes conectados. Pensado para que el
dashboard (`frontend/`, aún sin construir del todo, ver README raíz punto 3
de "Próximos pasos") muestre alertas en vivo sin tener que hacer polling
sobre `GET /api/events`. El token va en el query string porque el WebSocket
API del navegador no permite mandar el header `Authorization` en el
handshake.

## Reglas de diseño

1. Cualquier servicio nuevo que publique debe usar `vigilancia/<nombre-del-servicio>/...` como prefijo.
2. Todo publicador de eventos de seguridad debe configurar **Last Will and Testament** (`vigilancia/<servicio>/<camera>/status`, retain=true) para que `alert-orchestrator` sepa si un detector se cayó.
3. Los payloads son JSON UTF-8, timestamps siempre en ISO 8601 con timezone (`Z` o offset explícito).
4. No se valida el payload en el broker — la validación ocurre en el consumidor via los schemas Pydantic de `vigilancia_common`.
