-- Migración 015 — registro de pedidos de clip de video (botón «Ver clip» de Telegram).
-- El clip es video de personas: queda quién lo pidió, cuándo, de qué alerta y qué se le respondió. Solo inserción
-- (triggers bloquean UPDATE/DELETE/TRUNCATE, como audit_log). A diferencia de audit_log no lleva cadena HMAC:
-- quien tenga acceso de superusuario a la base puede desactivar los triggers. Idempotente. Base con datos:
--   docker compose exec -T postgres psql -U vigilancia -d vigilancia < postgres/init/015_clip_requests.sql
-- y reiniciar alert-orchestrator.
CREATE TABLE IF NOT EXISTS clip_requests (
    id BIGSERIAL PRIMARY KEY,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    alert_id UUID,                    -- sin FK a propósito: el registro debe sobrevivir a la purga de alertas
    camera VARCHAR(50),
    chat_id VARCHAR(30) NOT NULL,
    telegram_user_id VARCHAR(30),
    telegram_username VARCHAR(100),
    outcome VARCHAR(30) NOT NULL,     -- enviado | chat_no_autorizado | limitado | alerta_no_encontrada | sin_clip | demasiado_grande | envio_fallido
    detail TEXT
);
CREATE INDEX IF NOT EXISTS idx_clip_requests_created ON clip_requests (created_at DESC);

CREATE OR REPLACE FUNCTION clip_requests_immutable() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'clip_requests es de solo inserción (% bloqueado)', TG_OP;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS clip_requests_no_update_delete ON clip_requests;
CREATE TRIGGER clip_requests_no_update_delete
    BEFORE UPDATE OR DELETE ON clip_requests
    FOR EACH ROW EXECUTE FUNCTION clip_requests_immutable();

DROP TRIGGER IF EXISTS clip_requests_no_truncate ON clip_requests;
CREATE TRIGGER clip_requests_no_truncate
    BEFORE TRUNCATE ON clip_requests
    FOR EACH STATEMENT EXECUTE FUNCTION clip_requests_immutable();
