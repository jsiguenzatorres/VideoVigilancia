# Paquete de prompts: escenas de prueba generadas con IA (Gemini / Veo)

Sirve para comprobar que el **circuito completo** funciona (Frigate detecta → el detector emite el evento → el orquestador crea la alerta → llega a Telegram) sin grabar gente real. **No mide falsas alertas del mundo real**: la IA dibuja personas "limpias". Eso se mide en el piloto con una cámara IP. Contexto y alcance: `docs/prueba-con-videos.md`.

## Cómo trabajar

1. Genera cada escena en Gemini (Veo), **16:9, 8 s**, pegando el *prefijo común* y luego la línea de la escena. Genera **2 o 3 variantes** y quédate con la mejor.
2. Revisa cada clip antes de guardarlo: **cámara quieta** (sin zoom, sin cortes), personas **enteras** y de al menos ~40 px de alto, sin texto ni marcas de agua. Si la cámara se mueve, descártalo.
3. Guárdalos con el nombre de la escena en `pruebas/videos/escenas/` (la carpeta no va al repo). Claude pone el que toque en `pruebas/videos/originales/<cámara>.mp4`, lo convierte y lo repite en bucle: Frigate ya reproduce cada clip en bucle infinito, así que 8 s alcanzan **si la escena es casi estática** (gente parada, en fila o en el suelo).
4. Las zonas (`fila_caja`, `entrada_aforo`, `bodega_interior`) las ajusta Claude **a donde quede la gente en tu clip**; no hace falta componer el plano para una zona concreta.
5. No subas fotos de personas reales ni material de clientes: solo texto.

## Prefijo común (pégalo al inicio de cada prompt)

> Fixed CCTV security camera footage, static wide shot from a high corner mount, absolutely no camera movement, no zoom, no cuts, no cinematic effects, flat realistic lighting, slightly compressed 720p security-camera look, no text, no watermark, no music. 8 seconds.

## Escenas

| # | Escena (archivo) | Cámara | Prompt (después del prefijo) | Alerta esperada | Ojo |
|---|---|---|---|---|---|
| 1 | `bodega_persona` | bodega | An empty warehouse aisle with shelves. One person in work clothes walks in from the left, crosses the frame and leaves to the right. | `presence_after_hours` (alta) | Requiere horario de operación que deje "fuera" la hora de la prueba. Cooldown 10 min. |
| 2 | `bodega_vacia` | bodega | The same empty warehouse aisle with shelves, nobody present, completely still, dim lighting. | Ninguna (es la base) | Base de la escena 8. Con la bodega vacía no debe haber alerta. |
| 3 | `caja_fila` | caja | Five people waiting in a line in front of a store checkout counter, standing almost still, small natural shifts of weight, one looks at a phone. | `queue_too_long` (cola > 3) | Necesita **4 o más** personas dentro de la zona. Cooldown 10 min. |
| 4 | `caja_espera` | caja | A single person standing still in front of an empty store checkout counter, waiting, shifting weight occasionally. | `wait_too_long` | Pide ≥ 30–40 s de la misma persona (bucle). |
| 5 | `entrada_aforo` | entrada | Five people gathered close together in a small lobby by a glass door, standing and shifting slowly. | `capacity_exceeded` (> 3 en zona) | Hay que activar la cámara `entrada` en la config. Cooldown 5 min. |
| 6 | `entrada_pelea` | entrada | Two men in a lobby shoving and grappling aggressively with wide arm movements, staying in the same spot, a third person stands back. | `fight_detected` (media) | Puede bloquearlo el generador: usa "two men arguing and pushing each other". Prueba en seco primero. |
| 7 | `entrada_suelo` | entrada | A person lying motionless on the floor of a lobby, seen from above at an angle, nobody else moves. | `person_down` (media) | Necesita ≥ 20 s en el suelo (bucle). |
| 8 | `bodega_vacia` + edición | bodega | *(sin prompt: Claude edita la escena 2 con ffmpeg)* | `camera_covered`, `camera_defocused`, `camera_moved` | Ver abajo. |
| 9 | `estacionamiento` | estacionamiento | A small parking lot seen from above, two cars drive in and park, one leaves. | Ninguna: comprueba que detecta `car` | Opcional. |

## Lo que fabrica Claude (sin IA)

A partir de `bodega_vacia`, con el ffmpeg de la imagen de Frigate, arma un clip largo por alerta de cámara: unos segundos normales y luego la manipulación sostenida más allá del umbral.

| Alerta | Manipulación | Debe durar más que |
|---|---|---|
| `camera_covered` | Pantalla casi negra y uniforme | 20 s (`TAMPER_COVERED_SECONDS`) |
| `camera_defocused` | Desenfoque fuerte | 30 s (`TAMPER_DEFOCUSED_SECONDS`) |
| `camera_moved` | Encuadre desplazado y ampliado | 45 s (`TAMPER_MOVED_SECONDS`) |
| `camera_no_signal` | Cortar el stream (sin video) | 60 s (`TAMPER_NO_SIGNAL_SECONDS`) |

Cooldown de las cuatro: 15 min. Se prueban una por tanda.

## Segunda tanda (cuando se activen más detectores)

| Escena | Requiere | Prompt (después del prefijo) |
|---|---|---|
| `patio_mochila` | `abandoned-object-detector` | A backpack is left on the ground of a plaza and a person walks away, nobody near it. (≥ 2 min de bucle: `ABANDONED_OBJECT_STATIONARY_SECONDS=120`) |
| `fuego` / `humo` | `fire-smoke-detector` y su modelo | Los generadores suelen bloquearlo; alternativa: grabar una pantalla con un video de fuego. |
| Rostro cubierto | Modelo que **aún no existe** | Sin escena hasta tener el modelo entrenado. |
| Armas | Modelo que **aún no existe** | No se prueba. |

## Cómo leer el resultado

- Panel (`http://localhost:3001`) → Alertas: debe aparecer la alerta esperada **una vez** (luego espera su cooldown).
- `docker compose logs <servicio>`: `occupancy-monitor` (fila, aforo), `camera-tamper-detector`, `behavior-detector`.
- Telegram: la alerta llega al celular.
- Si **no** aparece, anota en qué eslabón se cortó (Frigate no detecta, el detector no emite, la regla no dispara) antes de tocar nada.

## Quién hace qué y con qué modelo

| Tarea | Modelo |
|---|---|
| Generar los clips en Gemini y filtrar los que sirven | Tú |
| Convertir, poner en bucle y ajustar zonas por clip | Sonnet |
| Fabricar las variantes de cámara tapada/movida/desenfocada | Sonnet |
| Si un evento llega con otro formato del esperado y hay que corregir parsers | Opus |
| Depurar una detección que no llega a alerta sin causa evidente | Opus |
