# Entrenar tu propio modelo de detección de armas (sin depender de Ultralytics)

> Este mismo pipeline también entrena el detector de **fuego y humo** con el perfil `fire`
> (`scripts/fire_model/README.md`) y trae `import-yolo` para datasets en formato YOLO descargados a mano.

## El problema de licencia que esto evita

El README original de `weapon-detector` sugería entrenar con `ultralytics`
(`yolo train ...`, `yolo export format=onnx`). **Eso tiene un costo oculto**:
Ultralytics licencia YOLOv8 bajo **AGPL-3.0**, y su propia página de
licenciamiento afirma explícitamente que esto aplica **incluso a uso
puramente interno** (no solo si distribuyes o vendes el producto):

> Usar YOLO solo internamente o para I+D, o desplegarlo vía SaaS/API/sistema
> privado, requiere abrir todo tu proyecto bajo AGPL-3.0 **o** comprar una
> Ultralytics Enterprise License.

Es decir: si entrenas y usas un modelo con `ultralytics` en este sistema
(que corre como servicio de red interno — expone una API, un dashboard),
Ultralytics considera que aplican las obligaciones de AGPL-3.0. Para no
tener que abrir todo `Videovigilancia` bajo AGPL-3.0 ni pagar una licencia
Enterprise, este pipeline usa **YOLOX** (`Megvii-BaseDetection/YOLOX`), que
es **Apache-2.0** — código y pesos pre-entrenados libres para uso comercial
o privado sin licencia adicional ni atadura de copyleft de red.

`services/weapon-detector/app/inference.py` sigue soportando el formato
`yolov8` por retrocompatibilidad (si ya tienes un modelo así, o decides
aceptar el trade-off de AGPL/Enterprise), pero **el formato recomendado por
defecto para cualquier modelo nuevo es `yolox`.**

## Qué SÍ se pudo automatizar aquí, y qué no

Se automatiza: descargar tu dataset de Roboflow, generar el archivo de
experimento de YOLOX, encadenar sus propias herramientas de entrenamiento y
exportación (sin reimplementarlas), y validar que el ONNX resultante carga
correctamente con la misma clase `WeaponDetector` que usa el servicio real.

**No se pudo ejecutar el entrenamiento real en esta sesión** porque requiere
dos cosas que no se pueden generar por ti:

1. **Una cuenta gratuita de Roboflow** con su API key — crear cuentas de
   terceros a tu nombre no es algo que se pueda automatizar. Es gratis y
   toma 2 minutos en <https://universe.roboflow.com>.
2. **Cómputo real por varias horas** (idealmente GPU) para entrenar sobre un
   dataset de miles de imágenes — no es algo que se pueda simular ni acelerar.

La lógica de decodificación de salidas de YOLOX (`decode_yolox_grids` /
`postprocess_yolox` en `app/inference.py`) **sí se validó** en esta sesión
contra un caso sintético con resultado conocido — ver
`selftest_yolox_postprocess.py` (correr con `python
scripts/weapon_model/selftest_yolox_postprocess.py`, no requiere dataset ni
GPU, ya pasó en esta sesión).

## Datasets de referencia (Roboflow Universe, licencia CC BY 4.0)

Verificados en esta sesión, todos con licencia CC BY 4.0 (uso libre citando
la fuente, que es justamente lo que exige el flujo de descarga vía API):

- `zakira/weapon-detection-using-yolov8-tcxzx`
- `weopon-detection/weapon-detection-using-yolov8` (671 imágenes, 7 clases:
  Tank, Knife, Handgun, Rifle, Missile, Shotgun, Sword)
- `train-yolov8-on-custom-dataset/weapon-detect-vwfx8`

Busca más en <https://universe.roboflow.com/search?q=class%3Aweapon> — evalúa
tamaño, calidad de anotación y qué clases te interesan (armas de fuego,
cuchillos, o ambas) antes de elegir. **Ninguno de estos datasets tiene
auditoría de precisión independiente** — igual que ya advertía
`docs/decisiones-tecnicas.md` sobre los proyectos de referencia originales,
trátalos como punto de partida, no como producto terminado. Revisa
manualmente una muestra de las anotaciones antes de confiar en el modelo
resultante para alertas críticas.

## Pasos

```bash
cd scripts/weapon_model

# 1. Descarga tu dataset elegido (ejemplo con uno de los de arriba)
python pipeline.py download \
  --workspace zakira --project weapon-detection-using-yolov8-tcxzx --version 1 \
  --api-key TU_API_KEY_DE_ROBOFLOW

# 2. Genera el experimento YOLOX-nano (lee el número de clases del dataset)
python pipeline.py make-exp --epochs 50

# 3. Clona YOLOX e instala el checkpoint nano pre-entrenado (transfer learning)
python pipeline.py setup

# 4. Entrena (usa --device 0 si tienes GPU NVIDIA con CUDA; si no, deja "cpu"
#    pero espera que tarde horas — considera correr esto en Google Colab)
python pipeline.py train --device cpu

# 5. Exporta el mejor checkpoint a ONNX y cópialo a services/weapon-detector/models/
python pipeline.py export

# 6. Valida que el ONNX carga y corre con la clase real WeaponDetector
python pipeline.py validate --image /ruta/a/una/foto/de/prueba.jpg
```

Al final, en tu `.env`:

```
WEAPON_DETECTOR_MODEL_FORMAT=yolox
WEAPON_DETECTOR_MODEL_PATH=/app/models/weapons-yolox.onnx
WEAPON_DETECTOR_LABELS=<las clases que imprimió el paso 1, en ese orden exacto>
```

## Alternativa sin entrenar nada (por ahora)

Si no quieres entrenar todavía, el comportamiento actual del scaffold (fallar
rápido con un error claro si no hay modelo en `services/weapon-detector/models/`)
es intencional y correcto: es preferible que el servicio no arranque a que
arranque "detectando" con un modelo placeholder y genere una falsa sensación
de cobertura. Deja `weapon-detector` apagado (`docker compose up` sin ese
servicio, o coméntalo del compose) hasta tener un modelo real.
