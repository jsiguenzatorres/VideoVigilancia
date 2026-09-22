# Entrenar tu propio modelo de fuego y humo (YOLOX, sin Ultralytics)

Es el mismo pipeline que el de armas (`scripts/weapon_model/pipeline.py`) con el perfil `fire`: **YOLOX-nano (Apache-2.0)** afinado sobre un dataset abierto. No usa Ultralytics/YOLOv8 (AGPL-3.0) por las mismas razones que las armas — ver `scripts/weapon_model/README.md` y `docs/decisiones-tecnicas.md` puntos 7 y 12. Los modelos ya entrenados que publican los autores del dataset tampoco se usan: no declaran licencia.

**El modelo no existe todavía.** Este directorio deja listo todo lo automatizable; entrenar necesita tus manos: bajar el dataset (no se puede por script) y cómputo con GPU (Google Colab gratis sirve). Sin modelo, `fire-smoke-detector` se niega a arrancar, a propósito.

## Dataset: D-Fire

- [D-Fire](https://github.com/gaiasd/DFireDataset) (GAIA, Universidad Federal de Minas Gerais): más de 21 000 imágenes — 14 692 cajas de **fuego** y 11 865 de **humo**, y 9 838 imágenes sin nada (negativos, importantes para no dar falsas alarmas).
- **Licencia CC0** (verificado en su `LICENSE`: dominio público; ellos aclaran que las imágenes originales son de dominio público y que la recopilación es suya). Uso comercial libre; **piden citar** su artículo (`An automatic fire detection system based on deep convolutional neural networks for low-power, resource-constrained devices`, Neural Computing and Applications, 2022) y conviene hacerlo.
- **Se descarga a mano** desde los enlaces del README del repo (OneDrive). Hay un espejo en Kaggle de un tercero: no le verifiqué la licencia, prefiere el oficial.
- **Orden de clases: `smoke` = 0, `fire` = 1** (según la config de los propios autores, `pedbrgs/Fire-Detection/data/dfire.yaml`). Compruébalo en tu copia antes de entrenar: si los índices de las etiquetas no coinciden con `--classes`, el modelo confunde fuego con humo.

Estructura que espera el importador (la de D-Fire): `<carpeta>/train/{images,labels}` y, opcionalmente, `valid/` (o `val/`); `test/` se ignora. Si no hay validación, separa una fracción (10 %) del entrenamiento de forma reproducible.

## Pasos

```bash
cd scripts/fire_model

# 1. Convierte el dataset descargado (YOLO txt) al formato COCO que usa YOLOX.
#    Copia las imágenes (varios GB): necesitas espacio en disco.
python pipeline.py import-yolo --src /ruta/a/D-Fire --classes smoke,fire

# 2. Genera el experimento YOLOX-nano (lee el número de clases del dataset)
python pipeline.py make-exp --epochs 50

# 3. Clona YOLOX y baja el checkpoint nano (se comparte con scripts/weapon_model/)
python pipeline.py setup

# 4. Entrena. Con GPU NVIDIA: --device 0. En CPU tarda MUCHAS horas: usa Colab.
python pipeline.py train --device 0

# 5. Exporta a ONNX y cópialo a services/fire-smoke-detector/models/
python pipeline.py export

# 6. Comprueba que el ONNX carga y corre con la misma clase que usa el servicio
python pipeline.py validate --image /ruta/a/una/foto_con_fuego.jpg
```

`pipeline.py all` (encadenado) **no** aplica aquí: está pensado para el `download` de Roboflow. Ejecuta los pasos uno por uno.

Al terminar, en tu `.env`: `FIRE_SMOKE_MODEL_PATH=/app/models/fire-smoke-yolox.onnx` y `FIRE_SMOKE_LABELS=smoke,fire` (el orden que imprimió el paso 1). Luego `docker compose --profile fire-smoke up -d fire-smoke-detector`.

## Qué está verificado y qué no

- **Verificado** (`python scripts/weapon_model/selftest_import_yolo.py`): el importador con un dataset YOLO sintético — cajas normalizadas → píxeles, recorte al borde, negativos (con archivo vacío o sin archivo), ids de categoría, separación reproducible de validación, y errores claros ante clases fuera de rango o formato incorrecto; y que el `make-exp` genera un experimento que compila.
- **No verificado:** los pasos `setup`, `train`, `export` y `validate` no se pudieron ejecutar (piden PyTorch, GPU y horas). Son los mismos que el pipeline de armas, tampoco corridos de punta a punta aquí.
- **Se desconoce cuánta precisión tendrá el modelo** hasta que lo entrenes y lo pruebes con imágenes de TU sitio. D-Fire es mayormente exterior y de cámaras de vigilancia; el rendimiento en interiores (cocinas, bodegas, talleres) es una incógnita.

## Cuando ya tengas un modelo

1. `FIRE_SMOKE_DRY_RUN=true` **2–3 días** en cada sitio: registra lo que alertaría sin publicar.
2. **Falsas alarmas típicas:** vapor, humo de cocina o de cigarrillo, escapes de vehículos, reflejos del sol, luces rojas/naranjas, soldadura, prendas rojas.
3. Si un sitio da falsos positivos repetidos, guarda esas imágenes **sin etiquetas** en `train/images` (el importador las toma como negativos) y vuelve a entrenar; suele ser lo que más mejora el modelo.
4. **No sustituye** un sistema de detección y alarma de incendios certificado ni los extintores: es un aviso temprano adicional.
