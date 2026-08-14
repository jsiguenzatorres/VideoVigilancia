#!/bin/sh
# Sincroniza /media/frigate/recordings (grabación continua completa) a
# Google Drive cada GDRIVE_SYNC_INTERVAL_SECONDS. Usa el mismo service
# account que gdrive-backup (misma cuenta, distinta carpeta destino:
# <root>/continuo/ vs <root>/<camera>/<fecha>/ que usa gdrive-backup para
# clips de alertas).
set -eu

INTERVAL="${GDRIVE_SYNC_INTERVAL_SECONDS:-900}"
SRC="/media/frigate/recordings"
DEST="gdrive:${GDRIVE_ROOT_FOLDER_NAME:-Videovigilancia}/continuo"

if [ ! -f "$RCLONE_CONFIG_GDRIVE_SERVICE_ACCOUNT_FILE" ]; then
  echo "ERROR: no se encontró el archivo de credenciales en $RCLONE_CONFIG_GDRIVE_SERVICE_ACCOUNT_FILE"
  echo "Coloca tu gdrive-service-account.json en services/gdrive-backup/secrets/ (ver README)."
  exit 1
fi

echo "gdrive-continuous-sync: sincronizando $SRC -> $DEST cada ${INTERVAL}s"

while true; do
  if [ -d "$SRC" ]; then
    rclone sync "$SRC" "$DEST" \
      --fast-list \
      --transfers 4 \
      --checkers 8 \
      --log-level INFO \
      || echo "rclone sync falló en este ciclo, se reintenta en ${INTERVAL}s"
  else
    echo "Aún no existe $SRC (¿Frigate ya arrancó y tiene continuous.days > 0 en su config?)"
  fi
  sleep "$INTERVAL"
done
