# abandoned-object-detector

Detecta bultos (mochila/bolso/maleta) que permanecen inmóviles y sin ninguna
persona cerca durante `ABANDONED_OBJECT_STATIONARY_SECONDS` — el caso de
seguridad clásico en terminales de transporte público. Corre fuera de
Frigate por el mismo motivo que `weapon-detector` (un solo modelo de
detección a la vez en Frigate, ver `docs/decisiones-tecnicas.md` punto 3):
lee el stream ya restreameado por go2rtc (`rtsp://frigate:8554/<camera>`).

## A diferencia de weapon-detector: no hace falta entrenar nada

`backpack`, `handbag` y `suitcase` ya son clases del dataset COCO estándar
con el que se entrena cualquier modelo YOLOX/YOLOv8 "de fábrica" — no se
necesita un dataset propio ni fine-tuning. Solo hace falta el checkpoint
COCO pre-entrenado en formato ONNX:

```bash
python scripts/export_stock_coco_model.py --variant s
```

Descarga el checkpoint oficial de YOLOX (Apache-2.0, Megvii-BaseDetection)
y lo exporta a `services/abandoned-object-detector/models/coco-yolox.onnx`.
Variantes: `nano` (más rápido) a `m` (más preciso) — para bultos pequeños a
distancia, `s` suele ser un mejor punto de partida que `nano`.

## Cómo decide "abandonado" (`app/tracker.py`)

1. Por cada frame, se detectan personas y bultos (backpack/handbag/suitcase).
2. Cada bulto se sigue entre frames por proximidad de su centroide (técnica
   clásica de "centroid tracking" — no hace falta un tracker sofisticado
   porque un bulto abandonado, por definición, casi no se mueve).
3. Si un bulto lleva `ABANDONED_OBJECT_STATIONARY_SECONDS` sin desplazarse
   más de un pequeño margen de tolerancia, Y ninguna persona detectada en
   ese frame está a menos de `ABANDONED_OBJECT_PERSON_DISTANCE_PX` de su
   centroide, se dispara UNA alerta para ese track (no se repite mientras
   siga ahí).

Ajusta ambos umbrales en `.env` según la escena real (una cámara muy amplia
necesita un `PERSON_DISTANCE_PX` mayor que un primer plano de una banca).

## Servicio opcional

No arranca con `docker compose up -d` solo — está detrás del profile
`abandoned-object` (igual que `occupancy-monitor`) para no crashear en loop
si `ABANDONED_OBJECT_CAMERAS` está vacío:

```bash
docker compose --profile abandoned-object up -d abandoned-object-detector
```

## Validado en esta sesión (sin cámara real)

- La lógica de tracking/estacionariedad/proximidad-a-persona se validó con
  `app/selftest_tracker.py` (4 escenarios sintéticos, sin necesidad de video
  real ni de un modelo ONNX) — corre con
  `python services/abandoned-object-detector/app/selftest_tracker.py`.
- El pre/postprocesamiento ONNX (`app/inference.py`) es el mismo código ya
  validado en `services/weapon-detector/app/inference.py` (modo `yolox`,
  ver su self-test en `scripts/weapon_model/selftest_yolox_postprocess.py`).
- El labelmap COCO-80 se verificó contra
  `yolox.data.datasets.coco_classes.COCO_CLASSES` del repo oficial — los
  índices de "backpack" (24), "handbag" (26) y "suitcase" (28) están
  confirmados, no adivinados.

**No verificado**: el comportamiento real contra un feed de cámara con
personas y bultos de verdad (sensibilidad/umbrales de `STATIONARY_SECONDS` y
`PERSON_DISTANCE_PX` van a necesitar ajuste fino en sitio — los valores por
defecto son un punto de partida razonable, no un resultado calibrado).
