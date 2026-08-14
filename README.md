# Sistema de Videovigilancia con IA

Aplicación propia de videovigilancia para negocios/casas que orquesta servicios open source maduros (como contenedores Docker, sin modificar su código) y añade módulos propios para lo que no existe en el ecosistema. Arquitectura completa y justificación técnica en [docs/arquitectura.md](docs/arquitectura.md) y en el informe de investigación original ([docs/investigacion/Investigacion_Repositorios_Videovigilancia_IA.md](docs/investigacion/Investigacion_Repositorios_Videovigilancia_IA.md)).

## Estado de este scaffold

| Pieza | Estado |
|---|---|
| Frigate (NVR, LPR, rostros, audio, GenAI) | Config completa, lista para apuntar a cámaras reales |
| Mosquitto + Postgres | Config y esquema completos |
| `alert-orchestrator` | Servicio completo y funcional (reglas, notificaciones Telegram/email/webhook) |
| `weapon-detector` | Flujo real implementado — **falta que aportes un modelo ONNX entrenado** |
| `gdrive-backup` | Clips de alertas vía API de Drive — **falta que crees credenciales de Google Cloud** |
| `gdrive-continuous-sync` | Grabación completa vía rclone — usa las mismas credenciales que `gdrive-backup` |
| `audio-risk` | Flujo real implementado — palabras clave en español incluidas, ajustables |
| `api-backend` | Scaffold FastAPI mínimo (`/health` + routers con TODO) — **siguiente fase** |
| `frontend` | Scaffold mínimo — **siguiente fase** |

Este proyecto **no ha sido ejecutado end-to-end** (esta máquina no tiene Docker instalado ni cámaras conectadas). Se validó sintaxis de YAML/Python/SQL. Antes de confiar en él en producción, síguelo paso a paso como se describe abajo.

## Requisitos previos

1. **Docker Desktop** (Windows, con backend WSL2) o Docker Engine en Linux.
2. Al menos una cámara IP con **RTSP** (idealmente ONVIF). Frigate desaconseja oficialmente cámaras WiFi por fiabilidad del stream — funcionan, pero prioriza cableado si puedes.
3. Hardware de aceleración recomendado: iGPU Intel (6ta gen+, usa OpenVINO), GPU NVIDIA (TensorRT), o Google Coral. **CPU pura no está recomendada por Frigate para producción** — solo úsala para pruebas iniciales.
4. Cuenta de Google Cloud con Drive API habilitada (para `gdrive-backup`).
5. Bot de Telegram (opcional, para alertas).

## Puesta en marcha

1. Copia `.env.example` a `.env` y rellena los valores (contraseñas, `FRIGATE_CONFIG_VARIANT`, credenciales de Telegram/SMTP).
2. Edita `frigate/config/config.<variante>.yml` (según tu hardware) y reemplaza las cámaras de ejemplo por las tuyas (URLs RTSP reales).
3. Si vas a usar `gdrive-backup`, crea una service account en Google Cloud Console, descarga el JSON, y guárdalo en `services/gdrive-backup/secrets/gdrive-service-account.json` (comparte la carpeta de Drive destino con el email de la service account).
4. Si vas a usar `weapon-detector`, coloca tu modelo entrenado (ONNX) en `services/weapon-detector/models/weapons-yolov8.onnx` — ver [services/weapon-detector/README.md](services/weapon-detector/README.md) para opciones de dónde conseguir/entrenar uno.
5. Levanta el stack:

```powershell
docker compose -f docker-compose.yml -f "docker-compose.accel.$env:FRIGATE_CONFIG_VARIANT.yml" up -d
```

6. Verifica:

```powershell
docker compose logs -f frigate
curl http://localhost:8971/api/version
mosquitto_sub -h localhost -p 1883 -t "frigate/#" -v
```

## Estructura del proyecto

```
docker-compose.yml + docker-compose.accel.*.yml   # orquestación y variantes de hardware
frigate/config/                                     # config.yml de Frigate por variante
mosquitto/config/                                   # broker MQTT
postgres/init/                                       # esquema de base de datos propia
services/
  common/            # paquete Python compartido (topics MQTT, schemas Pydantic)
  alert-orchestrator/  # motor de reglas + notificaciones multicanal
  weapon-detector/     # detección de armas sobre el stream de go2rtc
  gdrive-backup/       # respaldo de clips de alertas a Google Drive (API)
  gdrive-continuous-sync/  # respaldo de la grabación completa a Google Drive (rclone)
  audio-risk/          # palabras clave de riesgo sobre transcripción de audio
  api-backend/         # API + auth/roles (scaffold)
frontend/              # dashboard web (scaffold)
docs/                  # arquitectura, contrato MQTT, decisiones técnicas, investigación original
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
- **`services/gdrive-backup/secrets/gdrive-service-account.json`** y el modelo `services/weapon-detector/models/weapons-yolov8.onnx` — mismos motivos, también gitignoreados.
- **Skills de `obra/superpowers` instaladas a nivel de proyecto** (`.agents/skills`, `.claude/skills`) — si quieres el mismo comportamiento en la otra PC, vuelve a correr ahí el mismo `npx skills add obra/superpowers -s ...` que usamos aquí. Las skills globales (`-g`) son por máquina, se instalan aparte en cada una.
- **Datos de Docker en ejecución** (Postgres, grabaciones de Frigate) — viven en la máquina donde realmente corra el stack en producción (idealmente un dispositivo dedicado en el sitio de la cámara, no tu PC de casa u oficina). Estas dos PCs son para editar código, no para alojar el sistema en vivo.
- **La memoria de Claude Code** — es por perfil de máquina; en la otra PC, Claude no recuerda esta conversación, pero sí lee el código actualizado en cuanto haces `git pull`.

## Próximos pasos recomendados (no incluidos en este scaffold)

1. Conectar cámaras reales y ajustar zonas/máscaras de movimiento en `config.yml` según cada escena.
2. Entrenar o conseguir un modelo de detección de armas propio (dataset Roboflow) — ver README de `weapon-detector`.
3. Construir el dashboard (`frontend/`) sobre el scaffold de `api-backend/`.
4. Añadir notificaciones push (WebPush/VAPID) e integración con Home Assistant en `alert-orchestrator/app/notifiers/`.
5. Endurecer seguridad: rotar `JWT_SECRET`, restringir `API_CORS_ORIGINS`, poner Frigate y la API detrás de un reverse proxy con TLS si se expone fuera de la red local.
