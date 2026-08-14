# gdrive-backup

Escucha `vigilancia/alert-orchestrator/alerts`, filtra por `GDRIVE_BACKUP_MIN_SEVERITY`, exporta el clip correspondiente vía la API de Frigate (`POST /api/export/...`) y lo sube a Google Drive con una service account. Registra cada intento en la tabla `backup_log`.

## Configurar credenciales de Google Drive

1. En [Google Cloud Console](https://console.cloud.google.com/), crea (o reusa) un proyecto y habilita **Google Drive API**.
2. Crea una **service account** (IAM & Admin → Service Accounts), genera una clave JSON.
3. Guarda ese archivo como `services/gdrive-backup/secrets/gdrive-service-account.json` (ya está en `.gitignore`, nunca lo subas a git).
4. Comparte la carpeta de Drive donde quieres el backup con el email de la service account (algo como `xxx@tu-proyecto.iam.gserviceaccount.com`), con permiso de Editor — o usa un **Shared Drive** si tu organización lo soporta, para evitar el límite de cuota de "Mi unidad" de la cuenta de servicio.

## Relación con gdrive-continuous-sync

Este servicio sube solo lo que dispara una alerta relevante (`GDRIVE_BACKUP_MIN_SEVERITY`, por defecto `high`), con registro detallado en Postgres (`backup_log`) por cada clip. Para el respaldo de la **grabación continua completa** (no solo eventos), hay un segundo servicio independiente: [`services/gdrive-continuous-sync`](../gdrive-continuous-sync/README.md), basado en rclone, que corre en paralelo a este. Ambos comparten las mismas credenciales (`services/gdrive-backup/secrets/gdrive-service-account.json`).

## Pendiente / siguiente iteración

- El polling del endpoint `GET /api/exports` de Frigate (`app/frigate_client.py`) no fue verificado contra una instancia real — confirma el shape de la respuesta antes de confiar en producción.
- `camera_id` en la tabla `events` no se está poblando todavía (requiere un registro/sync de cámaras, ver `services/api-backend`), así que los reportes por cámara en el dashboard deberán apoyarse en el campo `camera` de texto que sí viaja en cada alerta, no en el FK.
