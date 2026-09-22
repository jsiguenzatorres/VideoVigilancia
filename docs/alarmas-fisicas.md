# Alarmas físicas (botón de pánico, puertas, sirena) con Zigbee2MQTT

Conecta sensores baratos y sin cables al mismo sistema de alertas de las cámaras:

| Dispositivo | Qué hace en el sistema | Regla / alerta |
|---|---|---|
| **Botón de pánico** (llavero o de mostrador) | Dispara la **misma alerta crítica** que el botón del dashboard, con la cámara del lugar | `panic_button` (crítica, **no se puede desactivar**) |
| **Contacto de puerta** | Puerta abierta **fuera del horario de operación**; puerta que **lleva demasiado tiempo abierta** (salida de emergencia, bóveda, bodega) | `door_opened_after_hours` (alta), `door_left_open` (media) |
| **Salud de los dispositivos** | Sensor o botón sin señal, batería baja, coordinador caído | `sensor_offline` (media), `sensor_battery_low` (baja) |
| **Sirena** | Suena cuando se dispara una regla que tú elijas (por defecto **solo fuego**) | — |

Todo entra por el servicio `zigbee-bridge`, que traduce los mensajes de Zigbee2MQTT a eventos del sistema (ver `services/zigbee-bridge/README.md` y el contrato en `docs/mqtt-contract.md`).

> **No es una alarma certificada.** Es un complemento. Un botón de pánico que depende de esta PC no funciona si la PC está apagada, sin red o sin corriente. En un banco o cooperativa, el pánico oficial (el conectado a la central de monitoreo o a la policía, que la normativa suele exigir) **se conserva**; este es adicional. Y una sirena de este sistema no sustituye la alarma de incendios del edificio.

## Qué necesitas comprar

1. **Un coordinador Zigbee** (el "receptor" de la red de sensores). Elige uno de la lista de compatibles de Zigbee2MQTT (<https://www.zigbee2mqtt.io/guide/adapters/>). Dos formas de conectarlo:
   - **USB**, en una Raspberry Pi o PC con Linux.
   - **De red** (Ethernet/Wi-Fi, `tcp://IP:puerto`): es la opción para una **PC con Windows**, porque Docker Desktop **no pasa dispositivos USB** a los contenedores.
2. **Dispositivos Zigbee** compatibles. Antes de comprar cada modelo, **búscalo en el catálogo** (<https://www.zigbee2mqtt.io/supported-devices/>) y mira qué "exposes" tiene: de ahí salen los nombres que usa este sistema.
   - **Botón de pánico**: debe anunciar una acción tipo `emergency`. Según el catálogo, botones como el Nedis ZBPB10BK y el Tuya SOS TS0215A la publican así. Si el tuyo solo manda `single`, ver "Ajustes".
   - **Contacto de puerta**: publica `contact` (`true` = cerrada, `false` = abierta) y `battery`. Prácticamente todos los contactos Zigbee lo hacen.
   - **Sirena**: publica su encendido con un objeto `warning` **cuyos campos cambian según el modelo**. Es el dato que más hay que verificar (ver "Sirena").

Los dispositivos **con corriente** (enchufes, sirenas de pared) hacen de repetidores y extienden el alcance; los de batería, no. En un local grande, planifica algún repetidor.

## Instalación

1. **Coordinador.** En `.env`:
   - Coordinador de red: `ZIGBEE_SERIAL_PORT=tcp://192.168.1.50:6638` (la IP y el puerto los da tu coordinador).
   - USB en Linux/Pi: `ZIGBEE_SERIAL_PORT=/dev/serial/by-id/usb-...` (usa esa ruta estable, no `/dev/ttyUSB0`) y arranca con el archivo extra:
     ```bash
     docker compose -f docker-compose.yml -f docker-compose.zigbee-usb.yml --profile zigbee up -d --build zigbee2mqtt
     ```
     (Se levanta solo `zigbee2mqtt`: el puente necesita el `devices.yml` del paso 5 y, sin él, se niega a arrancar.)
2. **Migración** (solo si ya tienes una base con datos; en una base nueva ya viene):
   ```bash
   docker compose exec -T postgres psql -U vigilancia -d vigilancia < postgres/init/010_physical.sql
   ```
3. **Arrancar** (sin USB / con coordinador de red):
   ```bash
   docker compose --profile zigbee up -d --build zigbee2mqtt
   ```
   La primera vez, Zigbee2MQTT abre un **asistente de configuración** en <http://localhost:8080> (solo accesible desde esa PC). Complétalo. En el archivo `zigbee/z2m/configuration.yaml` que genera, revisa que:
   - `permit_join` esté en `false` (solo se activa unos minutos al emparejar).
   - Pongas un `auth_token` en `frontend` si otras personas usan esa PC.
4. **Emparejar** cada dispositivo desde la interfaz de Zigbee2MQTT ("Permit join") y **ponle un nombre** (friendly name) claro: `boton_cajero`, `puerta_bodega`, `sirena_hall`. Esos nombres son los que usarás en el paso siguiente.
5. **Describir los dispositivos**: copia `zigbee/devices.example.yml` a `zigbee/devices.yml` y déjalo con tus nombres. Cada dispositivo puede llevar la cámara que cubre ese lugar (`camera:`) para que la alerta llegue con su video.
6. **Arrancar el puente:**
   ```bash
   docker compose --profile zigbee up -d --build zigbee-bridge
   docker compose logs zigbee-bridge      # debe listar tus dispositivos
   ```
   Si `devices.yml` tiene un error (tipo desconocido, clave mal escrita, sirena sin `turn_on`), el puente **no arranca** y el log dice cuál es el error y dónde. Es a propósito: es mejor que un botón muerto se note ahora y no en una emergencia. Además, el vigilante de servicios avisa (`service_offline`) si el puente cae.
7. **Reglas:** en la pantalla **Reglas de alerta** aparece la categoría *Alarmas físicas*. `door_opened_after_hours` solo dispara si configuraste el **horario de operación** del sitio.

## Pruebas (hazlas todas, y repítelas cada mes)

Sin tocar hardware, simulando lo que publica Zigbee2MQTT (usa tus credenciales MQTT):

```bash
docker compose exec mosquitto mosquitto_pub -u USUARIO -P CONTRASEÑA -t zigbee2mqtt/boton_cajero -m '{"action":"emergency"}'
```

Debe aparecer una alerta crítica de pánico. Con el hardware real:

| Prueba | Resultado esperado |
|---|---|
| Pulsar cada botón de pánico | Alerta crítica `panic_button` con la cámara asociada, en el móvil |
| Abrir cada puerta **fuera de horario** | `door_opened_after_hours` |
| Dejar una puerta abierta más de `left_open_seconds` | `door_left_open` (una sola vez por apertura) |
| Sacar la batería de un sensor | `sensor_offline`... **pero puede tardar hasta 25 h** (ver límites) |
| Hacer sonar la sirena a mano (abajo) | Suena, con el volumen y la duración esperados |

Si pulsas un botón y no pasa nada, casi siempre el `friendly_name` de `devices.yml` no coincide con el de Zigbee2MQTT (un dispositivo que no está en la lista se ignora). Mira `docker compose logs zigbee-bridge` y la pestaña "Logs" de Zigbee2MQTT.

## Sirena

- **El JSON de encendido varía por modelo.** El ejemplo de `zigbee/devices.example.yml` es de una sirena tipo Heiman (`warning: {duration, mode, strobe}`); la tuya puede usar otros campos o valores. Mira la página de tu modelo en el catálogo de Zigbee2MQTT y **pruébalo a mano** antes de fiarte:
  ```bash
  docker compose exec mosquitto mosquitto_pub -u USUARIO -P CONTRASEÑA -t zigbee2mqtt/sirena_hall/set -m '{"warning":{"duration":10,"mode":"emergency","strobe":false}}'
  ```
- **Política por defecto: solo suena con fuego** (`siren.on_rules: [fire_detected]`). Con un arma, un robo o un pánico, una sirena fuerte avisa al agresor y puede **escalar la violencia**; esos casos se atienden en silencio (el aviso va al móvil y a la central). Añade reglas solo si el cliente lo decide, y anota la decisión.
- Tiene enfriamiento (`cooldown_seconds`, 120 s por defecto) para que no se reactive con cada alerta.
- Con **fuego**, la sirena de este sistema **no sustituye** la alarma de incendios del edificio.

## Límites (conócelos antes de vender esto)

- **Depende de la PC.** Sin la PC (o sin Mosquitto, o sin `zigbee-bridge`), un botón de pánico no avisa a nadie. Si el sitio necesita alta disponibilidad, un botón de pánico dedicado a la central de alarmas sigue siendo imprescindible.
- **Detección de sensores caídos lenta en los de batería.** Zigbee2MQTT tarda hasta **25 h** (1500 min por defecto, configurable por dispositivo en Zigbee2MQTT) en dar por caído a un sensor que duerme; un dispositivo con corriente, unos 10 min. `sensor_battery_low` ayuda a anticiparse.
- **Coordinador caído:** si Zigbee2MQTT se cae, ningún botón ni sensor funciona; el sistema lo avisa (`sensor_offline` con el dispositivo `zigbee2mqtt`).
- **Un mensaje viejo nunca dispara una alerta.** Si el puente se reconecta y el broker le entrega un mensaje "retenido" (una foto de cuando ya pasó), lo ignora para no dar falsas alarmas. Por eso la primera lectura de una puerta es solo "línea base".
- **Los formatos vienen de la documentación de Zigbee2MQTT y del catálogo de dispositivos, no de una prueba con hardware.** Verifica cada modelo (sobre todo la sirena) antes de instalarlo en un cliente.
- **Un solo usuario MQTT** comparte Zigbee2MQTT con el resto del sistema (el broker de este proyecto no tiene ACL por servicio). Quien controle ese contenedor podría publicar mensajes falsos; por eso su interfaz web queda ligada a `127.0.0.1`.
- La clave de red Zigbee vive en `zigbee/z2m/` (excluida de git). **Guarda una copia**: si se pierde, hay que volver a emparejar todos los dispositivos.

## Alternativa: Home Assistant

Si el cliente ya tiene Home Assistant, puede usar sus propios dispositivos y automatizaciones sobre las alertas (`docs/home-assistant.md`, "Opción B"). `zigbee-bridge` es la ruta para quien **no** quiere instalar Home Assistant y solo necesita botones, puertas y sirena.
