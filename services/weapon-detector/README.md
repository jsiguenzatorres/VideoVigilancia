# weapon-detector

Corre fuera de Frigate porque Frigate solo ejecuta un modelo de detección de objetos a la vez (ver `docs/decisiones-tecnicas.md`, punto 3). Lee el stream ya restreameado por go2rtc (`rtsp://frigate:8554/<camera>`) a `WEAPON_DETECTOR_FPS` cuadros/segundo, corre un modelo de detección en ONNX, y publica en `vigilancia/weapon-detector/<camera>/detection` cuando supera el umbral de confianza.

## ⚠️ Aviso de licencia antes de elegir cómo entrenar tu modelo

`app/inference.py` soporta dos formatos de modelo, seleccionables con `WEAPON_DETECTOR_MODEL_FORMAT`:

| Formato | Motor de entrenamiento | Licencia | Costo real |
|---|---|---|---|
| `yolox` (**recomendado**) | [Megvii-BaseDetection/YOLOX](https://github.com/Megvii-BaseDetection/YOLOX) | Apache-2.0 | Ninguno — libre para uso comercial/privado, código y pesos pre-entrenados incluidos |
| `yolov8` (retrocompatible) | [Ultralytics YOLOv8](https://www.ultralytics.com/license) (`yolo train`/`yolo export`) | **AGPL-3.0** | Ultralytics exige abrir **todo** este proyecto bajo AGPL-3.0, o pagar una **Enterprise License** — y afirma explícitamente que esto aplica incluso a uso puramente interno (I+D, "SaaS/API/sistema privado"), no solo si vendes el producto |

**Esta es la funcionalidad del scaffold original que no se pudo implementar "gratis" tal como estaba planteada**: entrenar con `ultralytics` (como sugería la versión anterior de este README) técnicamente requiere aceptar AGPL-3.0 para todo el repo o pagar la licencia Enterprise de Ultralytics. Para no infringir nada ni forzarte a esa decisión, se construyó una ruta equivalente con YOLOX (Apache-2.0) — ver `scripts/weapon_model/README.md` para el pipeline completo de descarga de dataset + entrenamiento + exportación.

Si ya tienes o consigues un modelo en formato `yolov8` y aceptas conscientemente el trade-off de licencia de Ultralytics (o compraste su Enterprise License), el soporte sigue ahí y funciona igual que antes.

## Lo que falta que aportes: el modelo

Este scaffold **no incluye ningún modelo entrenado** (no se versiona en git, ver `.gitignore`). Sin un archivo en `WEAPON_DETECTOR_MODEL_PATH`, el servicio falla al arrancar con un error claro — es intencional: mejor que no arranque a que "detecte" con un modelo placeholder y dé una falsa sensación de cobertura.

Para conseguir uno:

1. **Ruta recomendada (Apache-2.0, sin ataduras de licencia)**: sigue `scripts/weapon_model/README.md`. Automatiza descargar un dataset público de Roboflow Universe (CC BY 4.0) y entrenar/exportar con las propias herramientas oficiales de YOLOX. Necesitas una cuenta gratuita de Roboflow (no se puede crear por ti) y tiempo de cómputo real (horas en CPU, o GPU propia/Google Colab gratuito).
2. **Punto de partida de referencia** (sin auditoría de precisión, solo para entender el enfoque): `IterateAI/OpenThreatDetection` y `JoaoAssalim/Weapons-and-Knives-Detector-with-YOLOv8` — revisa la licencia de cada uno antes de reusar nada.

Ningún dataset/modelo de armas evaluado (en ninguna ruta) tiene auditoría de precisión independiente — revisa una muestra de las anotaciones y valida contra tu propio contexto antes de confiar en alertas críticas basadas en esto.

## Formato de salida esperado por `app/inference.py`

- `yolov8`: `(1, 4+num_clases, N)`, el formato estándar de `yolo export format=onnx`.
- `yolox`: `(1, N, 5+num_clases)` sin decodificar (exportado sin `--decode_in_inference`, que es lo que hace `scripts/weapon_model/pipeline.py export`).

Si tu modelo tiene otra arquitectura de salida, ajusta `postprocess_yolov8`/`postprocess_yolox` en `app/inference.py`. La lógica de `yolox` está validada contra un caso sintético en `scripts/weapon_model/selftest_yolox_postprocess.py`.

## Ajustar las clases (labelmap)

`WEAPON_DETECTOR_LABELS` (en `.env`, separadas por coma) debe coincidir EXACTAMENTE con el orden de clases con el que se entrenó tu modelo. `scripts/weapon_model/pipeline.py download` imprime ese orden al final.

## Escalar a más cámaras

Por defecto un solo contenedor corre un hilo por cámara (`WEAPON_DETECTOR_CAMERAS` separadas por coma). Para instalaciones grandes, considera una réplica por cámara:

```powershell
docker compose up -d --scale weapon-detector=3
```

(requiere adaptar `WEAPON_DETECTOR_CAMERAS` para que cada réplica apunte a una cámara distinta, ej. vía múltiples archivos `.env` o un override de compose por instancia — no incluido en este scaffold).
