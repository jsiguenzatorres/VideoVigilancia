-- Migración 002 — funciones de refuerzo para el piloto de terminal de
-- transporte municipal: botón de pánico + bitácora de incidentes, control de
-- flota autorizada por andén/ruta, y registro de aforo por zona.
--
-- Se ejecuta automáticamente junto a 001_schema.sql en el primer arranque de
-- un contenedor postgres nuevo (docker-entrypoint-initdb.d corre todos los
-- .sql en orden alfabético). Si ya tienes un Postgres con datos de 001
-- corriendo, aplica este archivo a mano:
--   docker compose exec -T postgres psql -U vigilancia -d vigilancia < postgres/init/002_reinforcements.sql

-- ---------------------------------------------------------------------------
-- Nuevas fuentes de evento (ver services/common/vigilancia_common/schemas_events.py)
-- ---------------------------------------------------------------------------
ALTER TYPE event_source ADD VALUE IF NOT EXISTS 'system';             -- meta-eventos del propio stack (watchdog)
ALTER TYPE event_source ADD VALUE IF NOT EXISTS 'fleet_control';
ALTER TYPE event_source ADD VALUE IF NOT EXISTS 'occupancy_monitor';
ALTER TYPE event_source ADD VALUE IF NOT EXISTS 'abandoned_object';

ALTER TYPE alert_status ADD VALUE IF NOT EXISTS 'resolved';

-- ---------------------------------------------------------------------------
-- Bitácora de incidentes: notas de operador sobre una alerta (investigación,
-- acciones tomadas, coordinación con policía municipal, etc.)
-- ---------------------------------------------------------------------------
CREATE TABLE incident_notes (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    alert_id UUID NOT NULL REFERENCES alerts(id) ON DELETE CASCADE,
    author_id UUID REFERENCES users(id),
    note TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_incident_notes_alert ON incident_notes (alert_id, created_at);

-- ---------------------------------------------------------------------------
-- Control de flota: placas autorizadas por andén/cámara (o global si
-- camera_id es NULL). Lógica inversa a watchlist_plates: aquí lo sospechoso
-- es NO estar en la lista, no estar en ella.
-- ---------------------------------------------------------------------------
CREATE TABLE authorized_fleet (
    id SERIAL PRIMARY KEY,
    plate_text VARCHAR(15) NOT NULL,
    route_name VARCHAR(100),
    camera_id INTEGER REFERENCES cameras(id),   -- NULL = autorizado en cualquier andén
    active BOOLEAN NOT NULL DEFAULT TRUE,
    added_by UUID REFERENCES users(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_fleet_plate ON authorized_fleet (plate_text);
CREATE INDEX idx_fleet_camera ON authorized_fleet (camera_id);

-- ---------------------------------------------------------------------------
-- Aforo por zona: histórico de conteos leídos de los topics MQTT nativos de
-- Frigate frigate/<zona>/<objeto> (ver docs/aforo-y-flota.md).
-- ---------------------------------------------------------------------------
CREATE TABLE zone_occupancy_log (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    zone_name VARCHAR(100) NOT NULL,
    camera_id INTEGER REFERENCES cameras(id),
    object_label VARCHAR(50) NOT NULL DEFAULT 'person',
    count SMALLINT NOT NULL,
    capacity_threshold SMALLINT,
    recorded_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_occupancy_zone_time ON zone_occupancy_log (zone_name, recorded_at DESC);
