# weapon-detector

Corre fuera de Frigate porque Frigate solo ejecuta un modelo de detección de objetos a la vez (ver `docs/decisiones-tecnicas.md`, punto 3). Lee el stream ya restreameado por go2rtc (`rtsp://frigate:8554/<camera>`) a `WEAPON_DETECTOR_FPS` cuadros/segundo, corre un modelo YOLOv8 en ONNX, y publica en `vigilancia/weapon-detector/<camera>/detection` cuando supera el umbral de confianza.

## Lo que falta que aportes: el modelo

Este scaffold **no incluye ningún modelo entrenado** (no se versiona en git, ver `.gitignore`). Coloca tu `.onnx` en `models/weapons-yolov8.onnx` y ajusta `DEFAULT_LABELS` en `app/inference.py` para que coincida con el orden de clases con el que se entrenó.

Opciones para conseguir/entrenar uno (evaluadas en la investigación, ninguna con auditoría de precisión independiente — trátalas como punto de partida, no como producto terminado):

1. **Reentrenar con tu propio dataset** (recomendado para uso serio): usa Roboflow Universe como base de datasets de armas/cuchillos (buscar "weapon detection", "knife detection") y entrena con `ultralytics` (`yolo train ...`), luego exporta con `yolo export format=onnx`.
2. **Punto de partida de referencia**: los repos `IterateAI/OpenThreatDetection` y `JoaoAssalim/Weapons-and-Knives-Detector-with-YOLOv8` (ver `docs/investigacion/`) documentan arquitecturas similares — útiles para entender el enfoque, pero ambos con actividad inactiva y sin auditoría de precisión.

## Formato de salida esperado

`app/inference.py` asume el formato de exportación estándar de `ultralytics` (`(1, 4+num_clases, N)`). Si tu modelo tiene otra arquitectura de salida, ajusta `_postprocess`.

## Escalar a más cámaras

Por defecto un solo contenedor corre un hilo por cámara (`WEAPON_DETECTOR_CAMERAS` separadas por coma). Para instalaciones grandes, considera una réplica por cámara:

```powershell
docker compose up -d --scale weapon-detector=3
```

(requiere adaptar `WEAPON_DETECTOR_CAMERAS` para que cada réplica apunte a una cámara distinta, ej. vía múltiples archivos `.env` o un override de compose por instancia — no incluido en este scaffold).
