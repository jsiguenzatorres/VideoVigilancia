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

## Reglas de diseño

1. Cualquier servicio nuevo que publique debe usar `vigilancia/<nombre-del-servicio>/...` como prefijo.
2. Todo publicador de eventos de seguridad debe configurar **Last Will and Testament** (`vigilancia/<servicio>/<camera>/status`, retain=true) para que `alert-orchestrator` sepa si un detector se cayó.
3. Los payloads son JSON UTF-8, timestamps siempre en ISO 8601 con timezone (`Z` o offset explícito).
4. No se valida el payload en el broker — la validación ocurre en el consumidor via los schemas Pydantic de `vigilancia_common`.
