-- Migración 007 — muestras de cola y tiempo de espera (occupancy-monitor).
-- Idempotente. En una base que ya tiene datos, aplícala a mano:
--   docker compose exec -T postgres psql -U vigilancia -d vigilancia < postgres/init/007_queue_stats.sql
-- Una muestra por zona por minuto (~525 000 filas/año por zona); si hace falta, purga las antiguas.

CREATE TABLE IF NOT EXISTS queue_stats_log (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    zone_name VARCHAR(100) NOT NULL,
    camera_id INTEGER REFERENCES cameras(id),
    length SMALLINT NOT NULL,                 -- personas esperando en ese momento
    oldest_wait_seconds INTEGER NOT NULL,     -- la espera más larga en curso (0 si nadie espera)
    avg_wait_seconds INTEGER,                 -- promedio de esperas terminadas en la ventana (NULL si no hubo)
    served_recent SMALLINT NOT NULL DEFAULT 0,
    max_length SMALLINT,                      -- umbrales configurados (NULL = criterio desactivado)
    max_wait_seconds INTEGER,
    recorded_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_queue_stats_zone_time ON queue_stats_log (zone_name, recorded_at DESC);
