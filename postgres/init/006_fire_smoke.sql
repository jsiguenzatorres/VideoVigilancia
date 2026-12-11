-- Migración 006 — nueva fuente de eventos para fire-smoke-detector.
-- Idempotente. En una base que ya tiene datos, aplícala a mano:
--   docker compose exec -T postgres psql -U vigilancia -d vigilancia < postgres/init/006_fire_smoke.sql
-- y reinicia alert-orchestrator.

ALTER TYPE event_source ADD VALUE IF NOT EXISTS 'fire_smoke';
