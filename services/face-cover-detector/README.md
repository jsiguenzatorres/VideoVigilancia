# face-cover-detector

Detecta **rostro cubierto** (pasamontañas, casco integral, según las clases de tu modelo) en cámaras cercanas al rostro — cajeros automáticos, mostradores de agencias. Lee cada cámara desde go2rtc (Frigate) a ~2 fotogramas/s con un modelo YOLOX (ONNX) y publica en MQTT cuando la detección se **confirma en el tiempo**.

> **Necesita un modelo que aún no existe:** hay que entrenarlo (`scripts/face_cover_model/README.md`; dataset de Roboflow con tu API key + GPU/Colab). Sin `face-cover-yolox.onnx` el servicio **no arranca**, a propósito.
>
> **No identifica a nadie.** No hay reconocimiento facial ni biometría: solo detecta que el rostro está cubierto. Igual es video de personas: retención de snapshots de 14 días y letreros en el sitio.

## Qué alerta es una política, no algo técnico

`FACE_COVER_ALERT_LABELS` decide qué clases disparan el aviso; por defecto solo `balaclava` y `full-face-helmet`. La mascarilla (uso sanitario habitual), la gorra y las gafas quedan **fuera**. En un cajero de un país con muchos motociclistas, el casco integral puede ser normal: decídelo con el cliente. El aviso dice "verifica en vivo, no implica delito"; lo revisa una persona.

**`FACE_COVER_LABELS` es obligatorio y no tiene valor por defecto**: son las clases del modelo en el orden exacto del entrenamiento (las que imprime `pipeline.py download`). Un orden equivocado etiqueta mal cada detección. Los nombres se comparan sin distinguir mayúsculas ni guiones/espacios (`full-face helmet` = `Full_Face_Helmet`), y el servicio se niega a arrancar si una clase de alerta no existe en el modelo.

## Confirmación temporal

Un solo fotograma casi nunca basta (una mano en la cara, un gorro, un mal ángulo). Se alerta con **3 detecciones en 5 s** (`FACE_COVER_HITS`, `FACE_COVER_WINDOW_SECONDS`) de cualquiera de las clases que alertan, **contadas juntas** (da igual que el modelo alterne entre `balaclava` y casco entre fotogramas), con caja de al menos el 0,5 % del fotograma. Tras un aviso, esa cámara queda en silencio 5 min. Regla `face_covered` (severidad media, apagable desde `/reglas`); se sugiere para cooperativa/banco, tienda y negocio, **no** para transporte.

## Activarlo

```powershell
# 1. Entrena el modelo -> services/face-cover-detector/models/face-cover-yolox.onnx
# 2. En .env: FACE_COVER_CAMERAS=cajero  FACE_COVER_LABELS=<clases en orden>  FACE_COVER_ALERT_LABELS=<las que alertan>
# 3. Migración (solo si ya tienes una base con datos):
docker compose exec -T postgres psql -U vigilancia -d vigilancia < postgres/init/008_face_cover.sql
# 4. Arrancar y reiniciar el orquestador para que sincronice la regla:
docker compose --profile face-cover up -d face-cover-detector
docker compose restart alert-orchestrator
```

Los snapshots (con la caja dibujada) quedan en `/media/frigate/exports/face-cover-detector/`.

## Colocación de la cámara y calibración

- El rostro debe verse **grande y de frente** (cámara del propio cajero o mostrador). En una cámara de pasillo, con rostros de pocos píxeles, no funciona.
- Empieza con `FACE_COVER_DRY_RUN=true` **2–3 días**: registra "alertaría: balaclava (3 detecciones en 5 s, confianza 0.83)" sin publicar. Cada línea es un falso positivo o un hallazgo; ajusta `FACE_COVER_CONFIDENCE`, `FACE_COVER_HITS` y `FACE_COVER_ALERT_LABELS`.

## Límites conocidos

- Nada se ha probado con un modelo real ni con cámaras: solo tensores y tiempo sintéticos.
- Falsos positivos esperables: mano sobre la cara, bufanda o cuello alto, capucha, gafas grandes, casco de moto llevado en la mano. Y falsos negativos con poca luz o rostros de perfil.
- Una persona con rostro cubierto por razones de salud o religiosas alerta si la clase está activa: por eso el aviso pide verificación humana y la política es del cliente.

## Verificar (sin modelo ni cámara)

```powershell
cd services/face-cover-detector
$env:PYTHONPATH = "../common"; python -m app.selftest_service
```
8 casos: decodificación y NMS por clase, normalización de nombres, filtros, confirmación temporal y conjunta, validación de la configuración, y publicación con su contrato.
