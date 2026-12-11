# Ola 1 de mejoras: qué se hizo, con qué evidencia y qué falta

Fecha: 2026-12-10. Rama: `claude/mejoras-ola1-videovigilancia-df9820` (sin push ni despliegue).

**Regla de lectura:** toda la evidencia de abajo es con datos sintéticos (SQLite en memoria, respuestas simuladas, base falsa en el panel). **Nada se probó con cámaras reales, con Frigate real ni con un cliente.** Lo que eso impide afirmar está en la sección 4.

## 1. Qué se hizo

| Tarea | Resultado | Dónde |
|---|---|---|
| T1 Rostros/placas apagados por defecto + asistente con finalidad y base legal | `lpr.enabled` y `face_recognition.enabled` en `false` en las 4 configs de Frigate; asistente que exige finalidad, base legal, responsable y retención; no enciende Frigate (paso manual) | `frigate/config/*`, `scripts/check_privacy_defaults.py`, `routers/privacy.py`, `docs/privacidad.md` |
| T2 Retención y borrado | Política por tipo de dato, vista previa, purga a mano y programada, auditada | `retention.py`, `routers/retention.py`, `postgres/init/012_retention.sql` |
| T3 Administración de rostros/placas | Alta/baja/reactivación con motivo, auditoría enmascarada, pantalla de rostros, lista de placas reconocidas | `routers/faces.py`, `routers/plates.py`, `FacesPage.jsx`, `WatchlistPage.jsx` |
| T4 Falsas alertas | «Marcar como falsa/confirmar» en la alerta; informe por regla con tasa, cámaras principales y umbral sugerido | `routers/alerts.py`, `routers/reports.py`, `ReportsPage.jsx`, `013_alert_feedback.sql` |
| T5 Reportes operativos anónimos | Aforo por hora, colas por hora, horas pico, CSV solo con columnas agregadas | `routers/reports.py`, `ReportsPage.jsx` |
| T6 Doctor de instalación | `GET /api/doctor` (admin), `scripts/doctor.py`, pantalla Diagnóstico | `vigilancia_common/doctor.py`, `routers/doctor.py`, `DoctorPage.jsx` |
| T7 Honestidad de textos | Lista de frases sin respaldo y correcciones propuestas; README corregido; reglas que necesitan modelo entrenado marcadas «En desarrollo» | `docs/honestidad-textos.md`, `README.md`, `AlertRulesPage.jsx` |
| Transversal | Ficha del asistente virtual (propuesta para ola 2, no implementado) | `docs/asistente-virtual.md` |

## 2. Evidencia reproducible

Desde la carpeta del repo (Windows, Python con las dependencias de `services/api-backend/requirements.txt`):

```powershell
# T1: los 8 interruptores apagados (exit 0). Si alguno se enciende: exit 1 con el archivo.
python scripts/check_privacy_defaults.py

# T1-T6: 12 pruebas (cadena de auditoría incluida)
cd services/api-backend; $env:PYTHONUTF8=1; $env:PYTHONPATH="../common"; python -m app.selftest_ola1

# Reglas y auditoría que ya existían (no se rompieron)
python -m app.selftest_rules_audit

# Motor de reglas (31 reglas de rules.yml)
cd ../alert-orchestrator; python -m app.selftest_rules

# Panel
cd ../../frontend; npm ci; npx vite build

# T6 en esta máquina (sin stack levantado: reporta fallas esperadas)
python scripts/doctor.py --skip-docker
```

Resultados al 2026-12-10: `selftest_ola1` 12/12; `selftest_rules_audit` y `selftest_rules` pasan; el build del panel compila; `check_privacy_defaults.py` sale 0 y, con una prueba de mutación (se encendió `lpr.enabled` en `config.cpu.yml`), sale 1 con `FALLA config.cpu.yml: lpr.enabled = True`.

Verificación en el panel (base falsa en SQLite + Vite local): el asistente de Privacidad activó placas de punta a punta y mostró el paso manual de Frigate; Informes mostró 60 % de falsas con «pocas revisadas: no fiable» y umbral sugerido 0.81; Aforo por hora mostró barras y horas pico; Diagnóstico mostró las fallas con «Cómo arreglarlo»; la regla de armas muestra «En desarrollo».

## 3. Decisiones de diseño (y por qué)

- **No existe quien escriba `plates_detected`/`faces_detected`.** Lo reconocido llega a `events` (`event_type` plate/face, texto en `sub_label`, carga completa en `payload`). Por eso la retención **anonimiza** eventos y no los borra (las alertas dependen del evento).
- **La activación no toca Frigate.** Un servicio web no debe reescribir la config de otro contenedor sin que alguien lo vea; queda como paso manual con aviso explícito, y el doctor detecta la discrepancia.
- **Retención por defecto 30 días** para dato personal y 365 para conteos: valores técnicos de partida, no dictamen legal.
- **Falsa alerta:** el umbral sugerido no se aplica solo; una persona edita `min_confidence` en `rules.yml`. La tasa solo se muestra como fiable con 10 o más alertas revisadas.
- **Aforo por hora** ponderado por tiempo (cada muestra vale hasta la siguiente, tope 30 min) y en la zona horaria del sitio (`site_profile.operating_hours.timezone`, si no, America/El_Salvador).
- **«En desarrollo»** = la regla declara en `requires` un «modelo entrenado» (armas, fuego/humo, rostro cubierto).

## 4. Límites: lo que NO está probado

- **Lectura de Frigate (`/api/version`, `/api/config`, `/api/stats`) escrita según su documentación y probada solo con respuestas simuladas.** Falta correrla contra una instancia real.
- Las pruebas usan SQLite: no ejercitan triggers ni SQL propio de Postgres. Falta aplicar 011–013 y correr el flujo en el Postgres de Docker.
- La purga no toca notas de alertas, videos/capturas de Frigate ni lo copiado a Drive.
- Las placas de la flota autorizada (`authorized_fleet`) no dependen de la activación de placas.
- Los reportes de aforo y colas dependen de que los servicios de aforo y colas estén escribiendo datos reales; con cámaras reales no se probó.
- Las detecciones de armas, fuego/humo y rostro cubierto siguen sin modelo entrenado ni validación.

## 5. Afirmaciones comerciales: qué puede pasar de «Por verificar» a «Sí»

Con la evidencia de arriba (sintética):

| Afirmación | Estado | Evidencia |
|---|---|---|
| Reconocimiento facial y de placas vienen apagados de fábrica | **Sí (código)** | `scripts/check_privacy_defaults.py` |
| Activarlos exige finalidad, base legal y queda auditado | **Sí (código)** | `selftest_ola1` (T1) |
| La retención de datos personales se configura y se purga sola | **Sí (código)** | `selftest_ola1` (T2) |
| Se puede marcar una alerta como falsa y ver la tasa por regla | **Sí (código)** | `selftest_ola1` (T4) |
| Informes de aforo/colas por hora sin datos personales, exportables | **Sí (código)** | `selftest_ola1` (T5) |
| Un diagnóstico dice qué falta en la instalación | **Sí (código)**, lectura de Frigate sin probar en real | `selftest_ola1` (T6) |
| Detecta armas / fuego / rostro cubierto | **No**: «En desarrollo» | falta modelo entrenado |
| Funciona con cámaras reales en un cliente | **No**: falta piloto | ver sección 6 |

## 6. Pendiente de Juan

1. **Piloto con cámaras reales** (sin esto nada de lo anterior se afirma «validado en campo»). Pasos: levantar el stack, correr `python scripts/doctor.py`, revisar Diagnóstico y dejar capturas.
2. Aplicar migraciones 011–013 en el Postgres de Docker de cada instalación existente (comandos en `docs/privacidad.md`).
3. Asesoría legal sobre biometría (base legal, aviso a las personas) y confirmar los plazos de retención por defecto; decidir si la casilla «revisado con asesor» es requisito duro.
4. Decidir si se invierte en el modelo de armas (hoy la regla está marcada «En desarrollo»).
5. Credenciales de Drive y hardware Zigbee (siguen pendientes de antes).
6. Aplicar las correcciones de `docs/honestidad-textos.md` en la propuesta `.docx` (no se editó) y revisar `marketing/collage_dashboard.png`.
7. Agregar a `ignorar` del verificador las dos frases que son nombre de módulo o lista de «NO digas» (sección 4 de `docs/honestidad-textos.md`).
8. Confirmar en vivo la frase «Tus cámaras ya graban. Ahora también avisan.» (`marketing/prompt-gemini-diseno-promocional.txt:32` y `:115`), que se dejó sin cambiar.
9. Subir la rama (`git push`) y abrir PR solo cuando Juan lo confirme. No se hizo push ni despliegue.
