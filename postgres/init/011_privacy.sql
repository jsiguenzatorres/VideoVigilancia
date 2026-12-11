-- Migración 011 — privacidad: reconocimiento facial y de placas APAGADOS por defecto
-- hasta que un admin registre finalidad y base legal (asistente en el dashboard,
-- pantalla «Privacidad»), y datos de gestión para la lista de rostros.
-- Idempotente. En una base que ya tiene datos, aplícala a mano:
--   docker compose exec -T postgres psql -U vigilancia -d vigilancia < postgres/init/011_privacy.sql

CREATE TABLE IF NOT EXISTS privacy_features (
    feature VARCHAR(30) PRIMARY KEY,           -- face_recognition | lpr
    enabled BOOLEAN NOT NULL DEFAULT FALSE,
    purpose TEXT,                              -- finalidad declarada
    legal_basis VARCHAR(40),                   -- ver LEGAL_BASES en app/routers/privacy.py
    legal_basis_detail TEXT,
    responsible VARCHAR(120),                  -- persona/cargo responsable del tratamiento
    retention_days INTEGER,
    legal_review_confirmed BOOLEAN NOT NULL DEFAULT FALSE,
    activated_by VARCHAR(50),
    activated_at TIMESTAMPTZ,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- known_faces ya existía (001) pero sin API: se agregan quién y por qué se registró cada rostro.
ALTER TABLE known_faces ADD COLUMN IF NOT EXISTS reason TEXT;
ALTER TABLE known_faces ADD COLUMN IF NOT EXISTS added_by UUID REFERENCES users(id);
