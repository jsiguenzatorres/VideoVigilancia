# Prueba con videos (nivel 2): detección real sin cámaras

El escenario simulado (`docs/escenario-simulado.md`) inventa lo que Frigate «vería». Aquí Frigate **sí mira imágenes**: cada cámara es un clip `.mp4` que go2rtc repite en bucle y publica como si fuera RTSP (`rtsp://frigate:8554/<cámara>`). Responde a la pregunta que el simulador no puede: si Frigate detecta personas y autos en escenas parecidas a las de un cliente, si eso termina en la alerta correcta y cuántas falsas alertas salen. Además confirma el formato real de los mensajes de Frigate, que el simulador solo supone.

**No prueba** armas, fuego/humo ni rostro cubierto (no hay modelos entrenados), ni cómo se comporta una cámara real de noche, con lluvia o con contraluz. Eso queda para el piloto con cámara IP.

## 1. Grabar los clips

Usa un celular fijo (apoyado o en trípode), **horizontal**, a 2,5–3 m de altura y apuntando hacia abajo, como una cámara de techo. De 30 a 90 segundos, 720p o 1080p. Graba solo a personas que sepan que las estás grabando y para qué.

| Archivo | Qué grabar | Alerta esperada |
|---|---|---|
| `bodega.*` | Pasillo o cuarto vacío unos segundos; entra una persona, camina y sale | `presence_after_hours` (persona fuera de horario) |
| `caja.*` | 4 o más personas haciendo fila frente a un mostrador, quietas al menos 20 s | `queue_too_long` (cola de más de 3) |
| `entrada.*` | Una puerta por la que pasan 4 o más personas a la vez | `capacity_exceeded` (más de 3 en la zona) |
| `estacionamiento.*` | Autos entrando y saliendo | Ninguna regla de alerta: comprueba que detecta `car` |
| *(dentro de `bodega.*`)* | A la mitad del clip, alguien tapa la lente con la mano unos 30 s | `camera_covered` |

Los umbrales (3 personas, 10 s seguidos) están bajos a propósito para la prueba; los de un cliente se fijan con él.

## 2. Preparar y arrancar

1. Copia los clips a `pruebas/videos/originales/` con el nombre de la cámara (`bodega.mov`, `caja.mp4`, …). Esa carpeta no va al repo.
2. Conviértelos (1280x720, H.264, 15 fps, sin audio; los verticales quedan con bandas negras):
   ```powershell
   python scripts/preparar_videos.py
   ```
3. Si tienes `entrada` o `estacionamiento`, cambia `enabled: false` a `true` en esa cámara de `frigate/config/config.video.yml`.
4. Arranca o reinicia lo que usa la prueba:
   ```powershell
   docker compose --profile occupancy --profile camera-tamper up -d frigate occupancy-monitor camera-tamper-detector
   ```
5. Horario: para que `presence_after_hours` dispare, la hora actual debe quedar **fuera** del horario de operación (pantalla Reglas de alerta del panel). El escenario simulado lo deja así.

Para que Frigate use esta config, crea (o completa) `docker-compose.override.yml` en la raíz. Es local: agrégalo a `.git/info/exclude` para que no vaya al repo.

```yaml
services:
  frigate:
    volumes: !override
      - frigate_config:/config          # quítala si tu docker-compose.yml aún no declara frigate_config
      - ./frigate/config/config.video.yml:/config/config.yml
      - ./pruebas/videos:/media/pruebas:ro
      - frigate_media:/media/frigate
      - /etc/localtime:/etc/localtime:ro
```

Así Frigate toma `config.video.yml` y ve los clips en `/media/pruebas`. En `.env` quedan `OCCUPANCY_ZONES=entrada_aforo:person:3`, `QUEUE_ZONES=fila_caja:3:0`, `QUEUE_LOITERING_OFFSET_SECONDS=5`, `QUEUE_LENGTH_SUSTAIN_SECONDS=10` y `TAMPER_CAMERAS=bodega`.

Para comprobar el circuito sin clips propios, `python scripts/preparar_videos.py --sintetico` genera `bodega.mp4` y `caja.mp4` con una imagen de prueba (no hay personas que detectar).

## 3. Lista de verificación

| # | Qué mirar | Dónde | Resultado esperado |
|---|---|---|---|
| 1 | Frigate lee los clips | `docker compose exec frigate curl -s http://127.0.0.1:5000/api/stats` → `camera_fps` | 5 en cada cámara activa |
| 2 | Detecta personas | Interfaz de Frigate (`https://localhost:8971`, usuario `admin`; la contraseña la imprime Frigate al crear el usuario: `docker compose logs frigate \| Select-String -Context 0,4 "Created a default user"`) → cámara → cuadros alrededor de las personas | Cuadro `person` en cada persona visible |
| 3 | Formato real de los eventos | `docker compose exec mosquitto mosquitto_sub -u vigilancia -P <MQTT_PASSWORD> -t "frigate/events" -v` | Anotar dónde vienen `camera`, `label` y `current_zones`; compararlo con `scripts/simulador/escenario.py` |
| 4 | Persona fuera de horario | Panel (`http://localhost:3001`) → Alertas | Una `presence_after_hours` de Bodega (luego espera 10 min antes de repetir) |
| 5 | Cola larga | Panel → Alertas; `docker compose logs occupancy-monitor` | Una `queue_too_long` de `fila_caja` |
| 6 | Aforo | Panel → Alertas | Una `capacity_exceeded` de `entrada_aforo` |
| 7 | Cámara tapada | Panel → Alertas; `docker compose logs camera-tamper-detector` | Una `camera_covered` de Bodega mientras la lente está tapada |
| 8 | Falsas alertas | Marcar cada alerta como falsa o confirmada en el panel; Informes → Falsas alertas | Anotar cuáles sobran y por qué (sombra, reflejo, maniquí…) |
| 9 | Diagnóstico | Panel → Diagnóstico | Frigate, MQTT y cámaras en verde |

Cada alerta repite el clip: con un clip de 60 s y un tiempo de espera de 10 min, verás una alerta por regla cada 10 min, no una por vuelta. Es lo correcto.

## 4. Límites de esta PC

Frigate detecta con el CPU. Con 2 clips sintéticos (movimiento en todo el cuadro, el peor caso) usó cerca de 2,6 de los 4 núcleos; un clip real se mueve mucho menos. Si se satura: deja 2 cámaras activas, baja `detect.fps` a 3 o detén langfuse mientras dura la prueba.

`config.video.yml` apaga reconocimiento facial y de placas, GenAI, audio, transcripción y búsqueda semántica. Así Frigate pasó de 3,9 GB a 0,8 GB de RAM. Por eso las alertas `critical_threat_genai` y `suspicious_activity_genai` no se prueban aquí; se pueden activar después (bloque `genai` de `config.cpu.yml`) con Ollama y el modelo descargado.

## 5. Volver a la configuración normal

Borra el bloque `frigate:` de `docker-compose.override.yml` y corre `docker compose up -d frigate`. Para apagar los servicios de la prueba: `docker compose stop occupancy-monitor camera-tamper-detector`.

## 6. Siguientes tareas y con qué modelo hacerlas

| Tarea | Modelo |
|---|---|
| Correr la lista de verificación con los clips y anotar resultados | Sonnet |
| Ajustar zonas y umbrales a partir de los resultados | Sonnet |
| Comparar el formato real de `frigate/events` con el simulador y corregir los parsers si difieren | Opus |
| Depurar una detección que no llega a alerta sin causa evidente | Opus |
