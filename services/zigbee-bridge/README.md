# zigbee-bridge

Traduce los mensajes de **Zigbee2MQTT** (botones de pánico, contactos de puerta, sirena) a eventos del sistema. Guía de instalación, hardware y límites: [`docs/alarmas-fisicas.md`](../../docs/alarmas-fisicas.md). No hay modelo ni IA: es lógica sobre mensajes MQTT.

| Entrada (Zigbee2MQTT) | Salida | Regla |
|---|---|---|
| Botón: `action` = `emergency` / `panic` / `hold` | `vigilancia/manual/panic` (el **mismo** tópico y formato que el botón del dashboard) | `panic_button` (crítica, bloqueada) |
| Contacto: `contact` pasa de `true` (cerrada) a `false` (abierta) | `vigilancia/physical/<dispositivo>/event` `door_opened` | `door_opened_after_hours` (solo fuera del horario de operación) |
| Contacto abierto más de `left_open_seconds` | `door_left_open` (una vez por apertura) | `door_left_open` |
| `battery` ≤ umbral, o `battery_low: true` | `sensor_battery_low` (una vez; se rearma al recuperarse) | `sensor_battery_low` |
| Disponibilidad `offline` de un dispositivo, o `bridge/state` offline | `sensor_offline` (dispositivo o `zigbee2mqtt`) | `sensor_offline` |
| Alerta del orquestador de una regla listada en `siren.on_rules` | `zigbee2mqtt/<sirena>/set` con el JSON `turn_on` | — |

## Configuración: `zigbee/devices.yml`

Se copia de `zigbee/devices.example.yml` (está comentado). Reglas de diseño:

- **Validación estricta**: tipo desconocido, clave mal escrita, sirena sin `turn_on` o reglas de sirena sin sirena → el servicio **no arranca** y el log dice cuál es el error. Un botón de pánico mal descrito no debe fallar en silencio.
- **`turn_on` / `turn_off`, no `on` / `off`**: YAML 1.1 lee `on:` y `off:` como los booleanos `true`/`false` y la clave se pierde. Si alguien los escribe, el error lo explica.
- **`single` no cuenta como pánico por defecto**: un toque suelto se activa demasiado fácil por error. Añádelo en `actions:` solo si tu botón no manda otra cosa.
- **Por defecto la sirena solo suena con `fire_detected`.** Con armas o robos una sirena puede escalar la violencia.

## Decisiones que conviene conocer

- **Los mensajes retenidos nunca disparan un pánico ni una apertura.** Al reconectar, el broker entrega la última foto de cada tópico; reproducirla daría una falsa alarma. La primera lectura de una puerta es solo línea base (si ya estaba abierta, sí cuenta para "abierta demasiado tiempo").
- El evento físico usa el **nombre del dispositivo** como "cámara" del evento (así el enfriamiento de cada regla es por puerta/sensor y dos puertas frente a la misma cámara no se tapan entre sí); la cámara que cubre el lugar viaja en el payload.
- Publica su estado en `vigilancia/system/health/zigbee-bridge` (con testamento `offline`): el vigilante de servicios (`service_offline`) avisa si el puente cae.

## Probar

```bash
cd services/zigbee-bridge
pip install -r requirements.txt     # paho-mqtt, pydantic, PyYAML y vigilancia_common
PYTHONPATH=../common python -m app.selftest_bridge
```

Cubre: pánico (acciones válidas, toque suelto, retenidos, desconocidos), puerta (apertura, abierta demasiado tiempo, reinicio al cerrar), batería y disponibilidad, coordinador caído, sirena (reglas, enfriamiento, payload exacto), validación de la configuración (incluida la trampa `on:` de YAML y el `devices.example.yml` del repo), cableado MQTT y arranque estricto.

> Los formatos de los mensajes salen de la documentación de Zigbee2MQTT y del catálogo de dispositivos. **No se han probado con hardware real**: verifica cada modelo (sobre todo el JSON de la sirena) antes de instalarlo.
