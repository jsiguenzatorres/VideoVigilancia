# Integración con Home Assistant

Dos formas de integrar, de complejidad/robustez distinta. Ambas gratis y de
código abierto (Home Assistant Core es Apache-2.0; MQTT ya es parte del
stack). Puedes usar una o las dos a la vez.

## Opción A (ya implementada): notificador REST — `home_assistant` en `alert-orchestrator`

`services/alert-orchestrator/app/notifiers/home_assistant.py` llama al
servicio de `notify` de tu instancia de HA vía su REST API, cuando
`home_assistant` está en `SEVERITY_*_CHANNELS` de una severidad.

**Setup:**

1. En Home Assistant: perfil de usuario (esquina inferior izquierda) →
   pestaña "Seguridad" → "Long-Lived Access Tokens" → crear uno. Cópialo a
   `HOME_ASSISTANT_TOKEN` en tu `.env`.
2. `HOME_ASSISTANT_URL`: la URL base de tu instancia (ej.
   `http://homeassistant.local:8123`).
3. `HOME_ASSISTANT_NOTIFY_SERVICE`: el servicio de notify a invocar.
   Para ver los tuyos: Configuración → Automatizaciones y escenas →
   pestaña "Servicios" (o "Acciones" en versiones recientes), busca
   "notify" — suele haber uno genérico (`notify.notify`, avisa a todos los
   dispositivos móviles con la app de HA) y uno por dispositivo
   (`notify.mobile_app_<nombre-del-telefono>`).

**Limitación conocida**: el shape exacto de la respuesta/errores de esta
API no se verificó contra una instancia real de HA en este scaffold (igual
que ya advertía el código original) — si `home_assistant` aparece como
canal fallido en los logs de `alert-orchestrator`, revisa primero que el
nombre del servicio y el token sean correctos con un `curl` manual:

```bash
curl -X POST \
  -H "Authorization: Bearer $HOME_ASSISTANT_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"title":"prueba","message":"hola"}' \
  "$HOME_ASSISTANT_URL/api/services/notify/notify"
```

## Opción B (recomendada si vas a automatizar algo más que un aviso): MQTT nativo

`alert-orchestrator` ya publica cada alerta en `vigilancia/alert-orchestrator/alerts`
(ver `docs/mqtt-contract.md`) — Home Assistant puede suscribirse **directamente**
a ese topic con su integración nativa de MQTT, sin pasar por el notificador REST
de arriba. Esto es más robusto (no depende de que adivinemos bien el shape de la
API REST de tu versión de HA) y te permite disparar lo que sea desde una
automatización normal de HA (encender luces, activar una sirena, mandar un
push con la app oficial de HA, etc.), no solo un `notify`.

En Home Assistant, agrega un sensor MQT que parsee el JSON del último
mensaje (ver el payload completo en `docs/mqtt-contract.md`):

```yaml
# configuration.yaml
mqtt:
  sensor:
    - name: "Última alerta de vigilancia"
      state_topic: "vigilancia/alert-orchestrator/alerts"
      value_template: "{{ value_json.description }}"
      json_attributes_topic: "vigilancia/alert-orchestrator/alerts"
      json_attributes_template: "{{ value_json | tojson }}"
```

Y una automatización que reacciona a alertas críticas:

```yaml
# automations.yaml
- alias: "Vigilancia: alerta crítica"
  trigger:
    - platform: mqtt
      topic: "vigilancia/alert-orchestrator/alerts"
  condition:
    - condition: template
      value_template: "{{ trigger.payload_json.severity == 'critical' }}"
  action:
    - service: notify.notify
      data:
        title: "{{ trigger.payload_json.description }}"
        message: "Cámara: {{ trigger.payload_json.camera }}"
    # ejemplos de qué más disparar, según lo que tengas en HA:
    # - service: light.turn_on
    #   target: { entity_id: light.exterior }
    # - service: siren.turn_on
    #   target: { entity_id: siren.alarma }
```

Tu instancia de HA necesita apuntar al mismo broker Mosquitto que usa este
proyecto (`mosquitto`, puerto `1883` — expuesto al host en
`docker-compose.yml`, así que si HA corre en la misma red o en la misma
máquina/VLAN puede conectarse directo).

## Cuál elegir

- Solo quieres un aviso simple en el móvil vía la app de HA → Opción A alcanza.
- Quieres automatizar acciones (luces, sirena, escenas) o no confías en que
  la Opción A funcione igual en tu versión de HA → Opción B, que además no
  depende de que `alert-orchestrator` conozca nada de HA (menos acoplamiento).
