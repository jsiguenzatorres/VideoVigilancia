# camera-tamper-detector

Detecta **sabotaje de cámara** con visión clásica (OpenCV) — sin modelo de IA, sin GPU, sin licencias de terceros. Lee el stream de cada cámara desde go2rtc (Frigate) a ~1 fotograma/s y publica en MQTT cuando una condición se sostiene:

| Tipo | Qué significa | Cómo se detecta | Espera por defecto |
|---|---|---|---|
| `covered` | Lente tapado u obstruido (pintura, tela, mano) | contraste casi nulo **y** nitidez ≪ la habitual | 20 s |
| `defocused` | Lente desenfocado, sucio o manipulado (también niebla/lluvia) | nitidez ≪ la habitual, con contraste normal | 30 s |
| `moved` | Cámara movida o redirigida | los bordes de una imagen de referencia ya no están (normalizado contra el azar) | 45 s |
| `no_signal` | Cable cortado, cámara apagada o red caída | sin fotogramas nuevos desde go2rtc | 60 s |

Cada tipo tiene **su propia regla** en `rules.yml` (`camera_covered`, `camera_moved`, `camera_defocused`, `camera_no_signal`), con su texto de alerta, y se puede apagar por separado desde el dashboard (`/reglas`): por ejemplo, `camera_no_signal` en un sitio con red inestable.

## Cómo aprende

La "línea base" (nitidez y densidad de bordes habituales) es una media móvil que **solo se actualiza mientras la cámara se ve normal**: un atardecer gradual se absorbe; tapar el lente de golpe, no. La imagen de referencia para `moved` se refresca cada 10 min mientras todo está normal. Una cámara que sigue "movida" tras `TAMPER_MOVED_ADOPT_SECONDS` (30 min) se da por reubicada y la escena nueva pasa a ser la normal (si no fue a propósito, ya tuviste 30 min de avisos). `covered` y `defocused` **nunca** se dan por normales. Mientras una condición persista se repite el aviso cada `TAMPER_REPEAT_SECONDS`; al normalizarse se registra en el log.

### Arranque con la cámara tapada o desenfocada

Un fotograma solo se acepta como referencia (y para la línea base) si tiene contraste (`std` ≥ 12), nitidez
(≥ `min_baseline_sharpness`, 15) y bordes (≥ 0,5 % de los píxeles). Si el servicio arranca con el lente tapado,
desenfocado o sin detalle, **espera** al primer fotograma válido y lo deja en el log (`espero uno válido…` una sola
vez, luego `referencia fijada…`); antes quedaba una referencia vacía y `moved` no podía saltar hasta el refresco de
10 min. Los fotogramas malos del calentamiento no ensucian la línea base, y desde que hay un primer fotograma válido
`covered`/`defocused` se vigilan contra lo aprendido aun sin terminar el calentamiento. Límite: si **nunca** hubo un
fotograma válido no hay con qué comparar, así que no se alerta (indistinguible de una escena plana de base).

## Activarlo

```powershell
# 1. En .env: TAMPER_CAMERAS=cajero,patio_buses   (nombres tal como están en go2rtc/Frigate)
# 2. Migración de la fuente de eventos (solo si ya tienes una base con datos):
docker compose exec -T postgres psql -U vigilancia -d vigilancia < postgres/init/005_camera_tamper.sql
# 3. Arrancar (y reiniciar el orquestador para que sincronice las reglas nuevas):
docker compose --profile camera-tamper up -d camera-tamper-detector
docker compose restart alert-orchestrator
```

Los snapshots quedan en `/media/frigate/exports/camera-tamper-detector/`. Consumo: decodifica el stream completo de cada cámara aunque analice a 320 px; si defines un sub-stream de baja resolución en go2rtc, usa `TAMPER_STREAM_TEMPLATE={camera}_sub`.

## Calibración por sitio — no te la saltes

Los umbrales de fábrica salen de **imágenes sintéticas**, no de cámaras reales. Antes de fiarte de ellos en un cliente:

1. `TAMPER_DRY_RUN=true` y `TAMPER_LOG_METRICS_SECONDS=60`: registra lo que alertaría, sin publicar, y las métricas actuales contra la línea base (`docker compose logs -f camera-tamper-detector`).
2. Déjalo **2–3 días** incluyendo noches y cambios de luz. Cada "alertaría" es un falso positivo (o un hallazgo real).
3. Ajusta con las métricas a la vista (`TAMPER_BLUR_RATIO`, `TAMPER_COVERED_MAX_STD`, `TAMPER_MOVED_MAX_RETENTION`, `TAMPER_MIN_BASELINE_SHARPNESS`) y pasa a `false`.
4. Prueba de verdad: tapa el lente con la mano, gíralo, desconecta el cable. Debe avisar.

## Límites conocidos (medidos con escenas sintéticas)

- **Un objeto grande que entra al encuadre** (autobús) no alerta hasta que tapa ~70 % o más; hacia el 90 % se lee como `moved`. Con parte del encuadre siempre ocupado por vehículos, calibra `TAMPER_MOVED_MAX_RETENTION`.
- **Bajones bruscos de luz sostenidos** (luces que se apagan) a ≤ 50 % de brillo se leen como `defocused`, y a ≤ 35 % como `covered`: la cámara efectivamente quedó ciega, pero en una oficina con luces apagadas cada noche y sin infrarrojo alertaría cada noche → excluye esa cámara o apaga el tipo. El cambio de modo día/noche por infrarrojo **no se probó**.
- Escenas **sin detalle de base** (muy oscuras o planas, nitidez < `TAMPER_MIN_BASELINE_SHARPNESS`) no se vigilan: no hay nada que perder.
- No distingue sabotaje de causas ambientales (niebla, agua en el lente, telaraña) ni `no_signal` de una caída de red.
- Una vibración de ~2 px (viento) no cuenta como movimiento; un cambio sutil y muy gradual de encuadre tampoco se detecta.
- Nada de esto se ha probado contra video real de una cámara: solo escenas sintéticas y un archivo de video para el lector.

## Verificar (sin cámara)

```powershell
python services/camera-tamper-detector/app/selftest_analyzer.py
```
11 escenarios con tiempo simulado: vida normal, atardecer, obstrucción breve, cada tipo de sabotaje, repetición/adopción, escena plana y sin señal (requiere `opencv-python-headless` y `numpy`).
