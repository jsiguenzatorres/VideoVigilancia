-- Migración 005 — nueva fuente de eventos para camera-tamper-detector.
-- Idempotente. En una base que ya tiene datos, aplícala a mano:
--   docker compose exec -T postgres psql -U vigilancia -d vigilancia < postgres/init/005_camera_tamper.sql
-- y reinicia alert-orchestrator.

ALTER TYPE event_source ADD VALUE IF NOT EXISTS 'camera_tamper';
