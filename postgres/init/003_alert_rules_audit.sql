-- Migración 003 — catálogo de alertas activables por tipo de organización y
-- bitácora de auditoría protegida (append-only + cadena HMAC).
--
-- Se ejecuta sola en el primer arranque de un contenedor postgres nuevo. Si ya
-- tienes un Postgres con datos, aplícala a mano (es idempotente):
--   docker compose exec -T postgres psql -U vigilancia -d vigilancia < postgres/init/003_alert_rules_audit.sql

-- Catálogo + estado de cada regla. El catálogo (título, severidad, perfiles...)
-- lo sincroniza alert-orchestrator desde rules.yml en cada arranque; `enabled`
-- solo lo cambia la API (nunca el sync).
CREATE TABLE IF NOT EXISTS alert_rules (
    name VARCHAR(100) PRIMARY KEY,
    title VARCHAR(150) NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    category VARCHAR(50) NOT NULL DEFAULT 'General',
    severity VARCHAR(20) NOT NULL,
    requires TEXT,
    locked BOOLEAN NOT NULL DEFAULT FALSE,    -- reglas de seguridad crítica: no se pueden desactivar
    profiles JSONB NOT NULL DEFAULT '[]',     -- tipos de organización para los que se sugiere
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    updated_by VARCHAR(50),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Una sola fila (id = 1): tipo de organización elegido. NULL = aún sin elegir
-- (todas las alertas activas, como antes de esta migración).
CREATE TABLE IF NOT EXISTS site_profile (
    id SMALLINT PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    business_type VARCHAR(40),
    applied_by VARCHAR(50),
    applied_at TIMESTAMPTZ
);
INSERT INTO site_profile (id) VALUES (1) ON CONFLICT DO NOTHING;

-- Bitácora de auditoría. Cada fila lleva el HMAC-SHA256 (con AUDIT_HMAC_KEY, que
-- NO está en la base) de su contenido + el hash de la fila anterior: editar o
-- borrar una fila intermedia rompe la cadena y GET /api/audit-log/verify lo
-- detecta. Los triggers de abajo impiden UPDATE/DELETE/TRUNCATE desde SQL.
CREATE TABLE IF NOT EXISTS audit_log (
    id BIGSERIAL PRIMARY KEY,
    created_at TIMESTAMPTZ NOT NULL,
    actor_id UUID,
    actor_username VARCHAR(50) NOT NULL,
    action VARCHAR(50) NOT NULL,
    target VARCHAR(150) NOT NULL,
    old_value JSONB,
    new_value JSONB,
    reason TEXT,
    prev_hash CHAR(64) NOT NULL,
    entry_hash CHAR(64) NOT NULL UNIQUE
);
CREATE INDEX IF NOT EXISTS idx_audit_log_created ON audit_log (created_at DESC);

CREATE OR REPLACE FUNCTION audit_log_immutable() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'audit_log es de solo inserción (% bloqueado)', TG_OP;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS audit_log_no_update_delete ON audit_log;
CREATE TRIGGER audit_log_no_update_delete
    BEFORE UPDATE OR DELETE ON audit_log
    FOR EACH ROW EXECUTE FUNCTION audit_log_immutable();

DROP TRIGGER IF EXISTS audit_log_no_truncate ON audit_log;
CREATE TRIGGER audit_log_no_truncate
    BEFORE TRUNCATE ON audit_log
    FOR EACH STATEMENT EXECUTE FUNCTION audit_log_immutable();
