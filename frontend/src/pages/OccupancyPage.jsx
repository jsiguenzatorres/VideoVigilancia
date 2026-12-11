import { useEffect, useState } from "react";
import Sparkline from "../components/Sparkline.jsx";
import { useAuth } from "../context/AuthContext.jsx";
import { occupancyApi, queueApi } from "../lib/api.js";

const STALE_AFTER_MS = 10 * 60 * 1000;
const WARN_RATIO = 0.8;

// 312 -> "5:12"; >= 3600 -> "1:02:05".
function formatDuration(totalSeconds) {
  const s = Math.max(0, Math.round(totalSeconds));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = String(s % 60).padStart(2, "0");
  return h > 0 ? `${h}:${String(m).padStart(2, "0")}:${sec}` : `${m}:${sec}`;
}

// Rojo si supera el umbral, ámbar desde el 80 % del umbral; sin umbral (null) no hay alerta.
function thresholdTone(value, max) {
  if (max === null || max === undefined) return "text-slate-100";
  if (value > max) return "text-red-400";
  if (value >= max * WARN_RATIO) return "text-amber-400";
  return "text-slate-100";
}

function Stat({ label, value, tone = "text-slate-100" }) {
  return (
    <div>
      <p className="text-xs text-slate-500">{label}</p>
      <p className={`text-lg font-semibold ${tone}`}>{value}</p>
    </div>
  );
}

function QueueCard({ zone, history }) {
  const isStale = Date.now() - new Date(zone.recorded_at).getTime() > STALE_AFTER_MS;
  const waits = history.slice().reverse().map((h) => h.oldest_wait_seconds);
  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-4">
      <h3 className="font-semibold text-slate-100">{zone.zone_name}</h3>
      <div className="mt-3 grid grid-cols-2 gap-3">
        <Stat label="En cola" value={zone.length} tone={thresholdTone(zone.length, zone.max_length)} />
        <Stat
          label="Espera más larga"
          value={formatDuration(zone.oldest_wait_seconds)}
          tone={thresholdTone(zone.oldest_wait_seconds, zone.max_wait_seconds)}
        />
        <Stat
          label="Espera promedio"
          value={zone.avg_wait_seconds === null ? "—" : formatDuration(zone.avg_wait_seconds)}
        />
        <Stat label="Atendidos (últ. 30 min)" value={zone.served_recent} />
      </div>
      <div className="mt-3">
        <Sparkline points={waits} threshold={zone.max_wait_seconds} thresholdOpacity={0.5} />
      </div>
      <p className={`mt-1 text-right text-xs ${isStale ? "text-amber-500" : "text-slate-600"}`}>
        Último dato: {new Date(zone.recorded_at).toLocaleTimeString()}
        {isStale && " — sin datos recientes"}
      </p>
    </div>
  );
}

export default function OccupancyPage() {
  const { token } = useAuth();
  const [zones, setZones] = useState([]);
  const [histories, setHistories] = useState({});
  const [error, setError] = useState(null);

  // Sección de colas: estado y error propios, para que un fallo aquí no rompa el aforo.
  const [queues, setQueues] = useState(null);
  const [queueHistories, setQueueHistories] = useState({});
  const [queueError, setQueueError] = useState(null);

  useEffect(() => {
    occupancyApi
      .current(token)
      .then(async (current) => {
        setZones(current);
        const entries = await Promise.all(
          current.map((z) => occupancyApi.history(token, z.zone_name, { limit: 30 }).then((h) => [z.zone_name, h]))
        );
        setHistories(Object.fromEntries(entries));
      })
      .catch((err) => setError(err.message));
  }, [token]);

  useEffect(() => {
    queueApi
      .list(token)
      .then(async (current) => {
        setQueues(current);
        const entries = await Promise.all(
          current.map((z) => queueApi.history(token, z.zone_name, { limit: 100 }).then((h) => [z.zone_name, h]))
        );
        setQueueHistories(Object.fromEntries(entries));
      })
      .catch((err) => setQueueError(err.message));
  }, [token]);

  return (
    <div className="space-y-8">
      <section className="space-y-4">
        <div>
          <h2 className="text-xl font-semibold text-slate-100">Aforo por zona</h2>
          <p className="text-sm text-slate-500">
            Servicio opcional (<code className="text-slate-400">occupancy-monitor</code>) — configura zonas en{" "}
            <code className="text-slate-400">OCCUPANCY_ZONES</code>. Ver{" "}
            <code className="text-slate-400">docs/aforo-y-flota.md</code>.
          </p>
        </div>

        {error && <p className="text-sm text-red-400">{error}</p>}

        {zones.length === 0 && !error && (
          <p className="rounded-xl border border-slate-800 bg-slate-900/50 p-6 text-center text-sm text-slate-500">
            No hay zonas monitoreadas todavía.
          </p>
        )}

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {zones.map((z) => {
            const over = z.capacity_threshold && z.count > z.capacity_threshold;
            const history = (histories[z.zone_name] || []).slice().reverse().map((h) => h.count);
            return (
              <div key={z.zone_name} className="rounded-xl border border-slate-800 bg-slate-900/50 p-4">
                <div className="flex items-baseline justify-between">
                  <h3 className="font-semibold text-slate-100">{z.zone_name}</h3>
                  <span className={`text-sm font-semibold ${over ? "text-red-400" : "text-emerald-400"}`}>
                    {z.count}/{z.capacity_threshold ?? "—"}
                  </span>
                </div>
                <p className="text-xs text-slate-500">{z.object_label}</p>
                <div className="mt-3">
                  <Sparkline points={history} threshold={z.capacity_threshold} />
                </div>
                <p className="mt-1 text-right text-xs text-slate-600">
                  Último dato: {new Date(z.recorded_at).toLocaleTimeString()}
                </p>
              </div>
            );
          })}
        </div>
      </section>

      <section className="space-y-4">
        <div>
          <h2 className="text-xl font-semibold text-slate-100">Colas y tiempos de espera</h2>
          <p className="text-sm text-slate-500">
            Personas esperando en cada zona de cola y cuánto llevan esperando.
          </p>
        </div>

        {queueError && <p className="text-sm text-red-400">{queueError}</p>}

        {queues === null && !queueError && <p className="text-sm text-slate-500">Cargando…</p>}

        {queues !== null && queues.length === 0 && !queueError && (
          <p className="rounded-xl border border-slate-800 bg-slate-900/50 p-6 text-center text-sm text-slate-500">
            Sin zonas de cola configuradas. Se definen con <code className="text-slate-400">QUEUE_ZONES</code> — ver{" "}
            <code className="text-slate-400">docs/aforo-y-flota.md</code>.
          </p>
        )}

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {(queues || []).map((z) => (
            <QueueCard key={z.zone_name} zone={z} history={queueHistories[z.zone_name] || []} />
          ))}
        </div>
      </section>
    </div>
  );
}
