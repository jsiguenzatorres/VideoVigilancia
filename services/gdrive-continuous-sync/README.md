# gdrive-continuous-sync

Respalda a Google Drive la **grabación continua completa** (`/media/frigate/recordings`), no solo los clips de alertas — eso lo sigue haciendo `gdrive-backup` por separado (ver su README). Ambos servicios corren en paralelo y comparten las mismas credenciales (`services/gdrive-backup/secrets/gdrive-service-account.json`).

## Cómo funciona

Un loop simple (`entrypoint.sh`) corre `rclone sync` cada `GDRIVE_SYNC_INTERVAL_SECONDS` (por defecto 900s = 15 min), subiendo lo nuevo desde la última pasada a `<GDRIVE_ROOT_FOLDER_NAME>/continuo/` en Drive. No requiere `rclone config` interactivo: las credenciales se pasan por variables de entorno (`RCLONE_CONFIG_GDRIVE_*`, ver `docker-compose.yml`).

## Requisitos y costos — léelo antes de activar esto

Confirmado en el diseño original: respaldar TODO lo grabado (no solo eventos) consume **mucho más almacenamiento y cuota de Google Drive** que el backup dirigido por alertas. Antes de dejarlo corriendo en producción:

1. **Habilita grabación continua en Frigate**: ya está activado en `frigate/config/config.*.yml` (`record.continuous.days: 3`). Ese valor es solo el colchón local antes de que rclone se lleve el material — súbelo o bájalo según tu espacio en disco.
2. **Calcula el volumen**: una cámara 1080p @ 15fps continua puede generar varios GB/día. Con varias cámaras, la cuenta gratuita de 15GB de Google se llena en horas. Necesitarás **Google Workspace** o un plan de Google One con más espacio.
3. **Ancho de banda de subida**: `rclone sync` sube todo lo nuevo cada ciclo; en conexiones residenciales esto puede saturar la subida si el intervalo es muy corto. Ajusta `GDRIVE_SYNC_INTERVAL_SECONDS` y considera `--bwlimit` en `entrypoint.sh` si hace falta.

## Verificar

```powershell
docker compose up -d gdrive-continuous-sync
docker compose logs -f gdrive-continuous-sync
```

Deberías ver una línea `sincronizando /media/frigate/recordings -> gdrive:.../continuo cada 900s` y, tras el primer ciclo, archivos apareciendo en esa carpeta de Drive.
