# Ficha: asistente virtual de la instalación (propuesta para la ola 2)

Estado: **no existe**. Este documento describe qué hay hoy, qué se propone construir y qué se podrá afirmar cuando exista y esté medido. Nada de lo de las secciones 2 a 4 está implementado.

Idea en una línea (lenguaje para el cliente): *le preguntas en tus palabras, busca en tus datos y responde con la fuente.*

## 1. Qué hace hoy, comprobado

- **No hay asistente conversacional.** No existe código que reciba una pregunta y la conteste.
- **Telegram solo envía alertas con plantilla fija** (`services/alert-orchestrator/app/notifiers/telegram.py`): severidad, descripción, cámara, regla y hora. Usa `sendMessage`; el sistema no lee lo que escribe la persona en el chat.
- El panel consulta datos con pantallas y filtros fijos (alertas, eventos, reglas, informes). `GET /api/events` solo admite `limit` (hay un TODO en el código) y `GET /api/alerts` solo filtra por estado: no hay filtro por cámara, tipo ni fechas.
- Hay un clasificador de amenaza 0/1/2 de Frigate con un modelo local (llava), configurado en las 4 configs. **No está probado** con cámaras reales ni medido: no se afirma su calidad.

Por eso no se debe decir «asistente integrado», «chatea con tus cámaras» ni «el bot responde». Tampoco usar «piensa» o «entiende» como afirmación técnica.

## 2. Qué datos del usuario consultaría y cómo se aislaría (diseño propuesto)

**Una instalación por cliente** (no hay multi-cliente en la misma base). El aislamiento entre clientes lo da la arquitectura: el asistente de una instalación solo puede leer la base y la API de esa instalación.

Dentro de la instalación:

- **Herramientas de solo lectura sobre la API propia**, llamadas con el **token (JWT) de la persona que pregunta**. Así valen los roles existentes (admin, operador, observador): el asistente no ve nada que esa persona no vea en el panel.
- Herramientas previstas: buscar alertas y eventos (por fecha, cámara, regla, severidad), leer el detalle de una alerta, listar reglas y su configuración, leer los informes de aforo/colas/falsas alertas, consultar la bitácora de auditoría (solo administrador).
- **Sin herramientas biométricas:** no consulta lista de rostros, no busca personas por nombre ni por cara, no lee placas reconocidas ni transcripciones de audio. Los eventos que traigan esos campos se entregan sin ellos.
- Toda respuesta cita su fuente (identificador de alerta/evento y hora) para que la persona pueda abrirla en el panel.
- Cada pregunta y las herramientas que usó quedan en la bitácora de auditoría.
- El texto de la pregunta y los datos consultados van a un modelo de lenguaje. **Decisión pendiente (Juan): modelo local (Ollama, ya está en el stack) o servicio externo.** Con servicio externo, datos del cliente salen de su sitio, y debe quedar en el contrato y el aviso de privacidad.

## 3. Qué NO hace (compromisos de diseño)

- **No actúa sin confirmación.** En la primera versión no ejecuta nada: no reconoce alertas, no las cierra, no cambia reglas, no activa sirenas. Más adelante, cualquier acción se propone y la persona la confirma con un botón en el panel.
- **No inventa:** si no encuentra datos, lo dice; no completa con suposiciones.
- **No sustituye** a un operador ni a una central de monitoreo.
- **Calidad medida antes de afirmarla:** se arma un conjunto de preguntas con respuesta conocida sobre datos de prueba y se mide cuántas contesta bien y con la fuente correcta. Hasta tener ese número no se publica ninguna cifra de aciertos.

## 4. Cinco conversaciones de ejemplo (datos ficticios, ilustran el diseño)

> Ninguna ocurrió en una instalación real. Las cámaras, horas e identificadores son inventados.

**1. Resumen del turno**
- Persona: ¿Qué pasó anoche?
- Asistente: Entre las 8:00 p. m. y las 6:00 a. m. hubo 7 alertas: 4 de movimiento en «Bodega» (todas entre 2:10 y 2:40 a. m.), 2 de puerta abierta en «Entrada trasera» y 1 de manipulación de cámara en «Patio». Fuentes: alertas A-1041 a A-1047.

**2. Por qué suena tanto una regla**
- Persona: ¿Por qué me avisan tanto de «merodeo» en el estacionamiento?
- Asistente: La regla «merodeo» disparó 23 veces en 7 días. De las 9 que alguien revisó, 7 se marcaron como falsas. Cámara con más disparos: «Estacionamiento norte». El informe de falsas alertas sugiere subir el umbral de confianza a 0.81. Esa regla se cambia en `rules.yml`; yo no la modifico. Fuente: informe de falsas alertas, últimos 7 días.

**3. Una alerta concreta**
- Persona: Muéstrame la alerta de las 2:15 en bodega.
- Asistente: Alerta A-1043, 2:14 a. m., cámara «Bodega», regla «movimiento fuera de horario», severidad media, sin reconocer. Puedes abrirla aquí: /alertas/A-1043. ¿Quieres que te la deje lista para marcarla como reconocida? (Necesitas confirmarlo tú.)

**4. Pregunta que no se contesta (biometría)**
- Persona: ¿Quién entró por la puerta principal esta mañana?
- Asistente: No consulto rostros ni nombres de personas. Sí puedo decirte cuántas personas pasaron por la zona «Entrada» entre las 7:00 y las 9:00 a. m.: 41, con pico a las 8:00. Fuente: informe de aforo por hora.

**5. Sin datos**
- Persona: ¿Cuántas veces se activó la alarma en «Taller» el mes pasado?
- Asistente: No encontré cámaras ni eventos llamados «Taller». Las zonas que existen son: Bodega, Entrada, Entrada trasera, Patio, Estacionamiento norte. ¿Te refieres a alguna de ellas?

## 5. Frases que se podrían afirmar

**Hoy (verificable):**
- «Hoy el sistema envía las alertas a Telegram con un mensaje fijo; no responde preguntas.»
- «El aislamiento entre clientes es de instalación: cada cliente tiene su propia base de datos y su propio panel.»

**Cuando exista, esté probado y medido (no antes):**
- «Le preguntas en tus palabras, busca en tus datos y responde con la fuente.»
- «Solo lee lo que tu usuario ya puede ver en el panel.»
- «No hace nada en tu sistema sin que tú lo confirmes.»
- «No consulta rostros ni placas.»

**No decir:** «asistente integrado», «chatea con tus cámaras», «el bot responde», «entiende tus cámaras», cualquier cifra de aciertos sin la medición de la sección 3.

## 6. Qué falta para construirlo (ola 2)

1. Filtros por cámara, tipo y rango de fechas en `GET /api/events` y en `GET /api/alerts` (hoy las alertas solo filtran por estado y los eventos solo tienen `limit`).
2. Elegir modelo (local o externo) y registrarlo en el aviso de privacidad.
3. Capa de herramientas de solo lectura con el JWT de quien pregunta, y registro en auditoría.
4. Conjunto de preguntas de prueba con respuesta conocida y medición de calidad.
5. Canal: primero el panel; Telegram como entrada solo si se resuelve recibir mensajes (hoy solo envía).
