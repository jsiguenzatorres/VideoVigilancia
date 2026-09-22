-- Migración 009 — nueva fuente de eventos para behavior-detector.
-- Idempotente. En una base que ya tiene datos, aplícala a mano:
--   docker compose exec -T postgres psql -U vigilancia -d vigilancia < postgres/init/009_behavior.sql
-- y reinicia alert-orchestrator.

ALTER TYPE event_source ADD VALUE IF NOT EXISTS 'behavior';
