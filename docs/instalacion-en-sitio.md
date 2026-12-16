# Instalación en el equipo del cliente (Windows)

Guía práctica para instalar el sistema en una PC con Windows que hará de servidor en el sitio del cliente. Para la referencia de cada pieza ver el `README.md` de la raíz; aquí va el orden real, lo que conviene **no** arrancar el primer día y lo que suele fallar.

> Estado honesto: el stack completo **nunca se ha levantado de punta a punta** con cámaras reales (ver README, "Estado"). Esta guía está pensada para que la primera instalación sea también la validación: se avanza por capas y se comprueba cada una antes de pasar a la siguiente.

## 0. Antes de ir (o de conectarte al equipo)

| Qué | Por qué |
|---|---|
| **RAM**: 16 GB recomendado (8 GB es el mínimo para pocas cámaras) | Docker Desktop reserva memoria para su máquina virtual (WSL2) y Frigate, Postgres y los servicios de IA corren dentro. |
| **Disco**: un disco grande y libre (1 TB o más) | La grabación continua es lo que más ocupa. Con `record.continuous.days: 3` y 4-8 cámaras hablamos de cientos de GB. |
| **Virtualización activada en la BIOS** | Docker Desktop usa WSL2 y no arranca sin ella. |
| **GPU** | Ver "Aceleración". Sin GPU/aceleración, pocas cámaras y solo para probar. |
| **Internet** durante la instalación | Se descargan imágenes (varios GB) y los modelos de Frigate. |
| **Datos del cliente**: quién administra, a quién avisar (Telegram/correo), horario de operación | Se piden en la configuración. |

### Aceleración (léelo antes de elegir `FRIGATE_CONFIG_VARIANT`)

Docker Desktop en Windows corre los contenedores dentro de una máquina virtual Linux (WSL2). Eso limita lo que se puede pasar al contenedor:

- **NVIDIA** (`tensorrt`): funciona en WSL2 con el controlador NVIDIA de Windows y el soporte de GPU de Docker Desktop. Comprueba antes: `nvidia-smi` y `docker run --rm --gpus all ubuntu nvidia-smi`.
- **Intel iGPU** (`openvino`): el archivo `docker-compose.accel.openvino.yml` mapea `/dev/dri/renderD128`, un dispositivo que la VM de WSL2 normalmente **no** tiene; el contenedor probablemente no arrancará. Sin verificar en tu equipo: si falla con "no such file or directory", vuelve a la variante `cpu`.
- **Google Coral USB** (`coral`): Docker Desktop no pasa dispositivos USB a los contenedores.
- **`cpu`**: siempre funciona, pero Frigate lo desaconseja para producción. Sirve con pocas cámaras, `detect` a 5 fps y sub-stream de baja resolución.

Si el cliente necesita más rendimiento y solo tiene Windows, la salida más segura es una GPU NVIDIA, o un equipo Linux/mini-PC dedicado.

## 1. Preparar Windows para funcionar 24/7

1. **Que no se duerma:** Configuración → Sistema → Inicio/apagado y suspensión → "Nunca" (pantalla y suspensión), y desactiva la hibernación (`powercfg /h off`).
2. **Docker Desktop arranca solo:** Docker Desktop → Settings → General → "Start Docker Desktop when you sign in". Los contenedores tienen `restart: unless-stopped` y vuelven solos, pero **solo si Docker Desktop arrancó**: eso pasa al iniciar sesión, así que conviene que la cuenta inicie sesión automáticamente tras un reinicio.
3. **Windows Update:** define las horas activas y evita reinicios automáticos a media jornada. Un reinicio deja el sistema sin grabar unos minutos.
4. **Corriente:** BIOS → "AC power recovery = Power On" (que la PC encienda sola al volver la luz) y, si se puede, una UPS.
5. **Memoria de WSL2 (opcional):** por defecto usa la mitad de la RAM. Para fijarla, crea `C:\Users\<usuario>\.wslconfig`:
   ```
   [wsl2]
   memory=10GB
   processors=6
   ```
   y reinicia con `wsl --shutdown`.
6. **Dónde se guarda el video:** el volumen `frigate_media` vive dentro del disco virtual de Docker Desktop, normalmente en `C:`. Antes de grabar, revisa en Docker Desktop → Settings → Resources → Advanced si puedes mover la **ubicación de la imagen de disco** a la unidad grande (la opción depende de la versión). Si no, vigila el espacio de `C:`. Ese disco virtual crece pero **no se reduce solo** al borrar grabaciones.

## 2. Red

- **IP fija o reserva DHCP** para la PC servidor y para cada cámara (si la IP de una cámara cambia, Frigate deja de verla).
- Lo ideal: cámaras en una red/VLAN propia, sin salida a Internet.
- Puertos que publica el sistema: `3000` (panel), `8971` (Frigate), `8000` (API), `8554/8555` (video), **`5432` (Postgres)** y **`1883` (MQTT)**. En un equipo conectado a la red del cliente, Postgres y MQTT **no deberían quedar abiertos a toda la red**: pídeme que los limite a `127.0.0.1` (o filtra con el firewall de Windows) antes de dejar el equipo.
- El panel se abre desde otras PCs con `http://IP-DEL-SERVIDOR:3000`. Si lo usas por IP, agrega ese origen en `API_CORS_ORIGINS` del `.env`.
- Las **notificaciones push** al celular exigen HTTPS: ver el overlay de Caddy en `docs/seguridad.md`. Telegram funciona sin eso.

## 3. Instalación, por capas

### 3.1 Prerrequisitos en el servidor
- Docker Desktop (WSL2). Comprueba: `wsl --status` y `docker version`.
- **Python 3.12** en el servidor solo si vas a correr ahí `scripts/*.py` (generar secretos, crear el admin). Si no, corre esos scripts en tu PC y lleva el `.env` por un medio seguro.
- **No pongas tus credenciales personales de GitHub en el equipo del cliente.** Lleva el código por ZIP/USB o con una llave de solo lectura.

### 3.2 El código
El sistema en producción debe incluir todas las funciones. Comprueba que el equipo tiene la versión correcta, no el "scaffold inicial" (revisa que exista `services/zigbee-bridge/` y `postgres/init/010_physical.sql`).

### 3.3 Configuración (`.env`)
```powershell
Copy-Item .env.example .env
python scripts/generate_secrets.py --write                          # JWT, contraseña de Postgres, AUDIT_HMAC_KEY (una sola vez)
python scripts/generate_mqtt_credentials.py --username vigilancia    # requiere Docker corriendo
# copia ese usuario/contraseña a MQTT_USERNAME / MQTT_PASSWORD en .env
```
- **Guarda una copia de `AUDIT_HMAC_KEY` fuera del servidor y no la cambies nunca**: sin ella la bitácora protegida no se puede verificar.
- `FRIGATE_CONFIG_VARIANT`: `cpu` la primera noche.
- Telegram: `TELEGRAM_BOT_TOKEN` y `TELEGRAM_CHAT_ID` (los más fáciles para empezar).

### 3.4 Las cámaras (`frigate/config/config.<variante>.yml`)
Reemplaza `entrada_principal` por las cámaras reales (nombres sin espacios ni tildes: `anden_1`, `cajero`).

- **Dos streams por cámara:** usa el **sub-stream** (baja resolución) para `detect` y el **principal** para `record`. En el archivo de ejemplo ambos usan la misma URL: en CPU eso es lo que más pesa.
- `detect` con `width`/`height` del sub-stream y `fps: 5`.
- Guarda la contraseña de la cámara en una variable `FRIGATE_...` (Frigate solo sustituye variables que empiezan por `FRIGATE_`), no la escribas en el archivo.
- **Antes de tocar Frigate, prueba cada URL RTSP con VLC** (Medios → Abrir ubicación de red). Si VLC no la abre, Frigate tampoco.

Rutas RTSP habituales (verifícalas en el manual o el sitio del fabricante de tu modelo: cambian por firmware):

| Marca | Principal | Sub-stream |
|---|---|---|
| Hikvision | `rtsp://user:pass@IP:554/Streaming/Channels/101` | `.../Streaming/Channels/102` |
| Dahua / Amcrest | `rtsp://user:pass@IP:554/cam/realmonitor?channel=1&subtype=0` | `...&subtype=1` |
| Reolink | `rtsp://user:pass@IP:554/h264Preview_01_main` | `.../h264Preview_01_sub` |
| TP-Link Tapo | `rtsp://user:pass@IP:554/stream1` | `.../stream2` |
| Uniview | `rtsp://user:pass@IP:554/media/video1` | `.../media/video2` |

Si las cámaras cuelgan de un **NVR/DVR** (el equipo donde hoy se guarda el video), se pueden leer del NVR (canal por cámara) o directamente de cada cámara; lo segundo es más limpio.

### 3.5 Qué arrancar el primer día (y qué no)
`docker compose up -d` a secas arranca **todo**, incluido lo que aún no está listo: `weapon-detector` (necesita un modelo entrenado que aún no existe), `gdrive-backup` y `gdrive-continuous-sync` (necesitan la cuenta de servicio de Google) y `ollama` (baja un modelo de ~4-5 GB). Se quedarían reiniciándose. Para la primera noche:

```powershell
$env:FRIGATE_CONFIG_VARIANT = "cpu"    # el mismo valor que en .env (PowerShell no lo toma del .env)
docker compose -f docker-compose.yml -f "docker-compose.accel.$env:FRIGATE_CONFIG_VARIANT.yml" up -d `
  mosquitto postgres frigate alert-orchestrator api-backend frontend
```
La base de datos se crea sola con los 10 scripts (`postgres/init/`) en el primer arranque.

En el archivo de Frigate vienen activadas funciones pesadas que **descargan modelos y consumen CPU**: `genai` (necesita Ollama), `semantic_search`, `face_recognition`, `lpr` y `audio_transcription`. La primera noche déjalas en `enabled: false` y actívalas de a una cuando la base funcione. (`face_recognition` y `lpr` ya vienen en `false` por defecto; se activan solo tras registrar finalidad y base legal en el panel, pantalla «Privacidad y retención» — ver `docs/privacidad.md`. Reconocimiento facial: solo si el cliente lo decidió; con menores, no sin revisión legal.)

### 3.6 Primer usuario y verificación
```powershell
# La imagen del api-backend no trae la carpeta scripts/: se copia el script adentro y se corre con PYTHONPATH.
docker compose cp scripts/seed_admin_user.py api-backend:/tmp/seed_admin_user.py
docker compose exec -it -e PYTHONPATH=/app api-backend python /tmp/seed_admin_user.py --username admin --email correo@cliente.com   # pide la contraseña
docker compose ps                                  # todo "running" o "healthy"; nada reiniciándose
docker compose logs frigate | Select-String -Pattern "password"   # contraseña inicial del admin de Frigate; cámbiala
```
La contraseña inicial del admin de Frigate se imprime **una sola vez**, en el primer arranque. Frigate guarda sus usuarios, su base de eventos y los modelos que descarga en el volumen `frigate_config` (montado en `/config`; el `config.yml` sigue viniendo de `frigate/config/` del repo), así que sobreviven a reinicios, actualizaciones de imagen y `docker compose up` que recrean el contenedor. Si la pierdes, cámbiala desde la interfaz de Frigate con otro admin, o borra el volumen (pierdes también eventos y reviews de Frigate) para que cree uno nuevo.
Comprobaciones, en este orden:
1. Frigate en `https://localhost:8971`: cada cámara aparece y muestra video.
2. Panel en `http://localhost:3000`: entra con el admin; las cámaras aparecen en **Cámaras**.
3. Botón **PÁNICO**: debe crear una alerta y avisar por Telegram. Esa prueba recorre dashboard → API → MQTT → orquestador → notificación.
4. Una persona pasando frente a la cámara: evento en Frigate y, según las reglas, alerta.
5. Pantalla **Reglas de alerta**: elige el tipo de organización, configura el **horario de operación** y las casillas por cámara.
6. Reinicia la PC y comprueba que todo vuelve solo.

### 3.7 Servicios opcionales (uno a uno, con su README)
`occupancy`, `abandoned-object`, `camera-tamper`, `behavior`, `fire-smoke`, `face-cover`, `zigbee` con `--profile`. Los de detección (`behavior`, `camera-tamper`) arrancan en modo en seco: **calibrar 2-3 días** antes de darles credibilidad. Armas, fuego y rostro cubierto necesitan que se entrene el modelo antes.

## 4. Antes de entregar
- Cambiar las contraseñas iniciales y anotar dónde queda cada credencial (bóveda del cliente, no en un archivo suelto).
- Respaldo: `postgres-backup` (diario por defecto) y, si se usará, la cuenta de Google Drive.
- `postgres-backup` respalda la base de la app, **no** la de Frigate (`frigate_config`). Para copiarla a mano: `docker run --rm -v vigilancia_frigate_config:/c -v ${PWD}:/out alpine tar czf /out/frigate_config.tgz -C /c .` (mejor con Frigate detenido).
- Anotar la retención de video pactada y avisar con letreros de videovigilancia (revisar la normativa de protección de datos aplicable).
- Dejar por escrito: qué alertas están activas, con qué horario y a quién avisan.
- Mostrar al cliente la limitación: **la IA avisa; una persona verifica.**

## 5. Si algo falla
| Síntoma | Revisar |
|---|---|
| Frigate no ve la cámara | URL en VLC; usuario/contraseña; IP fija; puerto 554 |
| Todos los servicios rechazados por MQTT | `MQTT_USERNAME`/`MQTT_PASSWORD` en `.env` iguales a los del archivo `passwd` de Mosquitto |
| `api-backend` no arranca | `JWT_SECRET` o `AUDIT_HMAC_KEY` siguen en el valor de ejemplo |
| Un contenedor se reinicia sin parar | `docker compose logs <servicio>`; casi siempre es un servicio opcional sin su configuración |
| La hora sale corrida | La zona horaria de Frigate; Frigate monta `/etc/localtime`, que en Docker Desktop puede ser UTC |
| Frigate no arranca con `openvino` | Ver "Aceleración": vuelve a `cpu` |
