# Privacidad y retención de datos

Este documento explica qué hace el sistema con los datos personales (rostros, placas, transcripciones de audio), qué viene apagado de fábrica y cómo se enciende con constancia escrita.

> **No es asesoría legal.** Las «bases legales» y los plazos de retención de abajo son categorías y valores técnicos de partida para ordenar el registro. Que sean suficientes para un sitio concreto lo decide el titular del sitio con su asesor legal. Ver «Pendiente de confirmar».

## 1. Qué viene apagado de fábrica

En las cuatro configuraciones de Frigate (`frigate/config/config.cpu.yml`, `.openvino.yml`, `.tensorrt.yml`, `.coral.yml`):

```yaml
lpr:
  enabled: false
face_recognition:
  enabled: false
```

Comprobación automática (también a nivel de cada cámara):

```powershell
python scripts/check_privacy_defaults.py
```

Sale con código 0 si los 8 interruptores están apagados y con código 1 (y el nombre del archivo) si alguno está encendido.

## 2. Cómo se activa (asistente de privacidad)

Pantalla **Privacidad** del panel (rol administrador) o `PUT /api/privacy/features/{face_recognition|lpr}`. Para activar exige:

| Campo | Regla |
|---|---|
| Finalidad | Texto propio, mínimo 20 caracteres (para qué se usará). |
| Base legal | Una categoría del catálogo: consentimiento, interés legítimo, obligación legal, relación contractual u otra. |
| Detalle de la base legal | Mínimo 20 caracteres (por ejemplo, dónde está el aviso a las personas). |
| Responsable | Nombre de la persona responsable del tratamiento. |
| Retención | De 1 a 365 días. |
| Confirmación | Casilla de que el titular revisó el tema con su asesor legal. |

Cada activación y desactivación queda en la bitácora de auditoría (cadena HMAC, solo-añadir).

### Lo que el asistente NO hace

**No enciende el reconocimiento dentro de Frigate.** Registra la decisión, fija la retención y habilita las listas. El interruptor real sigue siendo manual:

1. Poner `lpr.enabled: true` o `face_recognition.enabled: true` en el `config.*.yml` que use la instalación.
2. Reiniciar Frigate (`docker compose restart frigate`).

La respuesta de la API incluye `frigate_action_required` con ese paso. El diagnóstico (`/diagnostico`) avisa si Frigate y el registro de privacidad no coinciden.

Mientras la función no esté activada en el registro, las listas responden **409**: no se puede agregar una placa vigilada ni un rostro conocido.

### Qué se guarda en la bitácora (y qué no)

Placas: forma enmascarada (`A*****4`) y una huella corta (12 caracteres de SHA-256) para poder distinguirlas. Rostros: no se guarda el nombre completo. En ambos casos, el motivo escrito por la persona que hace el cambio.

## 3. Retención y borrado

Pantalla **Privacidad** (sección de retención) o `GET/PUT /api/retention`. Valores iniciales:

| Dato | Días iniciales | Máximo | Qué cubre |
|---|---|---|---|
| Placas reconocidas | 30 | 365 | texto de placa en eventos (y `plates_detected` si se usara) |
| Rostros reconocidos | 30 | 365 | nombre reconocido en eventos (y `faces_detected`) |
| Transcripciones de audio | 30 | 365 | extracto transcrito en eventos de audio |
| Aforo por zona (conteos) | 365 | 3650 | `zone_occupancy_log` |
| Colas y esperas (conteos) | 365 | 3650 | `queue_stats_log` |

- Cambiar los días exige escribir un motivo y queda auditado.
- `GET /api/retention` muestra cuántos registros se borrarían hoy (vista previa); `POST /api/retention/purge` ejecuta la purga a mano.
- Una purga programada corre al arrancar la API y luego cada `RETENTION_PURGE_INTERVAL_HOURS` (por defecto 6; `0` la apaga). Solo deja entrada de auditoría cuando afectó registros; el actor es `sistema`.

### Cómo se «borra» un evento con dato personal

Las alertas dependen del evento (llave foránea con cascada). Si se borrara el evento, se perdería la alerta. Por eso la retención **anonimiza** los eventos vencidos: pone `sub_label` en NULL y reemplaza el `payload` por `{"scrubbed_by": "retention"}`. El evento y su alerta siguen existiendo, sin el nombre, la placa ni el texto.

### Lo que la purga NO toca

- Las notas escritas a mano en alertas.
- Los videos y las capturas de Frigate (se rigen por la retención propia de Frigate: `record.alerts.retain`, `record.detections.retain` y `snapshots.retain` en su config).
- Lo ya copiado a Google Drive u otros destinos externos.
- Los registros de la flota autorizada (`authorized_fleet`): no dependen de la activación de placas.

## 4. Aplicar las migraciones en una base que ya existe

Las instalaciones nuevas aplican `postgres/init/*.sql` solas. En una base ya creada, correr a mano (en el Postgres de Docker de la instalación, no en otro):

```powershell
docker compose exec -T postgres psql -U $env:POSTGRES_USER -d $env:POSTGRES_DB -f /docker-entrypoint-initdb.d/011_privacy.sql
docker compose exec -T postgres psql -U $env:POSTGRES_USER -d $env:POSTGRES_DB -f /docker-entrypoint-initdb.d/012_retention.sql
docker compose exec -T postgres psql -U $env:POSTGRES_USER -d $env:POSTGRES_DB -f /docker-entrypoint-initdb.d/013_alert_feedback.sql
```

Si falta alguna, `GET /api/doctor` lo reporta como falla.

## 5. Pendiente de confirmar (decisiones que no son técnicas)

- Si 30 días es plazo razonable para placas, rostros y audio en el país y el sector del cliente. Son valores técnicos de partida.
- Si la casilla «revisado con asesor legal» debe ser requisito duro o solo recordatorio (hoy es requisito).
- Base legal aplicable al tratamiento biométrico en El Salvador: requiere asesoría legal; el sistema no la da.

## 6. Fotos y clips en Telegram

Con `TELEGRAM_SEND_SNAPSHOT=true` (valor por defecto) cada alerta de Telegram lleva la foto del momento, y con `TELEGRAM_CLIP_BUTTON=true` un botón «Ver clip 5 s» que entrega, a quien lo pulsa, el tramo de 2 s antes a 3 s después de la alarma.

**Esto saca imágenes de personas del local hacia los servidores de Telegram**, que quedan fuera del control del cliente y de esta instalación. Es una decisión de cada cliente (conviene dejarla firmada con las demás de la sección 5):

- Para no enviar fotos: `TELEGRAM_SEND_SNAPSHOT=false`. Para quitar el botón de clips: `TELEGRAM_CLIP_BUTTON=false`. Reinicia `alert-orchestrator` después.
- El clip solo se entrega a los chats autorizados (`TELEGRAM_DEFAULT_CHAT_ID` y `TELEGRAM_ALLOWED_CHAT_IDS`). Cualquier otro chat se ignora y queda un aviso en el registro del servicio.
- Hay un tope de clips (uno por alerta cada 30 s, 6 por minuto) y los clips no se guardan en el servidor: se cortan de las grabaciones de Frigate, que siguen su propia retención.
- Cada pedido de clip queda en la tabla `clip_requests` (migración 015): fecha, alerta, cámara, chat, usuario de Telegram (id y nombre) y resultado (`enviado`, `chat_no_autorizado`, `limitado`, `sin_clip`…). Los intentos desde chats no autorizados también. Es solo-inserción (triggers), pero **sin cadena HMAC** como `audit_log`: quien sea superusuario de la base puede quitar los triggers. Para consultarla: `docker compose exec -T postgres psql -U vigilancia -d vigilancia -c "select created_at, outcome, camera, chat_id, telegram_username from clip_requests order by id desc limit 20"`. Aún no hay pantalla en el panel ni purga por retención.

**Frigate debe tener grabado ese momento.** Con la retención por defecto (`mode: motion`) solo se conservan los segmentos con movimiento u objetos detectados: una cámara tapada o una escena quieta puede no tener clip, y el chat recibe el motivo. Si el clip importa en una cámara, activa grabación continua en `record.continuous.days` (cuesta disco).

