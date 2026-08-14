# api-backend

Scaffold mínimo de FastAPI: `/health`, login JWT (`/api/auth/login`), y listados de solo lectura (`/api/cameras`, `/api/events`, `/api/plates/watchlist`, `/api/users`) protegidos por rol (`app/security/rbac.py`).

## Primer arranque

1. Levanta `postgres` (ya corre `postgres/init/001_schema.sql` automáticamente, que crea los roles pero **ningún usuario**).
2. Crea el primer admin. El script no está empaquetado dentro del contenedor (vive en `scripts/` en la raíz del repo), así que se corre desde tu máquina con las dependencias de `services/api-backend/requirements.txt` instaladas y `DATABASE_URL` apuntando a `localhost:5432` (el puerto de Postgres ya está expuesto en `docker-compose.yml`):
   ```powershell
   pip install -r services/api-backend/requirements.txt
   $env:DATABASE_URL = "postgresql+psycopg://vigilancia:<tu-password>@localhost:5432/vigilancia"
   python scripts/seed_admin_user.py --username admin --email admin@tuempresa.com
   ```
3. Login:
   ```powershell
   curl -X POST http://localhost:8000/api/auth/login -H "Content-Type: application/json" -d '{"username":"admin","password":"..."}'
   ```

## Pendiente / siguiente iteración

Marcado explícitamente con `# TODO` en cada router (`app/routers/*.py`): CRUD completo de cámaras/usuarios/placas, paginación real, filtros de eventos, y un endpoint de websocket que reenvíe `vigilancia/alert-orchestrator/alerts` en vivo al frontend en vez de que este haga polling. También falta poblar `events.camera_id` (ver README de `alert-orchestrator`).
