# api-backend

API REST + WebSocket para el dashboard (`frontend/`). Auth JWT
(`/api/auth/login`, rate-limited a 10 intentos/min por IP), RBAC por rol
(`app/security/rbac.py`: admin/operator/viewer), y CRUD sobre:

- `/api/cameras` — lectura + creación/edición (admin/operator) + eliminación (admin).
- `/api/users` — lectura + CRUD completo, solo admin (crear, cambiar rol/activar-desactivar, restablecer contraseña, eliminar — con guardas para no auto-eliminarse ni auto-desactivarse).
- `/api/events` — lectura (eventos crudos de Frigate/detectores).
- `/api/alerts` — lectura + reconocer/resolver + bitácora de notas + exportar informe con hash SHA-256 de integridad.
- `/api/incidents/panic` — botón de pánico (publica a MQTT, lo consume `alert-orchestrator`).
- `/api/fleet` — CRUD de flota autorizada por andén/cámara (control de acceso vehicular).
- `/api/plates/watchlist` — lectura + agregar placas vigiladas.
- `/api/occupancy` — lectura del aforo por zona (poblado por `services/occupancy-monitor`).
- `/api/push/*` — Web Push (VAPID) — ver `docs/notificaciones-push.md`.
- `/api/site/profile` — tipo de organización (lectura: todos; aplicar sugerencias: solo admin, con motivo).
- `/api/alert-rules` — catálogo de alertas con su estado (lectura: todos; activar/desactivar: solo admin; las bloqueadas no se pueden desactivar; desactivar exige motivo).
- `/api/site/hours` (+ `/clear`) — horario de operación del sitio (lectura: todos; cambiar o quitar: solo admin, con motivo; validado con el mismo parser que usa el orquestador).
- `/api/audit-log` (+ `/verify`) — bitácora de cambios encadenada con HMAC, solo lectura y solo admin (`docs/seguridad.md` §8). Requiere `AUDIT_HMAC_KEY`.
- `/ws/events` — WebSocket que reenvía en vivo `vigilancia/alert-orchestrator/alerts` (autenticado con el mismo JWT, como query param).

## Primer arranque

1. Levanta `postgres` (ya corre `postgres/init/001_schema.sql` + `002_reinforcements.sql` automáticamente, que crean los roles pero **ningún usuario**).
2. Crea el primer admin. El script no está empaquetado dentro del contenedor (vive en `scripts/` en la raíz del repo), así que se corre desde tu máquina con las dependencias de `services/api-backend/requirements.txt` instaladas y `DATABASE_URL` apuntando a `localhost:5432` (el puerto de Postgres ya está expuesto en `docker-compose.yml`):
   ```powershell
   pip install -r services/api-backend/requirements.txt
   $env:DATABASE_URL = "postgresql+psycopg://vigilancia:<tu-password>@localhost:5432/vigilancia"
   python scripts/seed_admin_user.py --username admin --email admin@tuempresa.com
   ```
   Usuarios adicionales ya se pueden crear directamente desde el dashboard (página Usuarios, solo admin) — el script anterior solo hace falta para el primero.
3. Login:
   ```powershell
   curl -X POST http://localhost:8000/api/auth/login -H "Content-Type: application/json" -d '{"username":"admin","password":"..."}'
   ```

## Validado en esta sesión

El CRUD de cámaras y usuarios se probó contra una base de datos real (SQLite
en memoria con los mismos modelos ORM, `PRAGMA foreign_keys=ON` activado a
mano ya que SQLite no lo aplica por defecto) a través del `TestClient` de
FastAPI: creación, duplicados rechazados (409), edición parcial, borrado
bloqueado por integridad referencial (409), creación de usuario con validación
de contraseña, cambio de rol, y las guardas de "no puedes eliminar/desactivar
tu propia cuenta". No se probó contra Postgres real (sin el daemon de Docker
Desktop activo en la máquina donde se construyó esto).

## Pendiente / siguiente iteración

- Paginación real en `/api/events` y `/api/alerts` (hoy es solo `limit`, sin
  cursor) — no debería importar hasta que el volumen de datos reales lo
  justifique.
- Filtros adicionales en `/api/events` (por cámara, tipo, rango de fechas).
