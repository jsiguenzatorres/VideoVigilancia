# Honestidad de textos: frases que el código no respalda

Tarea T7 de la ola 1 (2026-12-10). Es una **lista para que Juan decida y edite**; no se tocó el `.docx` de la propuesta comercial ni el `.docx` de la investigación.

Cómo se hizo: se extrajo el texto de `marketing/Sistema-Videovigilancia-IA-Propuesta-Comercial.docx` (solo lectura) y se comparó, frase por frase, con lo que el código y `docs/` sí demuestran. Las filas «Sí» del análisis (A1, A2, A4, A5, A8, A20) son las únicas que se pueden afirmar sin reservas, y aun ellas solo como «existe en el código y tiene prueba sintética»: **nada ha corrido con cámaras reales**.

Leyenda de la columna *Estado*: **No respaldada** = el código dice lo contrario o no la sostiene; **Sin verificar** = el código existe pero nunca se probó con cámaras, hardware o servicios reales; **Decisión tuya** = no es un hecho técnico (propiedad, precio, comparaciones).

## 1. Propuesta comercial (`marketing/Sistema-Videovigilancia-IA-Propuesta-Comercial.docx`)

El «párrafo» es el número de orden del párrafo con texto dentro del documento.

| Párr. | Frase actual | Estado | Frase corregida propuesta |
|---|---|---|---|
| 14 | «Estas son capturas reales del panel de control… No son maquetas ni diseños conceptuales: es el sistema funcionando **de extremo a extremo**, desde la detección hasta la bitácora del incidente.» | No respaldada. El README dice que el stack nunca corrió de punta a punta ni con cámaras reales; el panel se probó contra un backend simulado. | «Estas son capturas del panel de control con datos de ejemplo de una terminal de referencia. Las pruebas hechas hasta hoy son de software; la validación con cámaras reales es el primer paso de la instalación piloto.» |
| 18 | «Detección de armas en video… ante un arma visible, se genera una alerta crítica…» (la frase termina prometiendo que no interviene ninguna persona) | No respaldada. No existe modelo de armas (`services/weapon-detector/models/` está vacío; el servicio no arranca sin él). Sin métricas de ningún tipo. Además contradice el principio de diseño «la IA avisa, una persona decide». | Quitarla de las funciones ofrecidas. Si se menciona: «Detección de armas: **en desarrollo**. Cuando exista un modelo validado, avisará para que una persona verifique; hoy no está disponible.» |
| 11 | «…modelos de inteligencia artificial que **detectan armas**, sonidos de riesgo, aforo excedido, vehículos no autorizados y objetos abandonados — y convierten esa detección en una **alerta inmediata**…» | No respaldada (armas) / Sin verificar (el resto; «inmediata» no está medido). | «Cada cámara se conecta a un sistema que avisa de aforo excedido, vehículos no autorizados en un andén, objetos abandonados y sonidos de riesgo, para que el personal verifique. Estas funciones están implementadas y probadas con datos sintéticos; se validan con cámaras reales en el piloto.» |
| 10 | «…un sistema que **observe, entienda** y avise.» | No respaldada como afirmación técnica (no hay comprensión; hay reglas y detectores). | «…un sistema que avise, para que una persona verifique.» |
| 3 | «Videovigilancia Inteligente y **Autónoma** con Inteligencia Artificial» | No respaldada: «autónoma» sugiere que no interviene nadie; el diseño es lo contrario. | «Videovigilancia con IA: la IA avisa, una persona decide.» |
| 4 | «Detección de amenazas **en tiempo real**… y **trazabilidad total**…» | No respaldada (latencia no medida; «total» no es demostrable: la bitácora detecta alteraciones de sus propias entradas, no cubre todo). | «Alertas por tipo de negocio, bitácora de incidentes y registro de cada cambio de configuración.» |
| 8 | «…evidencia **confiable** ante incidentes… todo desde un panel propio, sin depender de **licencias de terceros**.» | No respaldada. Se apoya en Frigate (MIT) y otros componentes de terceros; «confiable» no está probado. | «…evidencia con registro de quién hizo qué y cuándo… sin cuota de licencia por cámara ni por usuario.» |
| 20 | «Reconocimiento facial opcional contra listas de vigilancia propias, activable o desactivable según la normativa de cada cliente.» | Parcialmente respaldada. Desde esta ola viene **apagado por defecto** y se activa con asistente (finalidad y base legal). Antes estaba encendido. No hay medición de errores de coincidencia. | «Reconocimiento facial **apagado por defecto**. Solo se activa tras registrar finalidad, base legal y responsable, y no es infalible: puede dar falsas coincidencias, por eso una persona verifica. Revisa la normativa con asesoría legal local.» |
| 21 | «**Modelos con licencia…** — el motor de IA no depende de licencias restrictivas de terceros ni de pagos recurrentes.» | Sin verificar. Solo está respaldado YOLOX (Apache-2.0), el dataset de fuego D-Fire (CC0) y Frigate (MIT). No se verificó la licencia de los modelos que Frigate descarga (`jinav2`, LLaVA vía Ollama); el dataset de rostro cubierto es CC BY 4.0 (exige atribución). | Quitar la frase hasta revisar esas licencias. Alternativa verificable: «El sistema usa componentes de código abierto (Frigate, YOLOX) sin cuota de licencia por cámara.» |
| 25 | «Informes con huella digital — … hash SHA-256, que **certifica** que la evidencia entregada a una autoridad no fue alterada.» | No respaldada. El hash cubre el JSON del informe al exportarlo, **no el video**, y no se guarda para compararlo después (`routers/alerts.py`; `docs/decisiones-tecnicas.md` §8 lo admite). | «Exporta el informe del incidente (alerta, evento y notas) con una huella digital SHA-256 del contenido del informe; sirve para comprobar que ese archivo no cambió después de exportarlo. No incluye ni protege el video.» |
| 27 | «Control de flota por placa — cada andén sabe qué unidades están autorizadas y alerta ante una placa no reconocida.» | Sin verificar. Depende del lector de placas de Frigate; no se probó con placas salvadoreñas. Además el lector de placas viene apagado por defecto. | «Control de flota: avisa si se lee una placa que no está autorizada en un andén (requiere activar el lector de placas y validar su lectura con las placas del sitio).» |
| 28 | «Aforo por zona **en tiempo real**…» | Sin verificar (la doc propia dice que hay que comprobar si Frigate subcuenta a la gente quieta). | «Cuenta personas por zona y avisa si se supera el aforo configurado (a validar contra un conteo manual en el sitio).» |
| 29 | «Objetos abandonados — **identifica** bolsos o maletas…» | Sin verificar (solo pruebas sintéticas). | «Avisa de objetos que quedan quietos sin nadie cerca (probado con casos sintéticos; se calibra en el sitio).» |
| 19 | «Detección de audio de riesgo — gritos u otros sonidos de auxilio se detectan…» | Sin verificar (la doc del servicio admite que el endpoint de transcripción es «suposición razonable»). | «Aviso por sonidos de riesgo (gritos, disparos, vidrios) y palabras clave en español, pendiente de validar en el sitio.» |
| 31–34 | «Notificaciones push… Telegram… Compatible con Home Assistant… las alertas aparecen **al instante** en el dashboard.» | Sin verificar contra servicios reales (push exige HTTPS; Home Assistant sin instancia real; el panel en vivo se probó con backend simulado). | «Avisa por Telegram, correo, notificación push (con HTTPS) y webhook; se puede conectar a Home Assistant. Las alertas se muestran en el panel sin recargar.» (confirmar cada canal con una prueba real antes de ofrecerlo) |
| 36 | «Administración centralizada — todas las cámaras del sitio **—o de varias sedes—** se gestionan desde un único panel.» | No respaldada. No existe multi-sitio: una instalación por cliente. | «Todas las cámaras de un sitio se gestionan desde un único panel.» |
| 37 | «Parámetros por cámara — cada cámara activa o desactiva sus propias detecciones (**armas**, audio, etc.)» | Parcialmente. El interruptor de armas existe, pero no hay modelo. | «…sus propias detecciones (audio, horario fuera de operación, etc.).» |
| 40 | «Datos bajo control del cliente — … el video y los registros **nunca salen de su control**.» | No respaldada. `gdrive-backup` y `gdrive-continuous-sync` suben clips y grabación a Google Drive (un tercero, probablemente fuera del país). Es opcional, pero es el diseño por defecto del compose. | «Se instala en la infraestructura del cliente. El respaldo opcional a Google Drive envía grabaciones a un tercero: se activa solo por decisión del cliente.» |
| 41 | «Sin costo por cámara ni por usuario» | Sin verificar en su totalidad: el software no cobra por cámara, pero el hardware, la instalación y el respaldo en la nube sí cuestan. | «Sin cuota de licencia por cámara ni por usuario (hardware, instalación y soporte se cotizan aparte).» Precios: decisión tuya. |
| 43 | «Seguridad por defecto — contraseñas cifradas, límite de intentos y **credenciales obligatorias en cada componente interno**.» | Parcialmente. Contraseñas con bcrypt y límite de 10 intentos/min: sí. Lo de «cada componente interno»: `docs/seguridad.md` dice que Caddy y Mosquitto no se probaron levantados, y Postgres (5432) y MQTT (1883) quedan publicados al host por defecto. | «Contraseñas cifradas, límite de intentos de acceso y bitácora de cambios.» |
| 44–46 | «El primer **despliegue piloto** de este sistema es una terminal… **cuenta con evidencia trazable**… el personal sabe **en todo momento** si una unidad no autorizada ocupa un andén…» y el «Caso de referencia» de la portada (párr. 6). | No respaldada: no consta contrato ni instalación en operación. «En todo momento» es una garantía que nadie puede dar. | «Diseñado a partir de las necesidades de una terminal de transporte urbano. Aún no se ha instalado con cámaras reales; la primera instalación servirá de validación.» (solo si Juan confirma que no existe el piloto) |
| 50 | «Menor costo total… a diferencia de la **mayoría** de plataformas comerciales.» | Decisión tuya: comparación sin cifras propias ni de competidores locales. | Quitar, o sustentarla con una cotización comparada real. |
| 51 | «Es su sistema, no una suscripción — el **código y los datos son propiedad del operador**.» | Decisión tuya: es un término contractual, no se ve en el código. | Mantener solo si el contrato lo establece así. |
| 53 | «Sin dependencias restrictivas — construido sobre componentes con licencias comerciales abiertas…» | Sin verificar (ver párr. 21). | Misma salida que el párr. 21. |
| 42 | «Respaldo automático — la base de datos… se respalda de forma programada.» | Implementada (`postgres-backup`), sin probar de punta a punta. | «La base de datos se respalda cada día (restauración no probada aún en un equipo real).» |

Lo que **sí** se puede mantener como está: «botón de pánico y bitácora por incidente» (párr. 22–24: existe y tiene prueba sintética), «roles de usuario» (párr. 38) y la invitación del párr. 55 a una demostración en vivo «para validar la detección y el flujo de alertas antes de cualquier compromiso», que es justamente el tono honesto.

## 2. README (`README.md`)

| Frase actual | Problema | Corrección (aplicada o propuesta) |
|---|---|---|
| Tabla «Estado»: «Frigate (NVR, **LPR, rostros**, audio, GenAI) — Config completa, lista para apuntar a cámaras reales» | LPR y rostros vienen apagados desde esta ola; «lista para cámaras reales» nunca se probó. | **Aplicada:** «…LPR y rostros apagados por defecto». |
| «`api-backend` … CRUD completo (… flota, watchlist)» | Antes no había borrar placas ni API de rostros. | **Aplicada:** hoy sí existe (ola 1); se actualizó la fila. |
| Filas de `weapon-detector`, `fire-smoke-detector`, `face-cover-detector` | Ya decían «falta el modelo», pero sin marca visible. | **Aplicada:** se agrega «**En desarrollo**» a las tres. |
| «el motor de reglas completo con las **12** reglas cargadas» | Hay 31 reglas en `rules.yml`. | **Aplicada:** 31. |
| Paso 9: «`face_recognition.enabled` … **activo por defecto**» | Ya no es cierto. | **Aplicada.** |
| «`alert-orchestrator` — Servicio completo y funcional» | «Funcional» solo en pruebas sintéticas. | Propuesta: «Implementado, con prueba automática sintética». |
| «Frigate… Config completa, lista…» | Nunca corrió con cámaras reales. | Propuesta: «Configuración lista para probarse con cámaras reales (aún no probada)». |

## 3. Otros documentos del repo

| Dónde | Frase | Problema | Corrección propuesta |
|---|---|---|---|
| `docs/decisiones-tecnicas.md` §10 | «las 12 alertas» del piloto | `rules.yml` tiene 31 reglas. | «las alertas del piloto» o el número real. |
| `docs/arquitectura.md` | `weapon-detector` dibujado como «YOLOv8» | El código recomendado es YOLOX (Apache-2.0); YOLOv8 queda por retrocompatibilidad (AGPL). | «YOLOX (YOLOv8 solo por retrocompatibilidad)». |
| `docs/investigacion/Investigacion_Repositorios_Videovigilancia_IA.md` línea 127 | «✅ Cubierto, **listo para…**» (Frigate; la frase seguía con la palabra de producción) | Hallazgo del verificador. **Aplicada:** «Cubierto por Frigate (proyecto de terceros); este sistema aún no se validó con cámaras reales». Falta lo mismo en el `.docx` de esa investigación (no se editó). |
| `docs/instalacion-en-sitio.md` §«funciones pesadas» | «déjalas en `enabled: false` la primera noche» | Para rostros y placas ya es el valor por defecto. | **Aplicada.** |

## 4. Hallazgos automáticos que no se cambiaron (para `ignorar`)

El verificador de promesas marcó tres frases; solo una era una promesa al público:

| Dónde | Frase vedada | Por qué no se cambió |
|---|---|---|
| `docs/investigacion/…Repositorios_Videovigilancia_IA.md:57` la frase sobre detección de armas | Describe un **repositorio de terceros** (OpenThreatDetection) en una tabla de investigación interna; no es una promesa de este producto. | Agregar a `ignorar`. |
| `marketing/prompt-gemini-diseno-promocional.txt:84` la frase sobre abuso | Es la propia **lista de lo que NO se puede decir** («No digas que la IA… la frase sobre abuso…»). Es una prohibición, no una promesa. | Agregar a `ignorar`. |
| `docs/investigacion/…:127` «listo para…» (Frigate) | **Sí se corrigió** (ver arriba), porque una tabla de estado con ese texto puede leerse como estado del producto. | — |

Solo aviso («Por verificar»), sin cambios: «Tus cámaras ya graban. Ahora también avisan.» (`prompt-gemini-diseno-promocional.txt:32` y `:115`). Confírmala con el producto en vivo: depende de que el stack grabe y avise con cámaras reales, lo cual aún no consta.
