-- Migración 012 — política de retención por tipo de dato (panel «Privacidad» → Retención).
-- Idempotente. En una base que ya tiene datos, aplícala a mano:
--   docker compose exec -T postgres psql -U vigilancia -d vigilancia < postgres/init/012_retention.sql
-- Sin filas aquí rigen los valores iniciales de app/retention.py (DEFAULT_RETENTION_DAYS).

CREATE TABLE IF NOT EXISTS retention_policy (
    data_type VARCHAR(40) PRIMARY KEY,         -- plates | faces | audio_transcripts | occupancy | queues
    days INTEGER NOT NULL CHECK (days BETWEEN 1 AND 3650),
    updated_by VARCHAR(50),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
