# alert-orchestrator

Único punto que decide severidad y despacha notificaciones. Consume MQTT de Frigate (`frigate/events`, `frigate/reviews`) y de los microservicios propios (`vigilancia/weapon-detector/+/detection`, `vigilancia/audio-risk/+/alert`), evalúa `app/rules/rules.yml`, persiste en Postgres y notifica por Telegram/email/webhook/Home Assistant.

## Configurar

Variables relevantes en `.env` (raíz del proyecto): `TELEGRAM_BOT_TOKEN`, `TELEGRAM_DEFAULT_CHAT_ID`, `SMTP_*`, `ALERT_WEBHOOK_URL`, `HOME_ASSISTANT_URL`/`HOME_ASSISTANT_TOKEN`, y el mapeo `SEVERITY_*_CHANNELS`.

Reglas de negocio: edita `app/rules/rules.yml` (no requiere rebuild, se monta como volumen en docker-compose.yml).

## Pendiente / siguiente iteración

- `HomeAssistantNotifier` usa el servicio genérico `notify.notify` — ajústalo a tu integración real de HA (ej. `notify.mobile_app_xxx`).
- Notificaciones push (WebPush/VAPID) no implementadas — se puede delegar en el sistema nativo de Frigate o construir uno propio.
- El parseo de `frigate/events`/`frigate/reviews` en `app/mqtt_client.py` está basado en el esquema público documentado de Frigate pero **no verificado contra una instancia real**. Confirma con `mosquitto_sub -t "frigate/#" -v` durante la Fase 1 y ajusta si algún campo no calza (especialmente dónde queda `potential_threat_level` dentro de `frigate/reviews`).
- Los eventos que persiste este servicio no rellenan `camera_id` (requiere un registro de cámaras con `frigate_name`, que todavía no existe — ver `services/api-backend`). El nombre de cámara sí viaja como texto en `events.payload`/en cada `UnifiedAlert`, así que no se pierde información, solo falta el FK para reportes relacionales.

## Verificar localmente (con el stack levantado)

```powershell
mosquitto_sub -h localhost -p 1883 -t "vigilancia/#" -v
docker compose exec postgres psql -U vigilancia -d vigilancia -c "select * from alerts order by created_at desc limit 5;"
```
