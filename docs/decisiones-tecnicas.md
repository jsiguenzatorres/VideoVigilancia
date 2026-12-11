# Decisiones técnicas (ADR resumido)

Registro de decisiones de arquitectura y por qué se tomaron, basado en la investigación documentada en `docs/investigacion/`.

## 1. Frigate como núcleo NVR

**Decisión**: usar Frigate (imagen oficial `ghcr.io/blakeblackshear/frigate`, MIT) sin fork, en vez de ZoneMinder, Shinobi o Kerberos Agent.

**Por qué**: es el único evaluado con detección de objetos por IA local nativa, y desde la v0.16 (ago-2025) trae LPR y reconocimiento facial nativos y gratuitos. ZoneMinder carece de IA moderna; Shinobi tiene términos de licencia sin resolver para uso comercial (ver investigación); Kerberos Agent no tiene IA propia.

**Trade-off aceptado**: Frigate desaconseja oficialmente CPU-only en producción y cámaras WiFi por fiabilidad — el usuario debe planear hardware de aceleración y, si puede, cableado.

## 2. Se descarta Double Take + CompreFace

**Decisión**: no integrar Double Take/CompreFace para reconocimiento facial; usar solo `face_recognition` nativo de Frigate.

**Por qué**: Frigate documenta explícitamente que combinar su reconocimiento facial nativo con Double Take genera conflicto en el campo `sub_label`. Sumar un servicio adicional sin necesidad real añade complejidad operativa (un contenedor más, otro modelo que mantener) a cambio de una madurez marginal, dado que el nativo ya es gratis y suficiente para el caso de uso.

**Cuándo reconsiderar**: si en producción la precisión del reconocimiento facial nativo resulta insuficiente (hay reportes comunitarios no oficiales de mejor calidad de snapshot con Double Take), se puede reintroducir desactivando `face_recognition` nativo primero.

## 3. Detección de armas como microservicio separado, no como clase custom en Frigate

**Decisión**: `weapon-detector` corre fuera de Frigate, leyendo el stream restreameado por go2rtc.

**Por qué**: Frigate solo ejecuta un modelo de detección de objetos a la vez (confirmado en código y en el issue oficial abierto `blakeblackshear/frigate#19720`, "Support for Multiple ONNX Models in Detection Pipeline", sin fecha de resolución). Entrenar un modelo custom con clases "gun"/"knife" reemplazaría la detección de person/car salvo que se combine en un único dataset — no es viable a corto plazo. Un microservicio externo evita ese trade-off a costa de duplicar la decodificación del stream de video.

**Riesgo aceptado**: ni OpenThreatDetection ni Weapons-and-Knives-Detector-YOLOv8 (los proyectos de referencia investigados) tienen auditorías de precisión independientes ni actividad reciente — se usan solo como punto de partida arquitectónico, no como modelo final de producción. El usuario deberá evaluar/reentrenar con su propio dataset antes de confiar en alertas críticas basadas en esto.

## 4. Backup a Google Drive: dos mecanismos en paralelo (eventos + grabación completa)

**Decisión (actualizada)**: se mantienen **dos servicios separados y complementarios**, no uno solo:

- `gdrive-backup`: sube solo clips vinculados a alertas (`GDRIVE_BACKUP_MIN_SEVERITY`), vía API de Google Drive con una service account, disparado por MQTT en cuanto llega una alerta. Usa `/media/frigate/exports`, que Frigate no purga automáticamente por retención.
- `gdrive-continuous-sync`: sube la grabación continua completa (`/media/frigate/recordings`) con `rclone sync` corriendo en loop cada `GDRIVE_SYNC_INTERVAL_SECONDS`. Requiere `record.continuous.days > 0` en la config de Frigate (habilitado por defecto, 3 días de colchón local).

**Por qué el cambio**: la decisión original (solo eventos) priorizaba controlar cuota de Drive por defecto, ya que la investigación no encontró ningún patrón oficial ni comunitario consolidado para backup masivo. Tras confirmarlo explícitamente, el usuario pidió también el respaldo del video completo, no solo lo relacionado a alertas — se añade `gdrive-continuous-sync` en vez de modificar `gdrive-backup`, manteniendo la separación de responsabilidades (un servicio dirigido por eventos con registro en Postgres, otro de sincronización masiva sin esa granularidad).

**Trade-off aceptado y ahora explícito para el usuario** (ver `services/gdrive-continuous-sync/README.md`): esto consume mucho más almacenamiento y cuota de Drive que el enfoque solo-eventos — probablemente requiere Google Workspace/Google One con más espacio que la cuenta gratuita de 15GB, y puede saturar el ancho de banda de subida si el intervalo de sync es muy corto.

## 5. Stack propio: Python + FastAPI

**Decisión**: todos los microservicios propios (`alert-orchestrator`, `weapon-detector`, `gdrive-backup`, `audio-risk`, `api-backend`) están en Python.

**Por qué**: mismo lenguaje que Frigate y que las librerías de IA relevantes (ultralytics/YOLO, onnxruntime, whisper), permite reutilizar directamente el conocimiento de los repos de referencia investigados sin puente entre lenguajes.

## 6. Base de datos propia (Postgres) en paralelo a la de Frigate (SQLite)

**Decisión**: Frigate mantiene su propio `frigate.db` (SQLite) para sus datos internos; el sistema propio tiene su propio Postgres para eventos unificados, usuarios/roles, listas de vigilancia y logs de backup/notificación.

**Por qué**: Frigate no expone gestión de usuarios/roles ni un modelo de datos pensado para combinarse con fuentes externas (armas, audio). Espejar/enriquecer los eventos relevantes de Frigate hacia una base propia (vía MQTT, tabla `events`) permite construir el dashboard con RBAC sin tocar el SQLite interno de Frigate.

## 7. Entrenamiento de weapon-detector: YOLOX (Apache-2.0), no Ultralytics YOLOv8 (AGPL-3.0)

**Decisión**: el pipeline de entrenamiento propio (`scripts/weapon_model/`) usa [YOLOX](https://github.com/Megvii-BaseDetection/YOLOX) (Megvii-BaseDetection, Apache-2.0) como motor por defecto, en vez del `ultralytics` (YOLOv8) que sugería la versión original de este scaffold. `app/inference.py` mantiene soporte para el formato de salida `yolov8` por retrocompatibilidad, pero ya no es la ruta recomendada.

**Por qué (esto es una funcionalidad de pago identificada, no una limitación técnica)**: Ultralytics licencia YOLOv8 bajo AGPL-3.0. Su propia página de licenciamiento (`ultralytics.com/license`) declara explícitamente que usar YOLO "solo internamente o para I+D" o desplegarlo "vía SaaS, API u otro sistema privado" **requiere igualmente** abrir todo el proyecto bajo AGPL-3.0, o pagar una Ultralytics Enterprise License — no es una obligación que se active solo al distribuir o vender el software. Como `Videovigilancia` corre como servicio de red interno (API + dashboard) y no se planea abrir todo el repo bajo AGPL-3.0, entrenar/exportar con `ultralytics` (`yolo train`, `yolo export`) forzaría a pagar esa licencia Enterprise para cumplir de forma segura.

YOLOX es una alternativa arquitectónicamente equivalente (YOLO anchor-free, exporta a ONNX igual, corre igual de bien en CPU en su variante nano) totalmente Apache-2.0 — código y pesos pre-entrenados libres para uso comercial o privado, sin licencia adicional ni cláusula de copyleft de red. Se verificó la licencia exacta contra el `LICENSE` del repo oficial y contra el comportamiento documentado de su exportador ONNX antes de adoptarlo.

**Qué se construyó en vez de "infringir" o pagar**: `scripts/weapon_model/pipeline.py` (descarga de dataset de Roboflow Universe en formato COCO, generación del experimento YOLOX-nano, y wrapper de las herramientas oficiales `tools/train.py`/`tools/export_onnx.py` de YOLOX — sin reimplementarlas), y en `services/weapon-detector/app/inference.py` un segundo modo de pre/postprocesamiento (`postprocess_yolox`, `decode_yolox_grids`) adaptado línea a línea del demo oficial ONNXRuntime de YOLOX (Apache-2.0, con atribución en el código), validado con un caso sintético en `scripts/weapon_model/selftest_yolox_postprocess.py`.

**Trade-off aceptado**: no se pudo ejecutar un entrenamiento real en la sesión donde se construyó este pipeline — requiere una cuenta gratuita de Roboflow (no se puede crear en nombre de otra persona) y varias horas de cómputo real, ninguna de las cuales se puede simular. Ver `scripts/weapon_model/README.md`.

## 8. Funciones para el piloto de terminal de transporte municipal

**Contexto**: el primer cliente piloto es una central de transporte urbano
municipal — instalación pública, varios operadores, escala mayor que el
caso "negocio/casa" original. Se agregaron 4 funciones específicas para ese
caso de uso, priorizadas por el usuario en este orden.

**Botón de pánico + bitácora de incidentes**: se reutilizó el pipeline de
reglas existente en vez de crear un camino de alertas paralelo — el botón
publica en `vigilancia/manual/panic` (MQTT) y de ahí en adelante es un
`UnifiedEvent` como cualquier otro (`source: manual`, cooldown de 10s para
absorber doble-clic accidental). La bitácora (`incident_notes`) y el
endpoint de exportación con hash SHA-256 de integridad se diseñaron
pensando en cadena de custodia para entrega a policía municipal — el hash
es sobre el JSON canónico (claves ordenadas) del informe en el momento de
exportarlo, no sobre el video (el clip/snapshot se referencia por URL, no
se empaqueta el binario — queda como extensión futura si hace falta).

**Control de flota por andén**: se decidió NO crear un servicio nuevo — es
una regla más sobre el LPR nativo de Frigate que ya corre, con una tabla
(`authorized_fleet`) y una función de contexto (`rules/fleet.py`) simétrica
a la que ya existía para `watchlist_plates`, solo con la lógica invertida.
Efecto colateral positivo: para poder resolver `camera_id` por cámara en
esta regla, se corrigió un bug preexistente — `events.camera_id` nunca se
poblaba (`get_or_create_camera_id` en `db.py`), así que además de tener
esta función nueva, la tabla `cameras` ahora se puebla orgánicamente según
llegan eventos, y el histórico de eventos/placas/rostros queda ligado
correctamente a la cámara donde ocurrió.

**Aforo por zona**: se decidió consumir directamente los topics MQTT
nativos de Frigate (`frigate/<zona>/<objeto>/active`, documentados para uso
con Home Assistant) en vez de reimplementar conteo de objetos — Frigate ya
lo hace. `occupancy-monitor` es un servicio nuevo pero deliberadamente
mínimo (sin modelo propio, sin tracking propio).

**Detección de objetos abandonados**: es la única de las 4 que sí requirió
un microservicio con modelo de IA nuevo. Decisiones clave:
- **Sin dataset ni entrenamiento propio**: "backpack"/"handbag"/"suitcase"
  ya son clases del dataset COCO estándar — se usa un checkpoint YOLOX
  pre-entrenado tal cual (`scripts/export_stock_coco_model.py`), no uno
  custom. Los índices exactos de esas 3 clases (24/26/28) se verificaron
  contra `yolox.data.datasets.coco_classes.COCO_CLASSES` del repo oficial,
  no se asumieron de memoria.
- **Tracking por centroide, no ByteTrack/DeepSORT**: un bulto abandonado
  por definición casi no se mueve entre frames — un tracker sofisticado
  pensado para objetos en movimiento rápido (personas, vehículos) sería
  complejidad sin beneficio real para este caso. Si en producción esto da
  falsos positivos por oclusiones frecuentes, la primera palanca es subir
  `track_timeout_seconds`, no cambiar de tracker.
- **Reutiliza el pre/postprocesamiento YOLOX de weapon-detector** (mismo
  origen: demo oficial Apache-2.0), duplicado en vez de compartido vía
  `vigilancia_common` — se priorizó no tocar código ya validado de
  `weapon-detector` sobre eliminar la duplicación; ver comentario en
  `services/abandoned-object-detector/app/inference.py`.

**Por qué `occupancy-monitor` y `abandoned-object-detector` están detrás de
Compose profiles** (`--profile occupancy` / `--profile abandoned-object`):
ambos se niegan a arrancar sin configuración explícita (zonas / cámaras +
modelo) — sin un profile, `docker compose up -d` los incluiría por defecto
y entrarían en un loop de reinicio (`restart: unless-stopped`) para
cualquier instalación que no los haya configurado todavía. `weapon-detector`
tiene el mismo problema (falla sin modelo) pero no se le agregó un profile
porque ya era un servicio "core" del compose original antes de esta sesión
— cambiarle el comportamiento por defecto a instalaciones que ya lo esperan
ahí es más riesgoso que el ruido de un loop de reinicio ya documentado.

## 9. Hardware de aceleración: no asumido, configurable por variante

**Decisión**: `FRIGATE_CONFIG_VARIANT` (`cpu`/`openvino`/`tensorrt`/`coral`) selecciona qué `config.<variante>.yml` y qué overlay de `docker-compose.accel.<variante>.yml` se usan.

**Por qué**: no se pudo confirmar con el usuario qué hardware tiene disponible. En vez de asumir uno y bloquear el arranque en otro hardware, se deja explícitamente configurable, documentando que CPU-only no es apto para producción según la propia documentación de Frigate.

## 10. Alertas activables por tipo de organización + bitácora encadenada

- **`rules.yml` sigue siendo la fuente del catálogo; Postgres guarda solo el estado.** El
  orquestador sincroniza el catálogo a `alert_rules` al arrancar y `api-backend` nunca lee el
  YAML: así ambos servicios comparten la base (que ya compartían) y no un archivo montado en dos
  contenedores.
- **Desactivar = callar, no degradar.** Si una regla desactivada "dejara pasar" el evento a la
  siguiente, apagar "amenaza crítica" produciría alertas "sospechosas" del mismo evento.
- **Sin perfil elegido, todo activo**: una instalación existente no cambia de comportamiento
  al actualizar. El piloto de transporte tiene sugeridas las 12 alertas.
- **Aplicar un perfil pisa los ajustes individuales previos** (lo dice la vista previa y queda
  en la bitácora con la lista exacta de activadas/desactivadas), en vez de mezclar estados.
- **Auditoría con HMAC encadenado + triggers**, no solo triggers: quien tenga acceso a la base
  pero no a la clave no puede rehacer la cadena. Límites (borrado de la cola, root con la clave)
  en `docs/seguridad.md` §8.
- No se construyó un editor de reglas desde cero: el usuario elige entre las alertas ya creadas.
- **El horario de operación es dato del cliente, no de `rules.yml`**: se edita en el dashboard (auditado)
  y la regla lo referencia por el nombre reservado `operating_hours`. Sin horario configurado la
  regla no dispara; una cámara de 24 h se excluye con una casilla por cámara. Los cambios en cámaras
  también se auditan, porque apagar un flag de una cámara es suprimir alertas.
- **El orquestador lee ese estado con consultas aisladas y caché de ~10 s**, fuera de sus modelos ORM:
  si falta una migración, esa lectura falla sola y sigue alertando en vez de romper todos los eventos.

## 11. Sabotaje de cámara con visión clásica, no con un modelo de IA

- Tapada, desenfocada y movida son cambios **globales de la imagen** (contraste, nitidez, bordes),
  no objetos que detectar: OpenCV lo resuelve sin GPU, sin dataset, sin licencias de terceros y de
  forma determinista y probable con imágenes sintéticas y tiempo simulado.
- **Una regla por tipo** (`camera_covered/moved/defocused/no_signal`) en vez de una genérica: la
  notificación muestra la descripción de la regla, y así se puede apagar solo "sin señal" en un sitio
  con red inestable sin perder el resto.
- **Los umbrales de fábrica no están calibrados con cámaras reales.** Por eso existe un modo en seco
  (`TAMPER_DRY_RUN`) y el README exige 2–3 días de calibración por sitio antes de confiar en él.
- `no_signal` mide staleness del último fotograma en un hilo aparte: `cap.read()` sobre un RTSP
  caído puede bloquearse minutos y un bucle de una sola hebra nunca se enteraría.

## 12. Fuego y humo: YOLOX sobre D-Fire (CC0), confirmado en el tiempo

- **Mismo camino que las armas**: YOLOX-nano (Apache-2.0) afinado sobre D-Fire (dominio público, CC0). Los
  modelos ya entrenados que enlazan sus autores no se usan: no declaran licencia. El pipeline de
  entrenamiento se **parametrizó por perfil** (`weapons` sigue siendo el defecto) en vez de duplicarse, y
  ganó `import-yolo` porque D-Fire se descarga a mano (OneDrive) en formato YOLO, no por API.
- **Las clases se indican a mano** (`--classes smoke,fire`): un `.txt` de YOLO solo trae el índice. El orden
  de D-Fire (0 = humo, 1 = fuego) sale de la config de sus propios autores, no de suposiciones.
- **Confirmación temporal, no alerta por fotograma**: los falsos positivos de fuego/humo (reflejos, vapor,
  atardeceres) son sueltos; N detecciones en una ventana filtran casi todos. Fuego 3 en 10 s, humo 5 en 30 s.
- **NMS por clase**: en un incendio real las cajas de humo y fuego se solapan mucho; una NMS entre clases
  descartaría una.
- **Defecto encontrado y corregido en `weapon-detector` y `abandoned-object-detector`**: pasaban a
  `cv2.dnn.NMSBoxes` cajas `(x1, y1, x2, y2)` cuando espera `(x, y, ancho, alto)`, y dos objetos distintos
  y cercanos (dos armas, dos maletas) se fusionaban en uno. Ahora hay pruebas de regresión en ambos.
- **No es un sistema de seguridad contra incendios certificado**: es un aviso temprano por cámara que
  complementa (no reemplaza) detectores de humo, alarma y extintores; así se dice en la regla y en los README.

## 13. Colas y tiempos de espera sobre los eventos de Frigate, sin tracker propio

- **Frigate ya rastrea a cada persona** (id estable, zonas actuales en `frigate/events`): una espera es "desde que
  aparece en la zona de cola hasta que sale de ella o termina su evento". No se construyó otro tracker ni se usa un
  modelo. Se extendió `occupancy-monitor` en vez de crear un servicio nuevo: ya consume Frigate por MQTT y escribe en
  Postgres, y el profile `occupancy` ya existe.
- **La zona de Frigate con `loitering_time` es parte del diseño**, no un detalle: sin ella, quien solo pasa por delante
  de la caja cuenta como cola. Esos segundos previos no se ven, por eso `QUEUE_LOITERING_OFFSET_SECONDS`.
- **No se descarta a nadie por "llevar rato sin actualizarse"**: Frigate publica solo cuando algo cambia y una persona
  quieta en la fila casi no emite mensajes. Los `end` perdidos se limpian cuando el conteo de la zona baja a 0 y con un
  tope de 3 h.
- **Alerta de largo sostenida (30 s), de espera inmediata**: un pico de gente que pasa no es una cola; una persona que
  lleva 10 min sí lo es aunque la fila sea corta.
- **Corrección al aforo existente**: leía `frigate/<zona>/<objeto>/active` (objetos en movimiento según Frigate) y
  subcontaba a la gente quieta. Ahora el defecto es el conteo total (`OCCUPANCY_COUNT_TOPIC=all`), con `active`
  como opción. Frigate no lo dice con todas las letras: hay que verificarlo con un Frigate real.

## 14. Rostro cubierto: detector YOLOX con clases que alertan por política, no clasificación de Frigate

- **Camino elegido**: YOLOX-nano afinado sobre un dataset abierto de Roboflow (CC BY 4.0), mismo pipeline y patrón
  de servicio que armas y fuego/humo (perfil `facecover`). **No hay reconocimiento facial**: solo se detecta que el
  rostro está cubierto, sin identificar ni comparar a nadie (mucho menos sensible que `face_recognition`).
- **Se descartó la clasificación de objetos de Frigate como camino principal**: existe en la 0.18 (estamos en la
  0.17.2), como `sub_label` choca con el reconocimiento facial (un objeto solo puede tener uno) y su publicación
  como atributo en `frigate/events` no está verificada. Sigue siendo una alternativa razonable: entrena en la UI con
  imágenes del propio sitio, sin GPU.
- **Qué clases alertan es política del cliente, no algo técnico**: por defecto solo las que ocultan el rostro por
  completo (pasamontañas, casco integral); mascarilla (salud), gorra y gafas quedan fuera. Un casco de moto en un
  cajero se trata de forma distinta según el banco. Por eso la regla no se sugiere para transporte (ruido de cascos)
  y por eso el aviso dice "verifica en vivo, no implica delito".
- **Sin nombres de clase escritos a mano ni orden por defecto**: no se pudo abrir la página del dataset (403), así
  que las clases salen de lo que imprime el paso de descarga y el servicio se niega a arrancar si faltan o si una
  clase de alerta no existe en el modelo.
- **Las clases que alertan cuentan juntas** en la confirmación: para "rostro cubierto" da igual que el modelo alterne
  entre `balaclava` y casco de un fotograma a otro.
- Snapshots con retención de 14 días (muestran personas).

## 15. Peleas: heurística sobre las cajas de persona + corroboración, no un clasificador de video

- **No hay un camino limpio para un clasificador entrenado.** Los datasets de violencia públicos prohíben el uso
  comercial (RWF-2000) o no lo aclaran; los repos de "fight detection" usan YOLOv8 (AGPL). Y **no hay modelos de
  pose con licencia limpia publicados**: todas las variantes de RTMPose se entrenaron con datasets de uso no
  comercial (body7 incluye AI Challenger y PoseTrack; también "aic-coco" y "humanart"), y ViTPose parte de un
  preentrenamiento en ImageNet. Quedan documentados como mejora futura *si* una revisión legal los aprueba.
- **Se probó flujo óptico y se descartó con datos**: a ~8 fps un golpe salta decenas de píxeles entre fotogramas y
  Farneback no lo sigue (una pelea sintética medía lo mismo que caminar); compensar el desplazamiento con correlación
  de fase tampoco discriminó (el fondo domina la estimación).
- **Lo que sí funciona con piezas limpias: la dinámica de las cajas** del YOLOX-COCO que ya usa el proyecto. El
  detector ubica a cada persona en cada fotograma, así que los saltos grandes se miden. Se mide contra la observación
  de hace 0,5 s (no contra el fotograma anterior): fotograma a fotograma, un temblor del detector del 4 % de la altura
  ya igualaba a una pelea; a 0,5 s el margen es amplio (pelea sintética ≈ 0,8 alturas/s; abrazo, banca, conversación y
  caminar 0,12–0,45 incluso con 6 % de temblor). Caminar juntos y perseguirse se descartan porque el par se desplaza.
- **Límites fijados en pruebas, no escondidos**: bailar en pareja en el lugar SÍ alerta, una pelea "suave" NO. Nada se
  probó con video real: los umbrales salen de secuencias sintéticas y el servicio arranca en modo en seco por defecto.
- **Corroboración en el motor de reglas (`recent_event`)**: un grito (Frigate `scream`/`yell` o audio-risk) en la misma
  cámara en el último minuto sube la pelea a severidad alta, y una persona en el suelo tras una pelea también. Es genérico
  (sirve para cualquier combinación de eventos) y le da al cliente una palanca contra el ruido: apagar la regla simple y
  quedarse solo con las peleas corroboradas.
- **Segunda opinión gratuita**: el prompt de GenAI de Frigate (que ya clasifica las revisiones) incluye ahora agresiones
  y peleas como indicadores de nivel 1 y 2.
- **"Alguien rodeado por un grupo" no es una alerta aparte**: en un recreo o una fila, un corro de gente es lo normal y
  daría avisos constantes; el evento de pelea informa cuántas personas hay junto al par.
- **Coacción en cajero**: solo "dos personas juntas frente al cajero más de 30 s", como pedido de verificación humana,
  nunca como acusación; y solo en las cámaras de cajero que se configuren.
- **Error latente corregido**: `abandoned-object-detector` asumía entrada de 640 px, pero el script de exportación
  ofrece nano/tiny (416); ahora ambos servicios leen el tamaño del propio modelo.

## 16. Alarmas físicas: Zigbee2MQTT + un puente propio, sin reinventar el protocolo

- **Zigbee2MQTT en vez de hablar Zigbee.** Ya publica todo en MQTT (el bus del proyecto), soporta miles de dispositivos
  y los mantiene la comunidad. El puente propio solo traduce sus mensajes a los eventos del sistema; no toca radio.
- **El pánico físico reutiliza el camino del pánico del dashboard** (`vigilancia/manual/panic` → regla bloqueada
  `panic_button`), en vez de una regla nueva: hereda que no se pueda desactivar, la severidad crítica y las
  notificaciones, y no hay dos caminos que mantener.
- **Un mensaje retenido nunca dispara una alarma.** El broker entrega al reconectar la última foto de cada tópico; un
  pánico o una puerta abierta "de ayer" sería una falsa alarma. La primera lectura de una puerta es solo línea base.
- **Un toque suelto no cuenta como pánico** (`single` fuera de las acciones por defecto): es demasiado fácil de activar
  por accidente. Se puede añadir por dispositivo.
- **Configuración estricta que se niega a arrancar.** Un botón de pánico mal descrito (tipo o clave con error) que
  falla en silencio se descubre en la emergencia; el servicio termina con un error claro y el vigilante de servicios
  avisa. Ya lo justificó una prueba: YAML 1.1 lee las claves `on:`/`off:` como booleanos y una sirena descrita así
  jamás habría sonado; por eso las claves son `turn_on`/`turn_off` y escribir `on:` da un error que lo explica.
- **La sirena solo suena con fuego por defecto.** Con un arma o un robo una sirena avisa al agresor y puede escalar la
  violencia; esos casos van en silencio al móvil y a la central. Ampliar la política es una decisión del cliente.
- **El evento físico usa el nombre del dispositivo como "cámara"** para que el enfriamiento (por regla y "cámara") sea
  por puerta/sensor: dos puertas frente a la misma cámara no se tapan entre sí. La cámara asociada viaja en el payload.
- **Límites que se dicen en voz alta**: no es alarma certificada, depende de la PC, los sensores de batería tardan hasta
  25 h en darse por caídos (valor por defecto de Zigbee2MQTT) y el JSON de la sirena cambia según el modelo. Los
  formatos salen de la documentación, no de hardware real. En Windows, Docker Desktop no pasa USB: hace falta un
  coordinador de red o una Raspberry Pi.
- Se añade el valor `physical` al enum `event_source` (migración 010, idempotente).

