# Arquitectura

## Diagrama lógico

```
                         ┌────────────────────────────────────────┐
                         │              Cámaras IP/WiFi            │
                         │        (RTSP/ONVIF, red local)          │
                         └───────────────────┬──────────────────────┘
                                              │ RTSP
                                              ▼
                         ┌────────────────────────────────────────┐
                         │                 Frigate                 │
                         │  NVR + go2rtc (restream) + IA local:    │
                         │  - Detección de objetos (person/car/...)│
                         │  - LPR nativo (placas)                  │
                         │  - Reconocimiento facial nativo         │
                         │  - audio_detection (YAMNet: scream,     │
                         │    gunshot, glass, alarm, speech...)    │
                         │  - audio_transcription (Whisper, bajo   │
                         │    demanda, solo speech)                │
                         │  - review.genai (Ollama): threat_level  │
                         │  - semantic_search (Jina CLIP)          │
                         └───┬─────────────────┬──────────────┬────┘
                    MQTT     │        RTSP      │      REST API │
              (frigate/*)    │    (go2rtc:8554) │  (export,     │
                              │                  │   events)     │
                 ┌────────────┘                  │               │
                 ▼                                ▼               ▼
        ┌──────────────────┐           ┌──────────────────┐  ┌──────────────────┐
        │  weapon-detector   │           │    audio-risk     │  │   gdrive-backup   │
        │  YOLOv8 ONNX sobre  │           │  keyword-matching  │  │  export clip +    │
        │  el stream go2rtc   │           │  sobre transcript  │  │  sube a Drive     │
        └─────────┬──────────┘           └─────────┬──────────┘  └─────────┬──────────┘
                   │ MQTT (vigilancia/*)             │ MQTT                 │ MQTT (status)
                   └───────────────┬──────────────────┘                     │
                                   ▼                                        │
                        ┌────────────────────┐                              │
                        │  alert-orchestrator  │◄─────────────────────────────┘
                        │  motor de reglas +    │  (se suscribe a alertas para
                        │  notificadores        │   disparar el backup de clips)
                        └──────────┬────────────┘
                                   │ Telegram / email / webhook / Home Assistant
                                   ▼
                          Usuario / integraciones

        ┌───────────────────────────────────────────────────────────┐
        │              Google Drive (dos mecanismos en paralelo)      │
        │  gdrive-backup: clips de alertas (API, disparado por MQTT)  │
        │  gdrive-continuous-sync: grabación completa (rclone, loop   │
        │  periódico sobre /media/frigate/recordings)                 │
        └───────────────────────────────────────────────────────────┘

        ┌──────────────────┐        ┌──────────────────┐
        │     Postgres       │◄──────┤    api-backend     │◄────── frontend (dashboard)
        │  eventos, alertas,  │       │  REST + WS, RBAC   │
        │  placas, rostros,   │       │  (scaffold)        │
        │  usuarios/roles     │       └──────────────────┘
        └──────────────────┘
```

## Principio rector

**No se modifica el código fuente de ningún proyecto de terceros.** Frigate, Mosquitto, Postgres y Ollama corren como imágenes oficiales sin fork. Todo el código propio vive en `services/` y se limita a:

1. Orquestar/combinar eventos que Frigate ya genera (MQTT, API REST).
2. Cubrir los huecos que el ecosistema open source no resuelve (ver `docs/decisiones-tecnicas.md`): detección de armas, backup a Google Drive, keyword-matching de audio, alertas multicanal con reglas de negocio, y un dashboard con roles.

## Por qué Frigate es el núcleo

Ver la investigación completa en `docs/investigacion/`. Resumen: Frigate (MIT, ~35k estrellas, activo) es el único NVR open source evaluado que trae, sin coste y sin fork, detección de objetos por IA local, LPR, reconocimiento facial, detección de eventos de audio y clasificación de amenaza vía GenAI — todo configurable por YAML. Esto reemplaza lo que en el diseño original se planeaba cubrir con FastALPR + Double Take + CompreFace por separado.

## Por qué microservicios separados para armas, audio-riesgo y backup

- **weapon-detector**: Frigate solo puede correr un modelo de detección de objetos a la vez (limitación confirmada, issue oficial `blakeblackshear/frigate#19720` abierto para soportar múltiples modelos). Añadir la clase "gun"/"knife" a Frigate directamente implicaría perder la detección de person/car salvo que se reentrene un modelo combinado. Por eso el detector de armas corre como proceso independiente, leyendo el mismo stream ya restreameado por go2rtc (`rtsp://frigate:8554/<camera>`), y publica sus propios eventos MQTT que el orquestador combina con los de Frigate.
- **gdrive-backup**: no existe ningún patrón oficial ni comunitario consolidado para esto en el ecosistema investigado. Se construye a medida, disparado por alertas (no por sincronización masiva) para controlar cuota de Google Drive.
- **audio-risk**: la transcripción de Frigate es bajo demanda y sin keyword-matching. Este servicio dispara la transcripción cuando detecta un evento `speech` y aplica las reglas de palabras clave propias.

## Contrato de comunicación

Ver `docs/mqtt-contract.md` para el detalle completo de topics, payloads y QoS. Regla general: los servicios propios **solo leen** el namespace `frigate/*` (nunca publican ahí) y **publican bajo `vigilancia/*`**, evitando cualquier colisión con la configuración interna de Frigate.
