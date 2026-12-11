# Sistema de Videovigilancia con IA

Aplicación propia de videovigilancia para negocios/casas que orquesta servicios open source maduros (como contenedores Docker, sin modificar su código) y añade módulos propios para lo que no existe en el ecosistema. Arquitectura completa y justificación técnica en [docs/arquitectura.md](docs/arquitectura.md) y en el informe de investigación original ([docs/investigacion/Investigacion_Repositorios_Videovigilancia_IA.md](docs/investigacion/Investigacion_Repositorios_Videovigilancia_IA.md)).

## Estado de este scaffold

| Pieza | Estado |
|---|---|
| Frigate (NVR, LPR, rostros, audio, GenAI) | Config completa para probarse con cámaras reales (aún no probada con ellas). **LPR y reconocimiento facial vienen apagados por defecto**: se activan con el asistente de Privacidad, ver `docs/privacidad.md` |
| Mosquitto + Postgres | Config y esquema completos |
| `alert-orchestrator` | Servicio completo y funcional (reglas, notificaciones Telegram/email/webhook/Home Assistant/**push**) |
| `weapon-detector` | **En desarrollo.** Flujo real implementado, con dos formatos de modelo (`yolox` recomendado, `yolov8` retrocompatible) — **falta que aportes un modelo entrenado**, ver `scripts/weapon_model/` |
| `gdrive-backup` | Clips de alertas vía API de Drive — **falta que crees credenciales de Google Cloud** |
| `gdrive-continuous-sync` | Grabación completa vía rclone — usa las mismas credenciales que `gdrive-backup` |
| `audio-risk` | Flujo real implementado — palabras clave en español incluidas, ajustables |
| `api-backend` | FastAPI con auth JWT + rate limiting, RBAC, CRUD completo (cámaras, usuarios, alertas/incidentes, flota, placas vigiladas con borrado, lista de rostros), privacidad y retención con purga programada, «marcar como falsa» e informes (falsas alertas, aforo y colas por hora), `GET /api/doctor`, `/ws/events` (alertas en vivo) |
| `frontend` | Dashboard completo: resumen en vivo, alertas + bitácora + exportación, cámaras, aforo, flota, watchlist, usuarios, ajustes — ver detalle abajo |
| Notificaciones push (Web Push/VAPID) | Implementado, ver `docs/notificaciones-push.md` |
| Reverse proxy con TLS | Implementado como overlay opcional, ver `docs/seguridad.md` |
| Autenticación MQTT | Implementada (Mosquitto ya no acepta anónimos) — ver `docs/seguridad.md` |
| Backups de Postgres | Implementado (`postgres-backup`, diario + opcional a Drive) |
| Watchdog de servicios caídos | Implementado — alerta si un detector o Frigate se desconecta |
| Botón de pánico + bitácora de incidentes | Implementado, ver más abajo |
| Control de flota por andén/ruta | Implementado, ver `docs/aforo-y-flota.md` |
| Aforo por zona (`occupancy-monitor`) | Implementado, servicio opcional — ver `docs/aforo-y-flota.md` |
| Objetos abandonados (`abandoned-object-detector`) | Implementado, servicio opcional — ver su README |
| Tipo de organización + alertas activables + bitácora de cambios | Implementado (`/reglas`, `/auditoria`), ver `docs/seguridad.md` §8 y `services/alert-orchestrator/README.md` |
| Posible pelea, persona en el suelo, dos personas juntas en el cajero (`behavior-detector`) | Implementado, servicio opcional (`--profile behavior`), sin entrenar (modelo COCO de personas). **Heurística**: arranca en modo en seco y hay que calibrarla en el sitio; pelea + grito en la misma cámara sube a severidad alta. Ver su README |
| Rostro cubierto (`face-cover-detector`) | **En desarrollo.** Servicio y pipeline listos (`--profile face-cover`, `scripts/face_cover_model/`); **falta que entrenes el modelo** (dataset de Roboflow, CC BY 4.0, con tu API key). Qué clases alertan es política del sitio; sin reconocimiento facial |
| Colas y tiempo de espera (`occupancy-monitor`, `QUEUE_ZONES`) | Implementado: largo de cola, espera más larga/promedio, atendidos; alertas y vista en `/aforo`. Requiere una zona de Frigate con `loitering_time`. Ver `docs/aforo-y-flota.md` |
| Fuego y humo (`fire-smoke-detector`) | **En desarrollo.** Servicio y pipeline de entrenamiento listos (`--profile fire-smoke`, `scripts/fire_model/`); **falta que entrenes el modelo** (D-Fire, CC0). Confirmación en el tiempo; apoyo a la alarma de incendios, no la sustituye |
| Alarmas físicas: botón de pánico, puertas, sirena (`zigbee-bridge` + Zigbee2MQTT) | Implementado, servicio opcional (`--profile zigbee`). Botón físico = misma alerta crítica que el del dashboard; puerta abierta fuera de horario / demasiado tiempo; sensores caídos o con batería baja; sirena (por defecto solo con fuego). **No probado con hardware real**; no es alarma certificada. Ver `docs/alarmas-fisicas.md` |
| Sabotaje de cámara (`camera-tamper-detector`) | Implementado, servicio opcional (`--profile camera-tamper`): tapada, desenfocada, movida, sin señal. Requiere calibrar por sitio — ver su README |
| Reglas por horario/zona (`schedules`, `zone`) y horario de operación del sitio | Implementado: el admin define el horario en `/reglas` y marca las cámaras de 24 h en `/camaras`; regla `presence_after_hours`. Ver `services/alert-orchestrator/README.md` |

Este proyecto **no ha sido ejecutado end-to-end como stack completo** (sin cámaras reales conectadas, y sin el daemon de Docker Desktop activo en la máquina donde se construyó — el CLI de `docker compose` sí está disponible y se usó para validar). Lo que sí se validó en sesiones de desarrollo, más allá de sintaxis de YAML/Python/SQL: imports reales de todos los módulos Python de cada servicio (con sus dependencias instaladas), peticiones HTTP reales de extremo a extremo contra `api-backend` vía `TestClient` (login, rate limiting, botón de pánico publicando a MQTT, WebSocket con JWT válido/inválido), generación y verificación round-trip de claves VAPID, el motor de reglas (`selftest_rules.py`: carga `rules.yml`, hoy 31 reglas, y comprueba sus condiciones con eventos sintéticos), el tracking de objetos abandonados con 4 escenarios sintéticos (`services/abandoned-object-detector/app/selftest_tracker.py`), la lógica de decodificación YOLOX de `weapon-detector` y `abandoned-object-detector` contra casos sintéticos, y el merge de todos los `docker-compose*.yml` (incluidos los profiles opcionales) con `docker compose config`. El **frontend** se probó en un navegador real (Vite dev server) contra un backend simulado con la misma forma de datos que produce `api-backend`: login, RBAC en la navegación, feed de alertas en vivo por WebSocket con reconexión y toasts, y los flujos de escritura de cada página (reconocer/agregar nota/resolver/exportar alerta, agregar/quitar flota, agregar a watchlist) — todos confirmados funcionando antes de darlo por terminado. Antes de confiar en esto en producción, síguelo paso a paso como se describe abajo y revisa los documentos de `docs/` — varios señalan explícitamente qué quedó sin verificar contra una instancia real de Frigate/Mosquitto/Home Assistant/etc.

## Requisitos previos

1. **Docker Desktop** (Windows, con backend WSL2) o Docker Engine en Linux.
2. Al menos una cámara IP con **RTSP** (idealmente ONVIF). Frigate desaconseja oficialmente cámaras WiFi por fiabilidad del stream — funcionan, pero prioriza cableado si puedes.
3. Hardware de aceleración recomendado: iGPU Intel (6ta gen+, usa OpenVINO), GPU NVIDIA (TensorRT), o Google Coral. **CPU pura no está recomendada por Frigate para producción** — solo úsala para pruebas iniciales.
4. Cuenta de Google Cloud con Drive API habilitada (para `gdrive-backup`).
5. Bot de Telegram (opcional, para alertas).

## Puesta en marcha

1. Copia `.env.example` a `.env` y rellena los valores (contraseñas, `FRIGATE_CONFIG_VARIANT`, credenciales de Telegram/SMTP).
2. Rota los secretos con valores reales: `python scripts/generate_secrets.py --write` (rota `JWT_SECRET`, `POSTGRES_PASSWORD`, `FRIGATE_RTSP_PASSWORD` y crea `AUDIT_HMAC_KEY` una sola vez). `api-backend` se niega a arrancar si `JWT_SECRET` o `AUDIT_HMAC_KEY` siguen en el placeholder — ver `docs/seguridad.md`. **En una instalación que ya corre** no ejecutes eso (rotaría la contraseña de Postgres): usa `python scripts/generate_secrets.py --only-audit-key --write` y aplica las migraciones nuevas: `docker compose exec -T postgres psql -U vigilancia -d vigilancia < postgres/init/003_alert_rules_audit.sql` y luego lo mismo con `004_operating_hours.sql` `005_camera_tamper.sql` y `006_fire_smoke.sql` y `007_queue_stats.sql`, `008_face_cover.sql`, `009_behavior.sql` y `010_physical.sql`, y —de la ola 1— `011_privacy.sql`, `012_retention.sql` y `013_alert_feedback.sql`, y reinicia `alert-orchestrator` y `api-backend` (el catálogo de alertas se sincroniza al arrancar el orquestador).
3. Genera las credenciales de Mosquitto (obligatorio, ya no admite conexiones anónimas): `python scripts/generate_mqtt_credentials.py --username vigilancia`, y copia ese usuario/contraseña a `MQTT_USERNAME`/`MQTT_PASSWORD` en `.env`.
4. Edita `frigate/config/config.<variante>.yml` (según tu hardware) y reemplaza las cámaras de ejemplo por las tuyas (URLs RTSP reales).
5. Si vas a usar `gdrive-backup`, crea una service account en Google Cloud Console, descarga el JSON, y guárdalo en `services/gdrive-backup/secrets/gdrive-service-account.json` (comparte la carpeta de Drive destino con el email de la service account).
6. Si vas a usar `weapon-detector`, coloca tu modelo entrenado (ONNX) en `services/weapon-detector/models/` — ver [services/weapon-detector/README.md](services/weapon-detector/README.md) y [scripts/weapon_model/README.md](scripts/weapon_model/README.md) para entrenar el tuyo propio (recomendado, sin ataduras de licencia) o dónde conseguir uno de referencia.
7. Si vas a usar notificaciones push, genera las claves VAPID: `python scripts/generate_vapid_keys.py` (ver `docs/notificaciones-push.md`).
8. Levanta el stack:

```powershell
$env:FRIGATE_CONFIG_VARIANT = "cpu"   # el mismo valor que pusiste en .env: PowerShell NO lo lee de .env y sin esto el nombre del archivo queda "docker-compose.accel..yml"
docker compose -f docker-compose.yml -f "docker-compose.accel.$env:FRIGATE_CONFIG_VARIANT.yml" up -d
# o, para ponerlo detrás de un reverse proxy con TLS (ver docs/seguridad.md):
docker compose -f docker-compose.yml -f "docker-compose.accel.$env:FRIGATE_CONFIG_VARIANT.yml" `
  -f docker-compose.proxy.yml up -d
```

9. Verifica:

```powershell
docker compose logs -f frigate
curl http://localhost:8971/api/version
mosquitto_sub -h localhost -p 1883 -t "frigate/#" -v
```

### Servicios opcionales (aforo, objetos abandonados)

`occupancy-monitor` y `abandoned-object-detector` no arrancan con el comando de arriba — se niegan a arrancar sin configuración explícita, así que están detrás de un [Compose profile](https://docs.docker.com/compose/how-tos/profiles/) para no entrar en loop de reinicio en instalaciones que no los usan:

```powershell
# Aforo por zona (configura antes OCCUPANCY_ZONES en .env)
docker compose --profile occupancy up -d occupancy-monitor

# Objetos abandonados (antes: python scripts/export_stock_coco_model.py --variant s,
# y configura ABANDONED_OBJECT_CAMERAS en .env)
docker compose --profile abandoned-object up -d abandoned-object-detector
```

Detalle de ambos en [docs/aforo-y-flota.md](docs/aforo-y-flota.md).

## Estructura del proyecto

```
docker-compose.yml + docker-compose.accel.*.yml   # orquestación y variantes de hardware
docker-compose.proxy.yml                            # overlay opcional: Caddy (reverse proxy + TLS)
docker-compose.zigbee-usb.yml                       # overlay opcional (Linux/Pi): pasa el coordinador Zigbee USB
zigbee/devices.example.yml                          # botones/puertas/sirena para zigbee-bridge (copiar a devices.yml)
caddy/Caddyfile                                     # config del reverse proxy
frigate/config/                                     # config.yml de Frigate por variante
mosquitto/config/                                   # broker MQTT (con autenticación)
postgres/init/                                       # esquema de base de datos propia (001 + 002)
scripts/
  generate_secrets.py         # rota JWT_SECRET/POSTGRES_PASSWORD/FRIGATE_RTSP_PASSWORD
  generate_mqtt_credentials.py # genera mosquitto/config/passwd
  generate_vapid_keys.py      # genera el par de claves para Web Push
  export_stock_coco_model.py  # exporta YOLOX-COCO pre-entrenado (para abandoned-object-detector)
  seed_admin_user.py          # crea el primer usuario admin del dashboard
  weapon_model/                 # pipeline de entrenamiento propio de armas (YOLOX, Apache-2.0)
services/
  common/            # paquete Python compartido (topics MQTT, schemas Pydantic, validación de secretos)
  alert-orchestrator/  # motor de reglas + notificaciones multicanal + watchdog + control de flota
  weapon-detector/     # detección de armas sobre el stream de go2rtc
  gdrive-backup/       # respaldo de clips de alertas a Google Drive (API)
  gdrive-continuous-sync/  # respaldo de la grabación completa a Google Drive (rclone)
  postgres-backup/     # respaldo periódico de la base de datos propia
  audio-risk/          # palabras clave de riesgo sobre transcripción de audio
  occupancy-monitor/   # aforo por zona (opcional, --profile occupancy)
  abandoned-object-detector/  # objetos abandonados (opcional, --profile abandoned-object)
  zigbee-bridge/       # alarmas físicas: botón de pánico, puertas, sirena vía Zigbee2MQTT (opcional, --profile zigbee)
  api-backend/         # API + auth/roles + rate limiting + push + alertas/incidentes/flota/aforo
frontend/              # dashboard (React Router + Tailwind v4): alertas, cámaras, aforo, flota, watchlist, usuarios
docs/                  # arquitectura, contrato MQTT, decisiones técnicas, seguridad, push, Home Assistant, aforo/flota, alarmas físicas, investigación original
```

## Trabajar desde varias máquinas (casa / oficina)

El repo vive en GitHub (`https://github.com/jsiguenzatorres/VideoVigilancia`), así que puedes clonarlo y trabajar con Claude Code desde más de una PC. El flujo básico:

**Primera vez en una PC nueva:**
```powershell
git clone https://github.com/jsiguenzatorres/VideoVigilancia.git
cd VideoVigilancia
git config user.name "jsiguenzatorres"
git config user.email "jsiguenzatorres@gmail.com"
```

**Cada sesión de trabajo, en cualquiera de las PCs:**
```powershell
git pull        # antes de empezar, traer lo último
# ... trabajas ...
git add -A
git commit -m "..."
git push        # al terminar, subir lo que hiciste
```

Regla simple para evitar conflictos: **nunca dejes cambios sin subir en una PC antes de ponerte a trabajar en la otra** — `pull` siempre al empezar, `push` siempre al terminar.

### Qué NO viaja con el repo (hay que replicarlo a mano en cada PC)

- **`.env` con secretos reales** — está en `.gitignore` a propósito. Cópialo tú mismo entre máquinas (gestor de contraseñas o USB, nunca por git ni por chat).
- **`services/gdrive-backup/secrets/gdrive-service-account.json`**, `mosquitto/config/passwd`, y los modelos ONNX (`services/weapon-detector/models/`, `services/abandoned-object-detector/models/`) — mismos motivos, también gitignoreados.
- **Skills de `obra/superpowers` instaladas a nivel de proyecto** (`.agents/skills`, `.claude/skills`) — si quieres el mismo comportamiento en la otra PC, vuelve a correr ahí el mismo `npx skills add obra/superpowers -s ...` que usamos aquí. Las skills globales (`-g`) son por máquina, se instalan aparte en cada una.
- **Datos de Docker en ejecución** (Postgres, grabaciones de Frigate) — viven en la máquina donde realmente corra el stack en producción (idealmente un dispositivo dedicado en el sitio de la cámara, no tu PC de casa u oficina). Estas dos PCs son para editar código, no para alojar el sistema en vivo.
- **La memoria de Claude Code** — es por perfil de máquina; en la otra PC, Claude no recuerda esta conversación, pero sí lee el código actualizado en cuanto haces `git pull`.

## Próximos pasos recomendados (no incluidos en este scaffold)

1. Conectar cámaras reales y ajustar zonas/máscaras de movimiento en `config.yml` según cada escena.
2. ~~Entrenar o conseguir un modelo de detección de armas propio~~ — **pipeline listo** en `scripts/weapon_model/` (YOLOX/Apache-2.0, no Ultralytics/AGPL-3.0 — ver `services/weapon-detector/README.md` y `docs/decisiones-tecnicas.md` punto 7 para por qué). Falta que corras el entrenamiento real (requiere tu propia cuenta gratuita de Roboflow + cómputo).
3. ~~Construir el dashboard~~ — **hecho**: React Router + Tailwind, con sesión persistida y RBAC en la navegación. Páginas: Resumen (feed de alertas en vivo por WebSocket + toasts, aforo, eventos recientes), Alertas (lista filtrable + detalle con bitácora/reconocer/resolver/exportar informe con hash SHA-256), Cámaras (CRUD completo), Aforo (con histórico), Flota autorizada, Placas vigiladas, Usuarios (CRUD completo, solo admin), y Ajustes (push). Botón de pánico siempre visible en la barra superior. Validado en el navegador con un backend simulado (login, feed en vivo, altas/bajas, cambios de estado, exportación, crear/editar/eliminar cámaras y usuarios).
4. ~~Añadir notificaciones push e integración con Home Assistant~~ — **hecho**: Web Push/VAPID en `docs/notificaciones-push.md`, Home Assistant (REST + MQTT nativo) en `docs/home-assistant.md`.
5. ~~Endurecer seguridad~~ — **hecho**: ver `docs/seguridad.md` (rotación de secretos con fail-fast, autenticación MQTT, rate limiting en login, reverse proxy Caddy con TLS opcional, contenedores no-root + healthchecks). Pendiente de tu parte: correr `python scripts/generate_secrets.py --write` y `python scripts/generate_mqtt_credentials.py` antes del primer arranque real, y decidir si necesitas el overlay de proxy.
6. ~~Completar el CRUD de `api-backend`~~ — **hecho**: cámaras (crear/editar/eliminar, con guardas de integridad referencial) y usuarios (crear/cambiar rol/activar-desactivar/restablecer contraseña/eliminar, con guardas para no auto-eliminarse ni auto-desactivarse), validado contra una base real (SQLite + los mismos modelos ORM) a través del TestClient. Watchlist, alertas/incidentes, flota y el websocket de alertas en vivo (`/ws/events`) ya estaban implementados. Pendiente menor: paginación real (hoy es solo `limit`) en `/api/events` y `/api/alerts`.
7. ~~Backups de la base de datos propia~~ — **hecho**: `postgres-backup`, diario por defecto, con sync opcional a Drive (`docs/seguridad.md` / `services/postgres-backup/README.md`).
8. ~~Watchdog de servicios caídos~~ — **hecho**: alerta si `weapon-detector`, `audio-risk` o Frigate se desconectan (usa el LWT de MQTT que ya existía pero nadie escuchaba).
9. ~~Funciones para el piloto de terminal de transporte~~ (botón de pánico + bitácora, control de flota por andén, aforo por zona, objetos abandonados) — **hecho**, ver `docs/aforo-y-flota.md` y `services/abandoned-object-detector/README.md`. Pendiente de tu parte: calibrar umbrales (`ABANDONED_OBJECT_STATIONARY_SECONDS`, `OCCUPANCY_ZONES`) contra las cámaras/zonas reales del sitio, y confirmar con el municipio la retención legal de video y el uso de reconocimiento facial en espacio público (`face_recognition.enabled` y `lpr.enabled` en `frigate/config/*.yml`, **apagados por defecto** desde la ola 1; se activan con el asistente de Privacidad) antes de producción.
