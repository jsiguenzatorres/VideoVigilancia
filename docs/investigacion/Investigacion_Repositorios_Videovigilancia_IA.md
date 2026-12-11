# Investigación: Repositorios open source para sistema de videovigilancia con IA

**Fecha:** 11 de agosto de 2026
**Metodología:** Investigación profunda multi-fuente — 5 ángulos de búsqueda, 22 fuentes primarias fetcheadas, 106 afirmaciones extraídas, 25 verificadas mediante votación adversarial (3 verificadores independientes por afirmación).
**Resultado de verificación:** 21 afirmaciones confirmadas, 4 refutadas.

## Objetivo de la investigación

Identificar y documentar repositorios de GitHub open source, activos, que sirvan de base para construir una aplicación propia de administración de cámaras WiFi (negocios/casas) con las siguientes capacidades:

1. Gestión/administración de cámaras IP/WiFi (descubrimiento, streaming RTSP/ONVIF, NVR)
2. Grabación y respaldo de video con integración a Google Drive
3. Reconocimiento de placas vehiculares/motos (ANPR/LPR) con base de datos consultable
4. Detección con IA de personas sospechosas / comportamiento anómalo
5. Detección de armas mediante visión por computadora
6. Análisis/transcripción de audio para detectar situaciones de riesgo
7. Sistema de alertas (push, email, telegram, webhooks)
8. Funcionalidades adicionales de control (dashboard, roles, Home Assistant, edge AI, multi-cámara)

## Hallazgo principal

**Ningún repositorio cubre los 8 requisitos por sí solo.** El ecosistema open source está fragmentado en piezas especializadas que deben combinarse. La pieza peor cubierta del mercado es el **análisis de audio para riesgo** (disparos, gritos, palabras clave): los candidatos evaluados no resistieron la verificación adversarial.

---

## 1. Núcleo NVR / gestión de cámaras (requisito 1)

| Repo | Stack | Licencia | Estrellas | Actividad | Qué cubre |
|---|---|---|---|---|---|
| [Frigate](https://github.com/blakeblackshear/frigate) | Python + Docker | **MIT** | ~35,000 | Muy activo (releases c/2-3 semanas, v0.18-beta1 jul-2026) | NVR + detección de objetos por IA local en tiempo real sobre feeds IP, RTSP/ONVIF |
| [ZoneMinder](https://github.com/ZoneMinder/zoneminder) | PHP/MySQL | GPL-2.0 | ~1,302 | Activo (ago-2026) | Solución de vigilancia completa (captura, análisis, grabación, monitoreo) para CCTV/IP/USB/analógicas en Linux, pero sin detección IA moderna |
| [Shinobi](https://gitlab.com/Shinobi-Systems/Shinobi) | Node.js | ⚠️ Incierta (ver caveats) | — | Activo | Streaming WebSocket, grabación directa a MP4, soporte ONVIF, RTSP H.264/H.265, MJPEG, compatibilidad con +6000 modelos de cámaras IP/USB |
| [Kerberos Agent](https://github.com/kerberos-io/agent) | Go | **MIT** | — | Activo | Sensor de movimiento por cambio de píxeles; sin IA propia (la IA vive en productos separados de Kerberos: Hub/Vault) |

**Recomendación:** **Frigate** es la mejor base. Licencia MIT limpia, detección de objetos por IA local ya integrada de fábrica, y el ecosistema de terceros más grande (Double Take, frigate-notify, integración MQTT/Home Assistant nativa).

> ⚠️ **Caveat:** la licencia exacta de Shinobi quedó sin resolver. Una afirmación sobre que usaría una licencia propietaria/custom ("Shinobi Open Source Software License Agreement") con límite de monitores en uso comercial fue **refutada** por el panel de verificación (voto 1-2), por lo que no se puede asumir con certeza si es GPLv3 puro u otra variante. Revisar el archivo LICENSE del repo directamente antes de cualquier uso comercial.

---

## 2. Reconocimiento de placas — ANPR/LPR (requisito 3)

| Repo | Stack | Licencia | Estrellas / Actividad | Qué aporta |
|---|---|---|---|---|
| [FastALPR](https://github.com/ankandrew/fast-alpr) | Python, ONNX Runtime | **MIT** | ~760★, último commit mar-2026 | Pipeline modular de 2 etapas: YOLO-v9-t-384 (detección de placa) + fast-plate-ocr (OCR de caracteres). Soporta CPU/CUDA/OpenVINO/DirectML/QNN. Modelos de detección/OCR intercambiables |
| [Open LPR](https://github.com/faisalthaheem/open-lpr) | Django + Next.js | Apache-2.0 | 231★, muy activo (último push ago-2026) | Usa modelo de visión-lenguaje **Qwen3-VL** (no pipeline CV tradicional) para detectar y hacer OCR de placas. API REST completa, persistencia SQLite/PostgreSQL |
| [ALPR-Database](https://github.com/algertc/ALPR-Database) | Docker/PostgreSQL | MIT | 102★, último push ago-2025 | **No es un sistema ANPR autónomo** — depende de un pipeline ALPR ya funcional en Blue Iris (NVR de Windows) + CodeProject.AI Server. Solo ingiere resultados vía webhook. Aporta valor como base de datos gratuita, completa, con búsqueda difusa (fuzzy search) |

**Recomendación:** **FastALPR** como microservicio independiente vía RTSP — es el más portable (Linux/Docker) y no depende de Windows/Blue Iris como ALPR-Database.

---

## 3. Detección de armas (requisito 5)

| Repo | Qué hace | Estado y caveats |
|---|---|---|
| [OpenThreatDetection](https://github.com/IterateAI/OpenThreatDetection) | Detecta armas de fuego, cuchillos, chalecos antibalas y máscaras de asalto en streams RTSP en tiempo real. Genera alertas con score de confianza, captura imágenes de la amenaza, y registra eventos con timestamp + geolocalización (lat/long). Entrenado con ~100 armas reales y 20,000 videos de amenazas/robos | ⚠️ Sin commits desde julio 2024 (no cumple estrictamente el criterio de "activo") |
| [Weapons-and-Knives-Detector-YOLOv8](https://github.com/JoaoAssalim/Weapons-and-Knives-Detector-with-YOLOv8) | Detector de armas de fuego y cuchillos con YOLOv8 + transfer learning sobre dataset personalizado de Roboflow | 49★, 20 forks, commit más reciente nov-2025. ⚠️ Inconsistencia de licencia: README dice MIT, archivo LICENSE dice GPL-3.0. Sin métricas de precisión publicadas |

> ⚠️ **Caveat crítico:** ninguna de las cifras de precisión de estos detectores de armas fue auditada de forma independiente por terceros — los únicos números provienen de los propios autores de cada proyecto.

---

## 4. Reconocimiento facial / personas sospechosas (requisito 4, 7, 8)

**[Double Take](https://github.com/jakowenko/double-take)** — MIT, 1,434★, última actividad reportada feb-2024.

No implementa su propio detector facial: es una **capa unificada de UI y API** que orquesta motores externos intercambiables:
- CompreFace
- Amazon Rekognition
- DeepStack
- Facebox

Se integra nativamente con **Frigate** (ingesta de imágenes vía suscripción a topics MQTT de Frigate) y publica resultados a topics propios (`double-take/matches/<name>`, `double-take/cameras/<camera>`). Cuando la integración MQTT de Home Assistant está configurada, **auto-crea sensores** que pueden disparar automatizaciones y notificaciones (Telegram, email, push, con imágenes adjuntas y botones de acción).

Motor de reconocimiento recomendado por debajo: **[CompreFace](https://github.com/exadel-inc/CompreFace)** — gratuito, self-hosted.

---

## 5. Análisis de audio para riesgo (requisito 6) — GAP del mercado

Este es el requisito peor cubierto de toda la investigación. Los candidatos evaluados fueron **refutados** por el panel de verificación adversarial por falta de evidencia suficiente:

- ❌ **AlertLens-Gunshot-Detection** — la afirmación de que ofrece detección edge/embebida sin necesidad de nube fue refutada (voto 1-2)
- ❌ **Gunshot-Detection-in-Audio** — las afirmaciones de 97.5% de precisión y predicción en tiempo real fueron refutadas (voto 1-2)
- [**Soter**](https://github.com/apispoint/soter) — única alternativa con evidencia sólida (voto 3-0), pero es un **proyecto de hardware DIY** (no software instalable): requiere placa BeagleBone Black Wireless, arreglo de 4 micrófonos MEMS, GPS e IMU, con clasificación ML en la nube. Costo mínimo estimado ~$200 en componentes. Inactivo desde febrero de 2022. Su **licencia prohíbe uso comercial gratuito** — entidades comerciales deben comprar el código fuente.

**Conclusión:** no existe una base de software reutilizable y verificada para este requisito. Habrá que construir este módulo desde cero, por ejemplo combinando un modelo de clasificación de audio tipo YAMNet con reglas de palabras clave sobre transcripción (Whisper u otro STT).

---

## 6. Integración con Google Drive (requisito 2)

**Ningún NVR evaluado soporta Google Drive de forma nativa** (ni Frigate, ni ZoneMinder, ni Shinobi, ni Kerberos Agent).

Kerberos Agent almacena en Kerberos Hub (S3), Kerberos Vault o Dropbox, con soporte listado como *work-in-progress* (no implementado) para Minio, Storj, Google Drive y FTP — existe un issue abierto (#95) pidiendo soporte de Google Drive con un placeholder de implementación pendiente.

**Conclusión:** el respaldo a Google Drive requerirá desarrollo propio, vía `rclone` o la API de Google Drive, sobre el almacenamiento local que ya genera Frigate.

---

## Arquitectura recomendada

```
Frigate (núcleo NVR + detección de objetos por IA local, MIT)
 │
 ├─ FastALPR (microservicio ANPR/LPR vía RTSP, MIT) ──► Base de datos de placas (PostgreSQL)
 │
 ├─ Double Take + CompreFace (reconocimiento facial / personas sospechosas)
 │
 ├─ OpenThreatDetection o modelo YOLOv8 propio (detección de armas —
 │    evaluar reentrenar dado que ambas opciones están inactivas)
 │
 ├─ Módulo propio de audio (YAMNet + reglas de palabras clave / Whisper)
 │    — GAP del mercado, sin base OSS confiable disponible
 │
 ├─ Módulo propio de backup a Google Drive (rclone / Google Drive API)
 │
 └─ MQTT / Webhooks ──► Home Assistant ──► Alertas
        (Telegram, email, push — vía Double Take + frigate-notify)
```

### Resumen de piezas por requisito

| Requisito | Solución recomendada | Estado |
|---|---|---|
| 1. Gestión cámaras IP/WiFi, NVR | Frigate | ✅ Cubierto por Frigate (proyecto de terceros); este sistema aún no se validó con cámaras reales |
| 2. Backup a Google Drive | Desarrollo propio (rclone/API) | ❌ No existe en el ecosistema, hay que construirlo |
| 3. ANPR/LPR + BD | FastALPR + BD propia | ✅ Cubierto con integración |
| 4. Personas sospechosas / comportamiento | Frigate (objetos) + Double Take + CompreFace (caras) | ✅ Cubierto parcialmente, sin re-identificación avanzada |
| 5. Detección de armas | OpenThreatDetection o YOLOv8 propio | ⚠️ Cubierto pero con proyectos inactivos, sin auditoría de precisión |
| 6. Audio de riesgo | Desarrollo propio (YAMNet + keywords) | ❌ GAP total del mercado open source |
| 7. Alertas | Double Take + frigate-notify + Home Assistant | ✅ Cubierto |
| 8. Dashboard, roles, Home Assistant, multi-cámara | Frigate + Home Assistant | ✅ Cubierto |

---

## Caveats generales de la investigación

- Los votos 2-1 (arquitectura de Shinobi, base de datos de ALPR-Database) indican cierta discrepancia entre verificadores, aunque la mayoría confirmó la evidencia. Se recomienda validación manual adicional antes de basar decisiones críticas en esos puntos.
- OpenThreatDetection y Soter, aunque técnicamente sólidos en su documentación, están inactivos desde 2024 y 2022 respectivamente — no cumplen estrictamente el criterio de "proyecto activo" y deben tratarse como código de referencia o punto de partida, no como dependencias con soporte continuo.
- Ninguna cifra de precisión de los detectores de armas fue auditada de forma independiente por terceros.
- La integración con Google Drive no existe de forma nativa en ningún NVR evaluado.
- Todas las cifras de estrellas y actividad reflejan el estado al 11 de agosto de 2026 y pueden cambiar rápidamente, especialmente en proyectos pequeños de ANPR o detección de armas con pocos mantenedores.

## Preguntas abiertas

1. ¿Existe algún repositorio activo y con evidencia verificable especializado en detección de disparos por audio (gunshot detection) como módulo de software? Los principales candidatos evaluados fueron refutados por el panel.
2. ¿Cuáles son los términos de licencia exactos y vigentes de Shinobi (edición community vs. pro)? La afirmación sobre licencia propietaria con restricciones comerciales fue refutada.
3. ¿Es viable conectar CodeProject.AI Server (usado por ALPR-Database) directamente a Frigate en lugar de depender de Blue Iris en Windows, para mantener toda la solución en Linux y Docker?
4. ¿Qué opciones open source existen específicamente para re-identificación de personas y detección de comportamiento anómalo más allá de la detección básica de objetos que ya trae Frigate? Ningún repositorio confirmado en esta investigación cubre ese subrequisito de forma explícita y robusta.

## Fuentes consultadas

| Fuente | Calidad | Ángulo de búsqueda |
|---|---|---|
| [github.com/blakeblackshear/frigate](https://github.com/blakeblackshear/frigate) | Primaria | NVR/VMS |
| [github.com/ZoneMinder/zoneminder](https://github.com/ZoneMinder/zoneminder) | Primaria | NVR/VMS |
| [gitlab.com/Shinobi-Systems/Shinobi](https://gitlab.com/Shinobi-Systems/Shinobi) | Primaria | NVR/VMS |
| [github.com/kerberos-io/agent](https://github.com/kerberos-io/agent) | Primaria | NVR/VMS |
| [bigiron.cc/guides/frigate-vs-shinobi-vs-zoneminder](https://www.bigiron.cc/guides/frigate-vs-shinobi-vs-zoneminder) | Blog | NVR/VMS |
| [github.com/algertc/ALPR-Database](https://github.com/algertc/ALPR-Database) | Primaria | ANPR/LPR |
| [github.com/faisalthaheem/open-lpr](https://github.com/faisalthaheem/open-lpr) | Primaria | ANPR/LPR |
| [github.com/ankandrew/fast-alpr](https://github.com/ankandrew/fast-alpr) | Primaria | ANPR/LPR |
| [github.com/IterateAI/OpenThreatDetection](https://github.com/IterateAI/OpenThreatDetection) | Primaria | Armas / comportamiento IA |
| [github.com/JoaoAssalim/Weapons-and-Knives-Detector-with-YOLOv8](https://github.com/JoaoAssalim/Weapons-and-Knives-Detector-with-YOLOv8) | Primaria | Armas / comportamiento IA |
| [github.com/robertanto/Real-Time-Sound-Event-Detection](https://github.com/robertanto/Real-Time-Sound-Event-Detection) | Secundaria | Audio de seguridad |
| [github.com/sagaryash001/AlertLens-Gunshot-Detection](https://github.com/sagaryash001/AlertLens-Gunshot-Detection) | Primaria | Audio de seguridad |
| [github.com/Neethuharii/Scream-Detection](https://github.com/Neethuharii/Scream-Detection) | Blog | Audio de seguridad |
| [github.com/hasnainnaeem/Gunshot-Detection-in-Audio](https://github.com/hasnainnaeem/Gunshot-Detection-in-Audio) | Primaria | Audio de seguridad |
| [github.com/apispoint/soter](https://github.com/apispoint/soter) | Primaria | Audio de seguridad |
| [github.com/ShawnHymel/ei-keyword-spotting](https://github.com/ShawnHymel/ei-keyword-spotting) | Primaria | Audio de seguridad |
| [github.com/jakowenko/double-take](https://github.com/jakowenko/double-take) | Primaria | Almacenamiento / alertas / ecosistema |
| [github.com/exadel-inc/CompreFace](https://github.com/exadel-inc/CompreFace) | Primaria | Almacenamiento / alertas / ecosistema |
| [github.com/codeproject/CodeProject.AI-Server](https://github.com/codeproject/CodeProject.AI-Server) | Primaria | Almacenamiento / alertas / ecosistema |
| [github.com/0x2142/frigate-notify](https://github.com/0x2142/frigate-notify) | Primaria | Almacenamiento / alertas / ecosistema |
| [github.com/ryzendigo/frigate-alerts](https://github.com/ryzendigo/frigate-alerts) | Primaria | Almacenamiento / alertas / ecosistema |
| [github.com/blakeblackshear/frigate/discussions/4315](https://github.com/blakeblackshear/frigate/discussions/4315) | Foro | Almacenamiento / alertas / ecosistema |

---

*Informe generado mediante investigación profunda multi-agente con verificación adversarial (3 votos independientes por afirmación). Estadísticas: 5 ángulos de búsqueda, 22 fuentes fetcheadas, 106 afirmaciones extraídas, 25 verificadas, 21 confirmadas, 4 refutadas, 104 llamadas a agentes.*
