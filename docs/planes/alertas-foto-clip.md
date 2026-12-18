# Plan: alertas con cámara, foto y clip de 5 s bajo demanda

**Estado:** diseño listo, sin implementar. **Pedido por el usuario (2026-12-18):** que la alerta diga qué cámara es y dónde está; que mande **la foto** de entrada; y que, **si el usuario lo solicita, mande un clip corto**: unos **2 s antes y 3 s después** del evento que desencadenó la alerta, no más.

## Qué hay hoy (verificado en el código)

- El mensaje de Telegram (`services/alert-orchestrator/app/notifiers/telegram.py`) lleva regla, severidad, el nombre **técnico** de la cámara (`bodega`) y la hora. Sin foto ni clip.
- La tabla `cameras` ya guarda `display_name` y `location` (`services/api-backend/app/models.py`), pero la alerta no los usa.
- `UnifiedAlert` (`services/common/vigilancia_common/schemas_events.py`) tiene `clip_url` y `snapshot_url`, pero **nadie los llena**.
- Los detectores (cámara, pelea, objeto abandonado) guardan una captura (`snapshot_path`) en el volumen `frigate_media`; el orquestador no la reenvía.
- La tabla `events` guarda `frigate_event_id`: con él Frigate puede dar captura y clip.
- `UnifiedAlert.timestamp` es la hora en que se **despacha** la alerta, no la del evento: no sirve para cortar el clip.

## Diseño

1. **Texto:** `display_name` + `location` de `cameras` (si no existe, el nombre técnico) y **hora exacta con segundos, en hora local del sitio** (reutilizar el manejo de zona horaria de `vigilancia_common/schedule.py`). Seguir en HTML con `html.escape` (en Markdown, los guiones bajos de `panic_button` daban 400).
2. **`event_time`:** campo nuevo en `UnifiedAlert`, UTC, con el instante real que desencadenó la alerta. Eventos de Frigate: el `start_time` del evento. Detectores que alertan tras sostener una condición (cámara tapada/desenfocada/movida, espera, cola): el inicio de esa condición. Documentar qué significa en cada fuente.
3. **Foto de entrada** (`sendPhoto`, texto como `caption`, máx. 1024 caracteres). Fuentes en orden: captura del evento de Frigate, `snapshot_path` del detector (montar `frigate_media` de solo lectura en el orquestador), o un fotograma de la grabación en `event_time`. **La imagen nunca bloquea la alerta:** si falla, sale el texto como hoy.
4. **Clip bajo demanda:** botón inline «🎬 Ver clip 5 s». El orquestador atiende el botón con **long polling de `getUpdates` en un hilo** (no hay URL pública, sin webhook), responde con `answerCallbackQuery`, corta de las grabaciones de Frigate el tramo `[event_time − 2 s, event_time + 3 s]` y lo envía con `sendVideo` (≤ 50 MB). Reglas:
   - Solo **chats autorizados** (`TELEGRAM_DEFAULT_CHAT_ID` o lista explícita); cualquier otro se ignora y se registra. Es acceso a video de personas.
   - Frigate escribe los segmentos con retraso: reintentar unos segundos y avisar «preparando el clip…»; si no hay grabación, decir el motivo.
   - Límite de uso (p. ej. un clip por alerta cada 30 s y un tope por minuto); borrar los temporales.
   - Registrar la solicitud en la bitácora de auditoría si hay una API sencilla; si no, anotarlo como pendiente.
   - `scripts/configurar_telegram.py` también usa `getUpdates` una vez: no debe romperse.
5. **Panel (solo si es barato):** nombre visible, ubicación y hora exacta del evento en el detalle de la alerta.

## Configuración (`.env.example`)

| Variable | Por defecto | Qué hace |
|---|---|---|
| `TELEGRAM_SEND_SNAPSHOT` | `true` (lo pidió el usuario) | Adjunta la foto del momento |
| `TELEGRAM_CLIP_BUTTON` | `true` | Muestra el botón del clip |
| `CLIP_SECONDS_BEFORE` | `2` | Segundos antes del evento |
| `CLIP_SECONDS_AFTER` | `3` | Segundos después del evento |

## Privacidad (decisión de cada cliente)

Enviar fotos y clips por Telegram **saca imágenes de personas del local hacia servidores de Telegram**. Debe quedar escrito en la documentación de privacidad y retención, junto con cómo apagarlo, y avisarse en la descripción del PR. El clip solo se entrega a quien lo pide y a chats autorizados.

## Lo que hay que verificar contra una instancia real (no de memoria)

Los endpoints de snapshot y de clip por rango de tiempo de Frigate 0.17.2 (el OpenAPI está en `http://frigate:5000/api/docs` desde la red de compose) y su formato de tiempos. Frigate y los detectores están detenidos fuera de las pruebas; los clips de prueba en bucle están en `docs/prueba-con-videos.md` y `docs/prompts-video-ia.md`. La prueba en vivo manda mensajes reales al Telegram del usuario: pocas alertas y detener lo que sobre al terminar.

## Pruebas y criterio de hecho

- Self-tests en contenedor (Python 3.12), en el patrón de `services/alert-orchestrator/app/selftest_*.py`: mensaje con y sin nombre visible/ubicación; `event_time` por fuente; ventana del clip (−2/+3 s); chat no autorizado rechazado; foto ausente → texto sin foto; límite de uso; parseo del callback; ningún log ni error contiene el token.
- Prueba en vivo: llega la foto con el texto correcto y el botón entrega un clip de ~5 s que contiene el instante de la alarma.
- Hecho cuando los self-tests pasan, la prueba en vivo está descrita (o se dice qué no se pudo probar), `.env.example` y la documentación están al día y hay un PR abierto.

## Quién lo hace (modelo)

| Paso | Modelo |
|---|---|
| `event_time` por fuente, texto, foto, botón y clip (sigue patrones del orquestador) | Sonnet |
| Self-tests sobre esos patrones | Sonnet |
| Si la sincronización de tiempos entre host, Frigate y grabaciones da resultados raros | Opus |
| Documentación de privacidad y `.env.example` | Haiku |
