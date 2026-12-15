# Escenario simulado: probar sin cámaras reales

Una tienda con 4 cámaras ficticias (`entrada`, `bodega`, `estacionamiento`, `caja`). El script publica por MQTT lo que «verían» esas cámaras y comprueba por la API que salió lo que debía salir, y solo eso.

> **Qué es y qué no es.** Los eventos los inventa el script con el formato documentado de Frigate. **No hay video, ni detección real de personas, placas o rostros, ni Frigate.** Prueba lo que pasa *después* de que Frigate detecta algo: reglas, alertas, API, privacidad, retención y diagnóstico. Que Frigate detecte bien con tus cámaras solo se prueba con las cámaras reales (sección 4).

## 1. Cómo correrlo (sin Docker)

Necesita Python con las dependencias de `services/api-backend/requirements.txt` y `services/alert-orchestrator/requirements.txt`, más `paho-mqtt` y `amqtt`.

```powershell
python scripts/simulador/escenario.py
```

Levanta un broker MQTT local, el api-backend y el alert-orchestrator **reales** sobre una base SQLite temporal, corre el escenario y los apaga. Sale con código 1 si algo falla. Con `--mantener` deja API y orquestador vivos para mirar el panel (puerto 8000 de la API). Los logs quedan en la carpeta temporal que imprime al inicio.

Contra un stack de Docker ya levantado (Postgres real y Mosquitto), sin los pasos que necesitan la base directa:

```powershell
$env:TOKEN_ADMIN = "<token de un administrador>"
python scripts/simulador/escenario.py --api http://localhost:8000 --mqtt localhost:1883
```

## 2. Qué verifica (29 comprobaciones, todas correctas al 2026-12-15)

| Bloque | Comprobaciones |
|---|---|
| Configuración | Horario de operación guardado. Placas vigiladas rechazadas (409) mientras el reconocimiento de placas no está activado. El asistente de privacidad lo activa y avisa del paso manual en Frigate. Placa vigilada agregada con motivo. |
| 10 situaciones → 10 alertas | Persona en bodega fuera de horario; placa vigilada; amenaza crítica y actividad sospechosa de la IA de Frigate; cámara tapada; audio de riesgo; cola larga; aforo excedido; botón de pánico; Frigate fuera de línea. Ni una alerta de más (la placa de un visitante no alerta). |
| Robustez | La misma placa dentro del tiempo de espera no repite alerta. Mensajes mal formados no tumban al orquestador y el siguiente evento sí alerta. |
| Falsas alertas | Marcar falsa con motivo y confirmar; el informe las cuenta y no da por fiable una tasa con una sola revisión. |
| Retención | El evento de placa que escribió el orquestador pierde la placa al vencer; la alerta se conserva. |
| Diagnóstico | `GET /api/doctor` menciona a Frigate (que no está) y revisa MQTT. |

## 3. Qué encontró (y quedó corregido en esta rama)

1. **`GET /api/alerts` y `GET /api/events` daban error 500 con datos reales.** Postgres entrega los identificadores como UUID y los modelos de respuesta declaraban `id: str`; Pydantic 2 no convierte UUID a texto. Existía antes de la ola 1. Corregido en `schemas.py`; prueba de regresión `test_listas_con_identificadores_uuid` (falla sin el arreglo, pasa con él).
2. **Un solo mensaje que fallara tumbaba el orquestador.** Una excepción al procesar un mensaje (payload que no valida, error de base de datos) terminaba el proceso. Docker lo reiniciaría, pero se perderían las alertas durante el reinicio. Corregido en `mqtt_client.py` (se registra y se sigue); lo cubre el escenario.
3. **La placa leída solo se reconocía en `sub_label` o en `data.recognized_license_plate`.** Si Frigate la entrega como campo de primer nivel, una placa de la lista de vigilancia nunca alertaría. No se pudo confirmar contra Frigate real (el propio código ya avisaba que el formato no estaba verificado). Ahora acepta las tres formas; prueba `python -m app.selftest_parsers`.

**Pendiente de confirmar con Frigate real:** dónde pone exactamente Frigate la placa leída y el nivel de amenaza (`potential_threat_level`) en `frigate/events` y `frigate/reviews`. Se comprueba así, con el stack levantado y una cámara que vea una placa:

```powershell
docker compose exec mosquitto mosquitto_sub -t "frigate/events" -v
docker compose exec mosquitto mosquitto_sub -t "frigate/reviews" -v
```

## 4. Del escenario a las cámaras reales

Orden sugerido, de lo barato a lo caro:

1. **Stack en Docker sin cámaras** (Postgres y Mosquitto reales): aplicar las migraciones 011 a 013 y correr el escenario con `--api`/`--mqtt`. Cierra la brecha SQLite frente a Postgres.
2. **Una cámara real en Frigate**, con reconocimiento facial y de placas apagados: ver el diagnóstico (`/diagnostico`), confirmar que llegan `frigate/events` y que una persona frente a la cámara fuera del horario genera la alerta.
3. **Placas**, solo con la activación registrada en el asistente de privacidad: confirmar el formato real con `mosquitto_sub` (arriba).
4. **Falsas alertas**: dejar correr una semana y revisar el informe por regla antes de cambiar umbrales.
5. Detección de armas, fuego/humo y rostro cubierto: **no** forman parte de la prueba hasta que exista un modelo entrenado.
