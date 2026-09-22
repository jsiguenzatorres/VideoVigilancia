#!/bin/sh
# Respaldo periódico de la base de datos propia (eventos, alertas, usuarios,
# watchlist, flota, bitácora de incidentes...) — esto es lo único en todo el
# stack que NO tenía ningún backup: gdrive-backup/gdrive-continuous-sync solo
# respaldan el video de Frigate, nunca el historial de esta base.
set -eu

INTERVAL="${POSTGRES_BACKUP_INTERVAL_SECONDS:-86400}"
RETENTION_DAYS="${POSTGRES_BACKUP_RETENTION_DAYS:-14}"
DEST_DIR="/backups"
GDRIVE_SECRET_FILE="/secrets/gdrive-service-account.json"

mkdir -p "$DEST_DIR"

echo "postgres-backup: respaldando cada ${INTERVAL}s, reteniendo ${RETENTION_DAYS} días localmente"

while true; do
  timestamp="$(date -u +%Y%m%d_%H%M%S)"
  dump_file="${DEST_DIR}/vigilancia_${timestamp}.sql.gz"

  if PGPASSWORD="$POSTGRES_PASSWORD" pg_dump -h postgres -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
      | gzip > "$dump_file"; then
    echo "postgres-backup: dump creado en $dump_file ($(du -h "$dump_file" | cut -f1))"
  else
    echo "postgres-backup: pg_dump falló en este ciclo, se reintenta en ${INTERVAL}s"
    rm -f "$dump_file"
  fi

  # Retención local: borra dumps más viejos que RETENTION_DAYS.
  find "$DEST_DIR" -name "vigilancia_*.sql.gz" -mtime "+${RETENTION_DAYS}" -delete

  # Respaldo fuera de sitio opcional: si ya configuraste credenciales de
  # Google Drive para gdrive-backup, se reutilizan aquí (mismo mecanismo que
  # gdrive-continuous-sync) para subir también los dumps de Postgres — esto
  # es lo que importa de verdad para una entidad municipal: el historial de
  # alertas/incidentes no debería vivir solo en el disco de un contenedor.
  if [ -f "$GDRIVE_SECRET_FILE" ]; then
    RCLONE_CONFIG_GDRIVE_TYPE=drive \
    RCLONE_CONFIG_GDRIVE_SERVICE_ACCOUNT_FILE="$GDRIVE_SECRET_FILE" \
    RCLONE_CONFIG_GDRIVE_SCOPE=drive \
    rclone sync "$DEST_DIR" "gdrive:${GDRIVE_ROOT_FOLDER_NAME:-Videovigilancia}/postgres-backups" \
      --fast-list --transfers 2 --checkers 4 --log-level INFO \
      || echo "postgres-backup: sync a Drive falló en este ciclo, se reintenta en ${INTERVAL}s"
  fi

  sleep "$INTERVAL"
done
