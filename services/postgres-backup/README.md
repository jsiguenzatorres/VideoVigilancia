# postgres-backup

Antes de este servicio, **nada** en el stack respaldaba la base de datos
propia (`postgres/init/`) — `gdrive-backup` y `gdrive-continuous-sync` solo
respaldan el video de Frigate. Para una entidad municipal, perder el
historial de `events`/`alerts`/`incident_notes`/`authorized_fleet` sin poder
recuperarlo es un problema serio (auditoría, entrega de evidencia a
autoridades, continuidad operativa).

## Qué hace

Corre `pg_dump` cada `POSTGRES_BACKUP_INTERVAL_SECONDS` (86400s = diario por
defecto), comprime el resultado (`gzip`) y lo guarda en el volumen
`postgres_backups` con timestamp (`vigilancia_20260826_030000.sql.gz`).
Borra localmente los dumps más viejos que `POSTGRES_BACKUP_RETENTION_DAYS`
(14 días por defecto).

Si ya configuraste `services/gdrive-backup/secrets/gdrive-service-account.json`
(para `gdrive-backup`), este servicio reutiliza esas mismas credenciales
para sincronizar además los dumps a `<GDRIVE_ROOT_FOLDER_NAME>/postgres-backups/`
en Google Drive — mismo patrón que `gdrive-continuous-sync`. Si el archivo
de credenciales no existe todavía, el respaldo local sigue funcionando
igual; el sync a Drive simplemente se omite ese ciclo (revisa los logs del
contenedor si esperabas que subiera y no lo hizo).

## Restaurar un dump

```bash
docker compose cp postgres-backup:/backups/vigilancia_20260826_030000.sql.gz .
gunzip vigilancia_20260826_030000.sql.gz
docker compose exec -T postgres psql -U vigilancia -d vigilancia < vigilancia_20260826_030000.sql
```

## No verificado en esta sesión

No se pudo ejecutar `pg_dump` de verdad contra un Postgres real (el daemon
de Docker Desktop no estaba activo en la máquina donde se construyó esto —
ver `docs/seguridad.md`). El comando y las variables de entorno
(`PGPASSWORD`, `-h`/`-U`/`-d`) son el uso estándar y documentado de
`pg_dump`, pero antes de confiar en esto: `docker compose up -d postgres-backup`
y revisa `docker compose logs postgres-backup` — si algo fallara (credenciales,
red, permisos), debería quedar explícito ahí en el primer ciclo.
