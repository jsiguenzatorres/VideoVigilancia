# Entrenar tu propio modelo de rostro cubierto (YOLOX, sin Ultralytics)

Es el mismo pipeline que el de armas (`scripts/weapon_model/pipeline.py`) con el perfil `facecover`: **YOLOX-nano (Apache-2.0)** afinado sobre un dataset abierto. No usa Ultralytics/YOLOv8 (AGPL-3.0) — ver `scripts/weapon_model/README.md` y `docs/decisiones-tecnicas.md` puntos 7 y 14.

**El modelo no existe todavía.** Entrenar necesita tu cuenta gratuita de Roboflow (API key) y cómputo con GPU (Google Colab gratis sirve). Sin modelo, `face-cover-detector` se niega a arrancar, a propósito.

## Qué se detecta — y qué NO

Se detecta que el **rostro está cubierto** (pasamontañas, casco integral, mascarilla...). **No se reconoce ni se identifica a nadie**: no hay biometría, no se guarda ninguna plantilla facial. Sigue siendo video de personas: los snapshots de alerta tienen retención corta (14 días por defecto) y el sitio debería avisarlo con letreros.

## Dataset

- **Candidato:** [face-cover detection](https://universe.roboflow.com/thirdvisionfacecoverdetectionbackup/face-cover-detection) en Roboflow Universe (workspace `thirdvisionfacecoverdetectionbackup`, proyecto `face-cover-detection`). **Según un buscador**: ≈2 700 imágenes, 6 clases (`balaclava`, `cap`, `dim environment`, `eyes`, `face-mask`, `full-face helmet`), licencia **CC BY 4.0** (uso libre **citando la fuente**).
- **No pude abrir su página (HTTP 403), así que no verifiqué** los nombres exactos de las clases, el número de versión, la licencia ni la calidad de las anotaciones. Compruébalo tú al descargar: el paso `download` imprime las clases reales y su orden. Clases como `dim environment` o `eyes` parecen ruido o poses parciales, no algo que deba alertar.
- Otro dataset visto, [Helmet-Mask-Detection](https://universe.roboflow.com/swteamproject/helmet-mask-detection) (5 clases: Head, Helmet, Mask, No_Mask, No_helmet, CC BY 4.0), es de seguridad industrial (casco de obra): no sirve directamente.
- **Ninguno tiene una auditoría de precisión independiente.** Revisa a mano una muestra de las anotaciones antes de confiar en el modelo.

## Pasos

```bash
cd scripts/face_cover_model

# 1. Descarga el dataset (necesitas tu API key de Roboflow y el número de versión que ves en la página)
python pipeline.py download --workspace thirdvisionfacecoverdetectionbackup --project face-cover-detection \
  --version N --api-key TU_API_KEY
#    -> imprime las clases EN ORDEN: guárdalas, son tu FACE_COVER_LABELS

# 2. Experimento YOLOX-nano
python pipeline.py make-exp --epochs 50

# 3. Clona YOLOX y baja el checkpoint nano (compartido con scripts/weapon_model/)
python pipeline.py setup

# 4. Entrena (GPU: --device 0; en CPU tarda muchas horas: usa Colab)
python pipeline.py train --device 0

# 5. Exporta a ONNX y cópialo a services/face-cover-detector/models/
python pipeline.py export

# 6. Comprueba que carga y corre con la misma clase que usa el servicio
python pipeline.py validate --image /ruta/a/una/foto.jpg
```

`pipeline.py all` encadena los pasos, pero conviene ir uno por uno. Si prefieres otro dataset en formato YOLO ya descargado, usa `import-yolo --src ... --classes a,b,c` (ver `scripts/fire_model/README.md`).

## Configurar qué alerta (política del sitio)

En `.env`: `FACE_COVER_LABELS` = las clases del paso 1, en ese orden, y `FACE_COVER_ALERT_LABELS` = **cuáles alertan**. Es una decisión del cliente:

| Clase (ejemplo) | ¿Alertar? |
|---|---|
| pasamontañas / `balaclava` | Sí (por defecto) |
| casco integral / `full-face helmet` | Sí (por defecto), pero **en muchos cajeros hay motociclistas legítimos**: decide con el banco |
| mascarilla / `face-mask` | Por defecto **no**: es de uso sanitario habitual; alertarla discrimina por salud y da muchísimo ruido |
| gorra, gafas, "eyes", "dim environment" | No |

El aviso dice "verifica en vivo, no implica delito": lo revisa una persona.

## Alternativa sin entrenar en GPU: clasificación de Frigate (0.18)

Frigate 0.18 permite entrenar en su UI un clasificador de objetos con imágenes de tu propio sitio ("cubierto / descubierto"), sin GPU. **No se usó como camino principal** porque hay que subir de la 0.17.2, como `sub_label` choca con el reconocimiento facial (un objeto solo puede tener uno) y como atributo no está verificado cómo aparece en `frigate/events`. Si te interesa, es una vía razonable para un sitio concreto.

## Qué está verificado y qué no

- **Verificado:** el servicio (decodificación, filtros, confirmación, configuración, publicación) con tensores y tiempo sintéticos, y el perfil del pipeline (`python scripts/weapon_model/selftest_import_yolo.py`).
- **No verificado:** `download`, `setup`, `train`, `export` y `validate` (piden Roboflow, PyTorch y GPU); el dataset; y por supuesto la precisión del modelo, que depende de imágenes de **tus** cámaras. Un dataset genérico rinde peor con tu ángulo, luz y distancia.

## Cuando ya tengas un modelo

1. `FACE_COVER_DRY_RUN=true` **2–3 días** en cada sitio y revisa cada "alertaría".
2. **Falsos positivos típicos:** mano sobre la cara, bufanda, capucha, cuello alto, gafas grandes, casco de moto que se lleva en la mano.
3. Si un sitio da falsos positivos repetidos, añade esas imágenes al entrenamiento como negativos (`import-yolo` acepta imágenes sin etiquetas) y reentrena.
