-- Migración 008 — nueva fuente de eventos para face-cover-detector.
-- Idempotente. En una base que ya tiene datos, aplícala a mano:
--   docker compose exec -T postgres psql -U vigilancia -d vigilancia < postgres/init/008_face_cover.sql
-- y reinicia alert-orchestrator.

ALTER TYPE event_source ADD VALUE IF NOT EXISTS 'face_cover';
