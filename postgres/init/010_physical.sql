-- Migración 010 — nueva fuente de eventos para zigbee-bridge (sensores y alarmas físicas).
-- Idempotente. En una base que ya tiene datos, aplícala a mano:
--   docker compose exec -T postgres psql -U vigilancia -d vigilancia < postgres/init/010_physical.sql
-- y reinicia alert-orchestrator.

ALTER TYPE event_source ADD VALUE IF NOT EXISTS 'physical';
