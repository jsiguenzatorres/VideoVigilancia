# Seguridad — hardening aplicado y cómo operarlo

Este documento cubre las 3 medidas del punto 5 de "Próximos pasos" del
README raíz: rotar `JWT_SECRET`, restringir `API_CORS_ORIGINS`, y poner
Frigate + la API detrás de un reverse proxy con TLS si se expone fuera de
la red local. Se añadió además rate limiting en login (no estaba pedido
explícitamente, pero es la protección obvia y barata que faltaba junto a
"rotar secretos" — sin ella, un `JWT_SECRET` fuerte no evita fuerza bruta
de contraseñas de usuario).

## 1. Rotar `JWT_SECRET` (y los demás secretos)

```bash
python scripts/generate_secrets.py --write
```

Rota `JWT_SECRET`, `POSTGRES_PASSWORD` y `FRIGATE_RTSP_PASSWORD` con valores
aleatorios de 32 bytes, escribiéndolos directamente en tu `.env` (conserva
el resto del archivo intacto). Sin `--write`, solo los imprime.

**`api-backend` ahora se niega a arrancar** si `JWT_SECRET` sigue siendo el
placeholder de `.env.example` (ver `services/common/vigilancia_common/security.py`,
usado desde `services/api-backend/app/main.py`) — falla con un `RuntimeError`
explicando qué hacer, en vez de arrancar silenciosamente inseguro. Para
desarrollo local sin este chequeo, `ALLOW_INSECURE_SECRETS=true` en `.env`
— **nunca actives esto en un despliegue expuesto fuera de tu red local.**

Notas al rotar:
- `JWT_SECRET`: invalida todas las sesiones activas del dashboard (los
  usuarios deben volver a hacer login). No afecta nada más.
- `POSTGRES_PASSWORD`: si el contenedor de Postgres YA tiene datos (no es un
  volumen nuevo), rotarlo en `.env` no le sirve de nada al propio Postgres —
  tienes que además correr `ALTER USER vigilancia PASSWORD '...'` dentro de
  Postgres (`docker compose exec postgres psql -U vigilancia -c "ALTER USER vigilancia PASSWORD '...'"`)
  antes de reiniciar los demás servicios, o se quedan sin poder conectar.
- `FRIGATE_RTSP_PASSWORD`: además de en `.env`, tienes que actualizarlo en
  cada URL RTSP dentro de `frigate/config/config.<variante>.yml` (la
  contraseña de tus cámaras reales la define tu cámara/router, no Frigate —
  esta variable es solo la que Frigate usa para autenticarse contra ellas).

## 2. Restringir `API_CORS_ORIGINS`

`API_CORS_ORIGINS` (lista separada por comas) ya tenía un default razonable
(`http://localhost:3000`, no `*`). Lo nuevo: `api-backend` ahora loguea un
`warning` explícito al arrancar si detecta `*` en la lista — revisa los logs
de `api-backend` si ves ese aviso y restringe al dominio real de tu
dashboard antes de exponerlo fuera de tu red local.

## 3. Reverse proxy con TLS (`docker-compose.proxy.yml` + `caddy/Caddyfile`)

[Caddy](https://caddyserver.com/) (Apache-2.0, gratis) delante de
`frontend`, `api-backend` y `frigate`. Ver comentarios en `caddy/Caddyfile`
para el detalle; resumen:

- **Por defecto (sin dominio propio)**: `tls internal` — Caddy genera y
  gestiona su propia CA local, sirve HTTPS válido según esa CA en
  `https://localhost` (dashboard+API) y `https://frigate.localhost`
  (Frigate, en su propio subdominio — ver por qué en el comentario del
  Caddyfile: proxear su SPA bajo un sub-path como `/frigate/*` en vez de un
  subdominio podría romper sus rutas de assets). El navegador avisará
  "certificado no confiable" la primera vez; instala la CA de Caddy
  (`docker compose exec caddy cat /data/caddy/pki/authorities/local/root.crt`,
  impórtala en tu SO/navegador) o acepta la excepción manualmente. Sirve
  para exponer esto dentro de tu red local/VPN con HTTPS real (sin plaintext
  HTTP), sin necesitar un dominio público.
- **Con dominio público real**: define `PUBLIC_DOMAIN=tu-dominio.com` en
  `.env`, abre los puertos 80/443 de tu router hacia esta máquina, y borra
  las líneas `tls internal` del `Caddyfile` — Caddy pide automáticamente un
  certificado gratuito de Let's Encrypt.

**Activarlo:**

```powershell
docker compose -f docker-compose.yml -f "docker-compose.accel.$env:FRIGATE_CONFIG_VARIANT.yml" `
  -f docker-compose.proxy.yml up -d
```

El overlay también deja de publicar los puertos de `api-backend` (8000),
`frontend` (3000) y `frigate` (8971) directamente al host — con Caddy
delante, esos servicios solo se alcanzan por la red interna de Docker.
Frigate conserva 8554/8555 publicados porque `weapon-detector` los sigue
necesitando vía `rtsp://frigate:8554/<camara>`.

**Requisito de versión**: el overlay usa la sintaxis `!override` de
Compose Specification para reemplazar (no concatenar) las listas de
`ports` — requiere Docker Compose v2.24.4 o más reciente (validado en esta
sesión con Compose v5.2.0 vía `docker compose ... config`). Con una versión
más vieja, `docker compose config` fallará o dejará puertos duplicados; en
ese caso actualiza Docker Desktop/Compose.

**Sin verificar en esta sesión**: la sintaxis del `Caddyfile` se revisó
manualmente contra la documentación de Caddy v2 (directivas `handle`,
`handle_path`, `reverse_proxy`, `tls internal`, `encode`, `header` — todas
estándar), pero no se pudo correr `caddy validate` de verdad porque el
daemon de Docker Desktop no estaba activo en esta máquina en el momento de
construir esto (el CLI de `docker`/`docker compose config` sí funcionan sin
el daemon corriendo, `docker run` no). **Antes de confiar en esto en
producción**: `docker compose ... up -d caddy` y revisa
`docker compose logs caddy` — si el Caddyfile tuviera un error de sintaxis,
Caddy no arrancaría y lo diría ahí explícitamente.

## 4. Rate limiting en login (`slowapi`, MIT, gratis)

`POST /api/auth/login` está limitado a **10 intentos/minuto por IP**
(`services/api-backend/app/rate_limit.py` + decorador en
`app/routers/auth.py`). Sin JWT_SECRET forzado a ser fuerte, esto era el
hueco obvio: un atacante con acceso de red al puerto de la API podía probar
contraseñas de usuario sin límite. Validado en esta sesión con un test que
confirma 401 en los primeros 10 intentos y 429 (Too Many Requests) del 11
en adelante.

Si tienes varios operadores detrás del mismo NAT/IP compartida y el límite
resulta muy agresivo para uso legítimo, ajusta `"10/minute"` en
`app/routers/auth.py` — no se expuso como variable de entorno para mantener
el scaffold simple, es una sola línea si hace falta cambiarla.

## 5. Autenticación en el broker MQTT (Mosquitto)

**Antes**: `allow_anonymous true` sin `password_file` — cualquiera con acceso
de red al puerto 1883 podía suscribirse a `vigilancia/alert-orchestrator/alerts`
(ver todas las alertas) o publicar directamente en, por ejemplo,
`vigilancia/weapon-detector/entrada_principal/detection` para forzar una
alerta de "arma detectada" falsa. En una instalación con varios operadores y
más superficie de red, esto deja de ser un riesgo teórico.

**Ahora**: `mosquitto/config/mosquitto.conf` tiene `allow_anonymous false` +
`password_file`. Genera las credenciales (requiere Docker Desktop corriendo
y una terminal interactiva — usa `mosquitto_passwd` de la propia imagen
oficial de Mosquitto, no se reimplementó el hash a mano):

```bash
python scripts/generate_mqtt_credentials.py --username vigilancia
```

Copia el usuario/contraseña resultante a `MQTT_USERNAME`/`MQTT_PASSWORD` en
tu `.env` — **todos** los servicios (incluido Frigate) ya están conectados a
esas variables. Frigate es un caso especial: solo sustituye variables de
entorno con prefijo `FRIGATE_` dentro de su `config.yml`, así que
`docker-compose.yml` remapea `FRIGATE_MQTT_USER`/`FRIGATE_MQTT_PASSWORD` a
los mismos valores de `MQTT_USERNAME`/`MQTT_PASSWORD` — no crees un usuario
de Mosquitto distinto para Frigate, es innecesario y solo complica rotar
credenciales después.

**Importante para instalaciones que ya tenían el stack corriendo con la
config anterior**: este cambio es disruptivo — Mosquitto rechazará TODAS las
conexiones (incluida la de Frigate) hasta que generes el archivo `passwd` y
pongas las credenciales en `.env`. Genera las credenciales ANTES de
reiniciar Mosquitto, no después.

**Sin verificar en esta sesión**: no se pudo levantar un Mosquitto real para
confirmar que `mosquitto_passwd`/`password_file` funcionan end-to-end
(mismo motivo que el Caddyfile — el daemon de Docker Desktop no estaba
activo). El formato de `mosquitto.conf` y el flag `--username` del script
se revisaron contra la documentación oficial de Mosquitto. Antes de confiar
en esto: `docker compose up -d mosquitto` y revisa
`docker compose logs mosquitto` — si el archivo `passwd` faltara o el
formato fuera incorrecto, Mosquitto lo dice explícitamente ahí y no arranca.

## 6. Contenedores sin privilegios de root + healthchecks

`alert-orchestrator` y `api-backend` ahora corren como usuario no-root
(`appuser`, uid 10001) — ninguno de los dos necesita ningún privilegio
(hablan por red con Postgres/MQTT, y `alert-orchestrator` solo lee
`rules.yml` de solo lectura). `api-backend` y `frontend` (nginx) además
tienen `HEALTHCHECK` en su Dockerfile, para que Docker pueda detectar y
reiniciar un contenedor colgado en vez de dejarlo "corriendo" pero sin
responder.

**Deliberadamente NO se tocó** el usuario de `weapon-detector`,
`gdrive-backup` ni `gdrive-continuous-sync`: los tres escriben en el volumen
compartido `frigate_media`, que Frigate (que corre como root por defecto en
su imagen oficial) también usa para sus propias grabaciones/exports. Cambiar
el usuario de estos tres sin verificar contra un Frigate real qué
permisos/UID deja en los directorios que crea podría romper silenciosamente
la escritura de snapshots/exports — no se pudo probar esto en la máquina
donde se construyó el hardening (sin daemon de Docker activo, ver más
abajo). Si quieres cerrarlo: corre Frigate y estos tres servicios con el
mismo UID explícito (`user:` en `docker-compose.yml`) y valida que ambos
puedan escribir en `/media/frigate/exports/...` antes de confiar en ello.

## 7. Otras superficies expuestas — no tocadas, pero documentadas

- **Postgres (5432) y Mosquitto (1883)** siguen publicados al host en el
  `docker-compose.yml` base porque el propio README los usa para verificar
  el stack desde tu máquina (`mosquitto_sub -h localhost ...`). El overlay
  `docker-compose.proxy.yml` deliberadamente NO los toca — si vas a exponer
  esta máquina fuera de tu red local, quita esas líneas de `ports` en
  `docker-compose.yml` (o cópialo a un `docker-compose.prod.yml` propio) y
  usa `docker compose exec` para depurar en su lugar. No se hizo por
  defecto para no romper el flujo de verificación que el README ya describe
  para un uso puramente local/LAN.
- **Frigate ya trae su propia autenticación** desde que genera una
  contraseña de admin al primer arranque (ver README raíz) — el reverse
  proxy es una capa adicional (TLS en tránsito), no un reemplazo de eso.
- **Mosquitto sin TLS**: ya tiene autenticación (punto 5 arriba), pero el
  tráfico sigue en texto plano dentro de tu red local — si el broker queda
  expuesto fuera de tu LAN, agrega `certfile`/`keyfile` a
  `mosquitto/config/mosquitto.conf` (Mosquitto soporta TLS nativo en el
  `listener`) además de la autenticación.

## 8. Bitácora de auditoría de cambios (`audit_log`)

Cada vez que un admin aplica un tipo de organización, activa/desactiva una alerta o cambia
el horario de operación (`/reglas` en el dashboard), o cuando alguien modifica una cámara
(por ejemplo apagar detección de armas o marcarla como de 24 h), queda una entrada con **quién, cuándo, qué cambió
(antes/después) y por qué** — el motivo es obligatorio al desactivar una alerta y al cambiar
o quitar el horario (en cambios de cámara es opcional y hoy no se audita crear/eliminar cámaras). Se consulta
en `/auditoria` (solo admin).

Cómo está protegida (tres barreras, de la API hacia abajo):

1. **Sin endpoints de escritura**: la API solo permite leer y verificar; las entradas las
   escribe únicamente el código que hace el cambio, en la *misma transacción* (no puede
   existir el cambio sin su entrada, ni al revés).
2. **Solo inserción en Postgres**: triggers en `postgres/init/003_alert_rules_audit.sql`
   bloquean `UPDATE`/`DELETE`/`TRUNCATE` sobre `audit_log`.
3. **Cadena HMAC-SHA256**: cada entrada incluye el hash de la anterior, calculado con
   `AUDIT_HMAC_KEY`, que **no está en la base de datos**. Editar o borrar una fila intermedia
   rompe la cadena; `GET /api/audit-log/verify` (botón "Verificar integridad") lo detecta y
   dice en qué entrada. Quien solo tenga acceso a la base no puede recalcular una cadena
   válida sin la clave.

**Reglas bloqueadas**: `panic_button` y `service_offline` no se pueden desactivar desde el
dashboard (desactivarlas dejaría el botón de pánico o la alerta de un detector caído mudos).

Límites que conviene conocer:

- **Borrar las últimas entradas no rompe la cadena** (no hay una siguiente que lo delate).
  Por eso `verify` devuelve el número de entradas y el `head_hash`: anótalos fuera del
  servidor de vez en cuando (ej. cada mes) y compáralos después.
- **Quien tenga a la vez acceso a la base Y a `AUDIT_HMAC_KEY`** (ej. root en el servidor) puede
  rehacer la cadena. Es una bitácora *a prueba de manipulación evidente*, no un registro
  inmutable externo; si el cliente lo exige, el siguiente paso es enviar el `head_hash` a un
  tercero (correo, servicio de sellado de tiempo).
- **No rotes `AUDIT_HMAC_KEY`** una vez que hay entradas: las anteriores dejarían de verificar.
  `generate_secrets.py` la genera una sola vez y no la toca después. Guarda una copia fuera del
  servidor. En una instalación que ya corre: `python scripts/generate_secrets.py --only-audit-key --write`.

