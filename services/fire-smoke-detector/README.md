# fire-smoke-detector

Detecta **fuego y humo** en las cámaras con un modelo YOLOX (ONNX). Lee cada cámara desde go2rtc (Frigate) a ~2 fotogramas/s, y publica en MQTT cuando una detección se **confirma en el tiempo**.

> **Necesita un modelo que aún no existe:** hay que entrenarlo (`scripts/fire_model/README.md`, dataset D-Fire CC0 + GPU/Colab). Sin `fire-smoke-yolox.onnx` el servicio **no arranca**, a propósito: es mejor que arrancar "vigilando" con nada y dar una falsa sensación de cobertura. Apoyo a la alarma de incendios del sitio, **no la sustituye**.

## Por qué confirma en el tiempo

Un solo fotograma con "fuego" casi nunca es un incendio: reflejos, luces rojas, atardeceres, vapor y humo de cigarrillo dan detecciones sueltas. Se alerta cuando una clase acumula N fotogramas con detección dentro de una ventana:

| Clase | Detecciones | Ventana | Umbral de confianza | Regla | Severidad |
|---|---|---|---|---|---|
| fuego | 3 | 10 s | 0.5 | `fire_detected` | crítica |
| humo | 5 | 30 s | 0.5 | `smoke_detected` | alta |

Además cuentan solo cajas de al menos `FIRE_SMOKE_MIN_AREA_FRACTION` (0,1 %) del fotograma (filtra lucecitas lejanas), un fotograma cuenta una vez por clase aunque tenga varias cajas, y tras un aviso esa clase queda en silencio `FIRE_SMOKE_COOLDOWN_SECONDS` (120 s) en esa cámara. Fuego y humo se confirman por separado y cada uno se puede apagar desde `/reglas`. Las cajas de fuego y humo que se solapan se conservan ambas (NMS por clase).

## Activarlo

```powershell
# 1. Entrena el modelo (scripts/fire_model/README.md) -> services/fire-smoke-detector/models/fire-smoke-yolox.onnx
# 2. En .env: FIRE_SMOKE_CAMERAS=bodega,cocina   y FIRE_SMOKE_LABELS con el orden del entrenamiento (smoke,fire)
# 3. Migración de la fuente de eventos (solo si ya tienes una base con datos):
docker compose exec -T postgres psql -U vigilancia -d vigilancia < postgres/init/006_fire_smoke.sql
# 4. Arrancar y reiniciar el orquestador para que sincronice las reglas:
docker compose --profile fire-smoke up -d fire-smoke-detector
docker compose restart alert-orchestrator
```

Los snapshots (con la caja dibujada) quedan en `/media/frigate/exports/fire-smoke-detector/` y se borran a los `FIRE_SMOKE_SNAPSHOT_RETENTION_DAYS` (30) días.

## Calibrar antes de fiarte

Arranca con `FIRE_SMOKE_DRY_RUN=true` **2–3 días por sitio**: registra "alertaría: fire (3 detecciones en 10 s, confianza 0.83)" sin publicar nada. Cada línea es un falso positivo o un hallazgo. Ajusta `*_CONFIDENCE`, `*_HITS`, `*_WINDOW_SECONDS` y `MIN_AREA_FRACTION` con eso a la vista. Si un sitio insiste en falsos positivos (cocina con vapor), reentrena añadiendo esas imágenes como negativos.

## Límites conocidos

- Nada se ha probado con un modelo real ni con cámaras: la lógica de decodificación, filtros y confirmación está verificada con tensores y tiempo sintéticos.
- El humo es amorfo y confundible (vapor, niebla, polvo): espera más falsos positivos que con el fuego.
- Con 2 fps y CPU, cada cámara consume una inferencia YOLOX-nano por fotograma; para varias cámaras considera GPU (`FIRE_SMOKE_PROVIDER`).
- Detecta lo que se ve en cámara: fuego dentro de una pared o humo fuera de cuadro no.

## Verificar (sin modelo ni cámara)

```powershell
cd services/fire-smoke-detector
$env:PYTHONPATH = "../common"; python -m app.selftest_service
```
10 casos: decodificación y orden de clases, NMS por clase, filtros, confirmación temporal (destello suelto, ventana, cooldown, fuego y humo por separado), configuración, y publicación con su contrato.
