-- Migración 014 — distingue zonas (aforo/cola) de cámaras reales en `cameras`.
-- Las alertas de occupancy-monitor se guardan con el nombre de la zona como "cámara" (fila_caja, entrada_aforo);
-- is_zone las marca para que el panel no las liste como cámaras. Idempotente. Base con datos, aplicar a mano:
--   docker compose exec -T postgres psql -U vigilancia -d vigilancia < postgres/init/014_camera_is_zone.sql
-- y reiniciar alert-orchestrator y api-backend.
ALTER TABLE cameras ADD COLUMN IF NOT EXISTS is_zone BOOLEAN NOT NULL DEFAULT FALSE;

-- Zonas ya registradas: las que solo aparecen en eventos de occupancy-monitor.
UPDATE cameras SET is_zone = TRUE
WHERE id IN (SELECT DISTINCT camera_id FROM events WHERE source = 'occupancy_monitor' AND camera_id IS NOT NULL)
  AND id NOT IN (SELECT DISTINCT camera_id FROM events WHERE source <> 'occupancy_monitor' AND camera_id IS NOT NULL);
