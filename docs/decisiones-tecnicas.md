# Decisiones técnicas (ADR resumido)

Registro de decisiones de arquitectura y por qué se tomaron, basado en la investigación documentada en `docs/investigacion/`.

## 1. Frigate como núcleo NVR

**Decisión**: usar Frigate (imagen oficial `ghcr.io/blakeblackshear/frigate`, MIT) sin fork, en vez de ZoneMinder, Shinobi o Kerberos Agent.

**Por qué**: es el único evaluado con detección de objetos por IA local nativa, y desde la v0.16 (ago-2025) trae LPR y reconocimiento facial nativos y gratuitos. ZoneMinder carece de IA moderna; Shinobi tiene términos de licencia sin resolver para uso comercial (ver investigación); Kerberos Agent no tiene IA propia.

**Trade-off aceptado**: Frigate desaconseja oficialmente CPU-only en producción y cámaras WiFi por fiabilidad — el usuario debe planear hardware de aceleración y, si puede, cableado.

## 2. Se descarta Double Take + CompreFace

**Decisión**: no integrar Double Take/CompreFace para reconocimiento facial; usar solo `face_recognition` nativo de Frigate.

**Por qué**: Frigate documenta explícitamente que combinar su reconocimiento facial nativo con Double Take genera conflicto en el campo `sub_label`. Sumar un servicio adicional sin necesidad real añade complejidad operativa (un contenedor más, otro modelo que mantener) a cambio de una madurez marginal, dado que el nativo ya es gratis y suficiente para el caso de uso.

**Cuándo reconsiderar**: si en producción la precisión del reconocimiento facial nativo resulta insuficiente (hay reportes comunitarios no oficiales de mejor calidad de snapshot con Double Take), se puede reintroducir desactivando `face_recognition` nativo primero.

## 3. Detección de armas como microservicio separado, no como clase custom en Frigate

**Decisión**: `weapon-detector` corre fuera de Frigate, leyendo el stream restreameado por go2rtc.

**Por qué**: Frigate solo ejecuta un modelo de detección de objetos a la vez (confirmado en código y en el issue oficial abierto `blakeblackshear/frigate#19720`, "Support for Multiple ONNX Models in Detection Pipeline", sin fecha de resolución). Entrenar un modelo custom con clases "gun"/"knife" reemplazaría la detección de person/car salvo que se combine en un único dataset — no es viable a corto plazo. Un microservicio externo evita ese trade-off a costa de duplicar la decodificación del stream de video.

**Riesgo aceptado**: ni OpenThreatDetection ni Weapons-and-Knives-Detector-YOLOv8 (los proyectos de referencia investigados) tienen auditorías de precisión independientes ni actividad reciente — se usan solo como punto de partida arquitectónico, no como modelo final de producción. El usuario deberá evaluar/reentrenar con su propio dataset antes de confiar en alertas críticas basadas en esto.

## 4. Backup a Google Drive: dos mecanismos en paralelo (eventos + grabación completa)

**Decisión (actualizada)**: se mantienen **dos servicios separados y complementarios**, no uno solo:

- `gdrive-backup`: sube solo clips vinculados a alertas (`GDRIVE_BACKUP_MIN_SEVERITY`), vía API de Google Drive con una service account, disparado por MQTT en cuanto llega una alerta. Usa `/media/frigate/exports`, que Frigate no purga automáticamente por retención.
- `gdrive-continuous-sync`: sube la grabación continua completa (`/media/frigate/recordings`) con `rclone sync` corriendo en loop cada `GDRIVE_SYNC_INTERVAL_SECONDS`. Requiere `record.continuous.days > 0` en la config de Frigate (habilitado por defecto, 3 días de colchón local).

**Por qué el cambio**: la decisión original (solo eventos) priorizaba controlar cuota de Drive por defecto, ya que la investigación no encontró ningún patrón oficial ni comunitario consolidado para backup masivo. Tras confirmarlo explícitamente, el usuario pidió también el respaldo del video completo, no solo lo relacionado a alertas — se añade `gdrive-continuous-sync` en vez de modificar `gdrive-backup`, manteniendo la separación de responsabilidades (un servicio dirigido por eventos con registro en Postgres, otro de sincronización masiva sin esa granularidad).

**Trade-off aceptado y ahora explícito para el usuario** (ver `services/gdrive-continuous-sync/README.md`): esto consume mucho más almacenamiento y cuota de Drive que el enfoque solo-eventos — probablemente requiere Google Workspace/Google One con más espacio que la cuenta gratuita de 15GB, y puede saturar el ancho de banda de subida si el intervalo de sync es muy corto.

## 5. Stack propio: Python + FastAPI

**Decisión**: todos los microservicios propios (`alert-orchestrator`, `weapon-detector`, `gdrive-backup`, `audio-risk`, `api-backend`) están en Python.

**Por qué**: mismo lenguaje que Frigate y que las librerías de IA relevantes (ultralytics/YOLO, onnxruntime, whisper), permite reutilizar directamente el conocimiento de los repos de referencia investigados sin puente entre lenguajes.

## 6. Base de datos propia (Postgres) en paralelo a la de Frigate (SQLite)

**Decisión**: Frigate mantiene su propio `frigate.db` (SQLite) para sus datos internos; el sistema propio tiene su propio Postgres para eventos unificados, usuarios/roles, listas de vigilancia y logs de backup/notificación.

**Por qué**: Frigate no expone gestión de usuarios/roles ni un modelo de datos pensado para combinarse con fuentes externas (armas, audio). Espejar/enriquecer los eventos relevantes de Frigate hacia una base propia (vía MQTT, tabla `events`) permite construir el dashboard con RBAC sin tocar el SQLite interno de Frigate.

## 7. Hardware de aceleración: no asumido, configurable por variante

**Decisión**: `FRIGATE_CONFIG_VARIANT` (`cpu`/`openvino`/`tensorrt`/`coral`) selecciona qué `config.<variante>.yml` y qué overlay de `docker-compose.accel.<variante>.yml` se usan.

**Por qué**: no se pudo confirmar con el usuario qué hardware tiene disponible. En vez de asumir uno y bloquear el arranque en otro hardware, se deja explícitamente configurable, documentando que CPU-only no es apto para producción según la propia documentación de Frigate.
