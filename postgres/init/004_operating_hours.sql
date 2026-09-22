-- Migración 004 — horario de operación del sitio y cámaras de 24 h.
-- Requiere la 003. Idempotente. En una base que ya tiene datos, aplícala a mano:
--   docker compose exec -T postgres psql -U vigilancia -d vigilancia < postgres/init/004_operating_hours.sql
-- y reinicia alert-orchestrator y api-backend.

-- Horario de operación (JSON: {timezone, windows:[{days,start,end}], closed_dates:[...]}).
-- NULL = sin configurar: las reglas que lo usan (ej. presence_after_hours) no disparan.
ALTER TABLE site_profile ADD COLUMN IF NOT EXISTS operating_hours JSONB;

-- Marca las reglas del catálogo que dependen del horario (lo sincroniza alert-orchestrator).
ALTER TABLE alert_rules ADD COLUMN IF NOT EXISTS uses_operating_hours BOOLEAN NOT NULL DEFAULT FALSE;

-- FALSE en cámaras de 24 h (cajero, patio de buses): no alertan "fuera de horario".
ALTER TABLE cameras ADD COLUMN IF NOT EXISTS monitor_after_hours BOOLEAN NOT NULL DEFAULT TRUE;
