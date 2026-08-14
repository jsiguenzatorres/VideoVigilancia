-- Esquema inicial de la base de datos propia del sistema de videovigilancia.
-- Se ejecuta automáticamente en el primer arranque del contenedor postgres
-- (docker-entrypoint-initdb.d). Migraciones futuras via Alembic en
-- services/api-backend/alembic/.

CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- ---------------------------------------------------------------------------
-- Usuarios y roles (RBAC del dashboard)
-- ---------------------------------------------------------------------------
CREATE TABLE roles (
    id SERIAL PRIMARY KEY,
    name VARCHAR(30) UNIQUE NOT NULL,          -- admin | operator | viewer
    description TEXT,
    permissions JSONB NOT NULL DEFAULT '{}'::jsonb
);

CREATE TABLE users (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    username VARCHAR(50) UNIQUE NOT NULL,
    email VARCHAR(120) UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    role_id INTEGER NOT NULL REFERENCES roles(id),
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    telegram_chat_id VARCHAR(30),
    push_subscription JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------------
-- Cámaras (espejo de la config de Frigate + flags de módulos propios)
-- ---------------------------------------------------------------------------
CREATE TABLE cameras (
    id SERIAL PRIMARY KEY,
    frigate_name VARCHAR(50) UNIQUE NOT NULL,   -- debe coincidir con la key en frigate config.yml
    display_name VARCHAR(100) NOT NULL,
    location VARCHAR(150),
    rtsp_url TEXT,
    onvif_host VARCHAR(100),
    is_wifi BOOLEAN NOT NULL DEFAULT FALSE,
    weapon_detection_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    audio_risk_enabled BOOLEAN NOT NULL DEFAULT TRUE,
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------------
-- Eventos unificados (Frigate + microservicios propios)
-- ---------------------------------------------------------------------------
CREATE TYPE event_source AS ENUM ('frigate_review', 'frigate_event', 'weapon_detector', 'audio_risk', 'manual');
CREATE TYPE event_severity AS ENUM ('info', 'low', 'medium', 'high', 'critical');

CREATE TABLE events (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    source event_source NOT NULL,
    camera_id INTEGER REFERENCES cameras(id),
    frigate_event_id VARCHAR(64),
    event_type VARCHAR(50) NOT NULL,            -- person, car, weapon, scream, gunshot, plate, face, review
    label VARCHAR(50),
    sub_label VARCHAR(100),
    confidence NUMERIC(5, 4),
    severity event_severity NOT NULL DEFAULT 'info',
    threat_level SMALLINT,                      -- 0/1/2 de frigate review.genai, si aplica
    payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    clip_path TEXT,
    snapshot_path TEXT,
    started_at TIMESTAMPTZ NOT NULL,
    ended_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_events_camera_started ON events (camera_id, started_at DESC);
CREATE INDEX idx_events_type ON events (event_type);
CREATE INDEX idx_events_frigate_id ON events (frigate_event_id);

-- ---------------------------------------------------------------------------
-- Placas: lista de vigilancia + detecciones (requisito 3)
-- ---------------------------------------------------------------------------
CREATE TABLE watchlist_plates (
    id SERIAL PRIMARY KEY,
    plate_text VARCHAR(15) UNIQUE NOT NULL,
    reason TEXT,
    owner_name VARCHAR(100),
    severity event_severity NOT NULL DEFAULT 'high',
    active BOOLEAN NOT NULL DEFAULT TRUE,
    added_by UUID REFERENCES users(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE plates_detected (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    event_id UUID REFERENCES events(id) ON DELETE CASCADE,
    camera_id INTEGER REFERENCES cameras(id),
    plate_text VARCHAR(15) NOT NULL,
    confidence NUMERIC(5, 4),
    watchlist_match_id INTEGER REFERENCES watchlist_plates(id),
    image_path TEXT,
    detected_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_plates_text ON plates_detected (plate_text);

-- ---------------------------------------------------------------------------
-- Rostros conocidos + detecciones (requisito 4)
-- ---------------------------------------------------------------------------
CREATE TABLE known_faces (
    id SERIAL PRIMARY KEY,
    frigate_face_name VARCHAR(100) UNIQUE,      -- sub_label usado dentro de Frigate
    display_name VARCHAR(100) NOT NULL,
    category VARCHAR(20) NOT NULL DEFAULT 'known', -- known | employee | blacklist
    reference_image_path TEXT,
    active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE faces_detected (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    event_id UUID REFERENCES events(id) ON DELETE CASCADE,
    camera_id INTEGER REFERENCES cameras(id),
    known_face_id INTEGER REFERENCES known_faces(id),
    confidence NUMERIC(5, 4),
    detected_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------------
-- Audio de riesgo (requisito 6)
-- ---------------------------------------------------------------------------
CREATE TABLE audio_transcripts (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    event_id UUID REFERENCES events(id) ON DELETE CASCADE,
    camera_id INTEGER REFERENCES cameras(id),
    transcript_text TEXT,
    matched_keywords TEXT[],
    risk_score NUMERIC(4, 2),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------------
-- Alertas y notificaciones (requisito 7)
-- ---------------------------------------------------------------------------
CREATE TYPE alert_status AS ENUM ('pending', 'sent', 'failed', 'acknowledged');

CREATE TABLE alerts (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    event_id UUID REFERENCES events(id) ON DELETE CASCADE,
    rule_triggered VARCHAR(100) NOT NULL,
    severity event_severity NOT NULL,
    status alert_status NOT NULL DEFAULT 'pending',
    channels_notified JSONB NOT NULL DEFAULT '[]'::jsonb,
    acknowledged_by UUID REFERENCES users(id),
    acknowledged_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE notification_log (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    alert_id UUID REFERENCES alerts(id) ON DELETE CASCADE,
    channel VARCHAR(20) NOT NULL,   -- telegram | email | webpush | webhook | home_assistant
    target VARCHAR(200),
    status VARCHAR(20) NOT NULL,    -- sent | failed
    error TEXT,
    sent_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------------
-- Backups a Google Drive (requisito 2)
-- ---------------------------------------------------------------------------
CREATE TYPE backup_status AS ENUM ('queued', 'exporting', 'uploading', 'completed', 'failed');

CREATE TABLE backup_log (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    event_id UUID REFERENCES events(id) ON DELETE CASCADE,
    frigate_export_id VARCHAR(100),
    gdrive_file_id VARCHAR(150),
    gdrive_folder_path TEXT,
    status backup_status NOT NULL DEFAULT 'queued',
    retries SMALLINT NOT NULL DEFAULT 0,
    size_bytes BIGINT,
    error TEXT,
    started_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    completed_at TIMESTAMPTZ
);

-- ---------------------------------------------------------------------------
-- Datos semilla
-- ---------------------------------------------------------------------------
INSERT INTO roles (name, description, permissions) VALUES
    ('admin', 'Acceso total: usuarios, cámaras, listas de vigilancia, configuración', '{"all": true}'::jsonb),
    ('operator', 'Ve eventos/alertas, reconoce alertas, gestiona listas de vigilancia', '{"events": "read", "alerts": "write", "watchlist": "write"}'::jsonb),
    ('viewer', 'Solo lectura de dashboard y eventos', '{"events": "read"}'::jsonb);
