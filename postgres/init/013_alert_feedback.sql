-- Migración 013 — «marcar como falsa»: veredicto humano por alerta, base del informe
-- de falsas alertas por regla. Idempotente. En una base con datos, aplícala a mano:
--   docker compose exec -T postgres psql -U vigilancia -d vigilancia < postgres/init/013_alert_feedback.sql

CREATE TABLE IF NOT EXISTS alert_feedback (
    alert_id UUID PRIMARY KEY REFERENCES alerts(id) ON DELETE CASCADE,
    verdict VARCHAR(20) NOT NULL CHECK (verdict IN ('false_positive', 'confirmed')),
    reason TEXT,
    marked_by VARCHAR(50) NOT NULL,
    marked_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_alert_feedback_verdict ON alert_feedback (verdict);
