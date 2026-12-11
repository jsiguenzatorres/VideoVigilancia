# behavior-detector

Tres avisos a partir de cómo se mueven las **cajas de persona** que detecta un YOLOX pre-entrenado en COCO (el mismo modelo que `abandoned-object-detector`; no hay que entrenar nada):

| Aviso | Qué mide | Regla (severidad) |
|---|---|---|
| **Posible pelea** | Dos personas juntas, en el mismo lugar, cuyas cajas cambian de posición relativa y de forma de manera sostenida (embestidas, empujones, brazos que se extienden) | `fight_with_scream` (alta) si hubo un grito en la misma cámara en el último minuto; si no, `fight_detected` (media) |
| **Persona en el suelo** | Caja mucho más ancha que alta durante 20 s | `person_down_after_fight` (alta) si hubo una posible pelea en esa cámara en los últimos 3 min; si no, `person_down` (media) |
| **Dos personas juntas en el cajero** | Juntas frente al cajero más de 30 s (posible coacción) | `atm_close_pair` (media) |

> **Es una heurística, no reconoce "una pelea".** Mide movimiento brusco y desordenado entre dos personas juntas. **Bailar en pareja o jugar a pelear en el lugar también lo disparan**, y una pelea "suave" (forcejeo lento) puede no alcanzar el umbral. Todos los avisos piden verificación humana. **Nada se ha probado con video real**: los umbrales salen de secuencias sintéticas. Por eso el servicio **arranca en modo en seco** (`BEHAVIOR_DRY_RUN=true`).

## Cómo decide (y por qué así)

- A ~8 fps se detectan las personas en cada fotograma y se sigue a cada una. Todo se mide en **alturas de persona por segundo**, así que no depende de la distancia a la cámara.
- Los cambios se miden contra la observación de **hace 0,5 s**, no contra el fotograma anterior: el temblor del detector no se acumula y el movimiento real sí. Fotograma a fotograma, un temblor del 4 % ya igualaba a una pelea.
- **Pelea** = en 3 s, la mediana de la "agitación" del par supera 0,55 alturas/s **y** el par no se desplaza (mediana < 0,5 alturas/s). Caminar juntos o perseguirse se descartan por lo segundo; un abrazo, una conversación o una banca, por lo primero.
- Márgenes medidos con secuencias sintéticas (temblor del detector del 2 al 6 % de la altura): pelea ≈ 0,8; abrazo, banca, conversación con gestos y caminar, entre 0,12 y 0,45.
- El aviso informa cuántas personas hay junto al par (`people`): útil para "alguien rodeado", que **no** es una alerta aparte porque un corro de gente en un recreo es lo normal.
- Se probó antes flujo óptico (Farneback) y compensación por correlación de fase: **no distinguían** una pelea de caminar a estos fps. Ver `docs/decisiones-tecnicas.md` punto 15.

## Activarlo

```powershell
# 1. Modelo COCO de personas (tiny o nano: se analiza a ~8 fps)
python scripts/export_stock_coco_model.py --variant tiny --dest services/behavior-detector/models
# 2. En .env: BEHAVIOR_CAMERAS=patio,anden_1   (y BEHAVIOR_CLOSE_PAIR_CAMERAS=cajero si hay cajero)
# 3. Migración (solo si ya tienes una base con datos):
docker compose exec -T postgres psql -U vigilancia -d vigilancia < postgres/init/009_behavior.sql
# 4. Arrancar y reiniciar el orquestador para que sincronice las reglas nuevas:
docker compose --profile behavior up -d behavior-detector
docker compose restart alert-orchestrator
```

**CPU:** para no correr el detector a 8 fps todo el día, solo analiza una cámara cuando Frigate ve gente en ella (tópico `frigate/<cámara>/person`, `BEHAVIOR_GATE=frigate`). Ese tópico **no está verificado contra un Frigate real**: si en 2 minutos no llega ningún conteo, el servicio analiza siempre y lo avisa en el log (mejor gastar CPU que dejar de vigilar). Con varias cámaras, usa `tiny`/`nano` o GPU (`BEHAVIOR_PROVIDER`).

## Calibrar en el sitio — no te la saltes

1. Deja `BEHAVIOR_DRY_RUN=true` y pon `BEHAVIOR_LOG_METRICS_SECONDS=30`: el log muestra "alertaría: fight (...)" sin publicar, y cada 30 s la agitación y la velocidad del par más reciente.
2. **2–3 días** incluyendo horas pico, recreos o salidas. Anota cada "alertaría" y compáralo con el video.
3. Ajusta `BEHAVIOR_FIGHT_AGITATION` (sube si hay falsos positivos; baja si se escapan forcejeos) y `BEHAVIOR_PROXIMITY`.
4. Prueba real con dos personas simulando un forcejeo en el lugar, y una persona acostada en el piso.
5. Si el ruido no baja, apaga `fight_detected` en `/reglas` y quédate solo con `fight_with_scream` (necesita audio en la cámara).

## Límites conocidos

- **Falsos positivos:** bailar o jugar brusco en el lugar, deportes, gente cargando algo entre dos. **Falsos negativos:** forcejeo lento, peleas en las que el detector funde a dos personas en una sola caja, personas lejanas (cajas de < 40 px) o tapadas.
- **Persona en el suelo** depende del ángulo de la cámara (desde muy arriba, alguien de pie puede verse "ancho") y la dispara quien duerme o se sienta en el piso: por eso no se sugiere para la terminal de transporte.
- **Dos personas juntas** solo tiene sentido en la cámara del cajero; no distingue un acompañante de una coacción.
- Los snapshots muestran personas: se borran a los 14 días.

## Verificar (sin cámara ni modelo)

```powershell
cd services/behavior-detector
python -m app.selftest_analysis                             # 7 casos: escenas normales, pelea, parecidos, suelo, cajero
$env:PYTHONPATH = "../common"; python -m app.selftest_service   # 6 casos: ONNX sintético, compuerta, configuración, publicación
```
