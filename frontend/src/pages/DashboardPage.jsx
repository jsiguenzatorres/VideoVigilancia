import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import SeverityBadge from "../components/SeverityBadge.jsx";
import { useAuth } from "../context/AuthContext.jsx";
import { useLiveAlerts } from "../context/LiveAlertsContext.jsx";
import { alertsApi, eventsApi, occupancyApi } from "../lib/api.js";

function StatCard({ label, value, hint }) {
  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-4">
      <p className="text-xs uppercase tracking-wide text-slate-500">{label}</p>
      <p className="mt-1 text-3xl font-bold text-slate-100">{value}</p>
      {hint && <p className="mt-1 text-xs text-slate-500">{hint}</p>}
    </div>
  );
}

function timeAgo(isoString) {
  const seconds = Math.max(0, Math.floor((Date.now() - new Date(isoString).getTime()) / 1000));
  if (seconds < 60) return `hace ${seconds}s`;
  if (seconds < 3600) return `hace ${Math.floor(seconds / 60)}min`;
  return `hace ${Math.floor(seconds / 3600)}h`;
}

export default function DashboardPage() {
  const { token } = useAuth();
  const { alerts: liveAlerts } = useLiveAlerts();
  const [recentAlerts, setRecentAlerts] = useState([]);
  const [occupancy, setOccupancy] = useState([]);
  const [events, setEvents] = useState([]);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    async function load() {
      try {
        const [alertsData, occupancyData, eventsData] = await Promise.all([
          alertsApi.list(token, { limit: 20 }),
          occupancyApi.current(token),
          eventsApi.list(token, { limit: 10 }),
        ]);
        if (cancelled) return;
        setRecentAlerts(alertsData);
        setOccupancy(occupancyData);
        setEvents(eventsData);
      } catch (err) {
        if (!cancelled) setError(err.message);
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    load();
    return () => {
      cancelled = true;
    };
  }, [token]);

  const bySeverity = recentAlerts.reduce((acc, a) => {
    acc[a.severity] = (acc[a.severity] || 0) + 1;
    return acc;
  }, {});

  const feed = liveAlerts.length > 0 ? liveAlerts : recentAlerts.slice(0, 15).map(toFeedShape);

  return (
    <div className="space-y-6">
      <h2 className="text-xl font-semibold text-slate-100">Resumen</h2>

      {error && <p className="text-sm text-red-400">No se pudo cargar el resumen: {error}</p>}

      <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
        <StatCard label="Críticas (últimas 20)" value={bySeverity.critical || 0} />
        <StatCard label="Altas (últimas 20)" value={bySeverity.high || 0} />
        <StatCard label="Zonas monitoreadas" value={occupancy.length} />
        <StatCard
          label="Zonas sobre aforo"
          value={occupancy.filter((z) => z.capacity_threshold && z.count > z.capacity_threshold).length}
        />
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <section className="rounded-xl border border-slate-800 bg-slate-900/50 p-4">
          <h3 className="mb-3 text-sm font-semibold uppercase tracking-wide text-slate-400">
            Alertas en vivo
          </h3>
          {loading ? (
            <p className="text-sm text-slate-500">Cargando…</p>
          ) : feed.length === 0 ? (
            <p className="text-sm text-slate-500">Sin alertas recientes.</p>
          ) : (
            <ul className="max-h-96 space-y-2 overflow-y-auto">
              {feed.map((a, i) => (
                <li
                  key={a.alert_id || i}
                  className="flex items-start justify-between gap-3 rounded-lg border border-slate-800 bg-slate-950/40 p-3"
                >
                  <div>
                    <p className="text-sm font-medium text-slate-100">{a.description || a.rule_triggered}</p>
                    <p className="text-xs text-slate-500">
                      {a.camera} · {timeAgo(a.timestamp || a.created_at)}
                    </p>
                  </div>
                  <div className="flex flex-col items-end gap-1">
                    <SeverityBadge severity={a.severity} />
                    {a.alert_id && (
                      <Link to={`/alertas/${a.alert_id}`} className="text-xs text-sky-400 hover:text-sky-300">
                        Ver
                      </Link>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="rounded-xl border border-slate-800 bg-slate-900/50 p-4">
          <h3 className="mb-3 text-sm font-semibold uppercase tracking-wide text-slate-400">
            Aforo actual por zona
          </h3>
          {occupancy.length === 0 ? (
            <p className="text-sm text-slate-500">
              No hay zonas configuradas. Ver <code className="text-slate-400">docs/aforo-y-flota.md</code>.
            </p>
          ) : (
            <ul className="space-y-3">
              {occupancy.map((z) => {
                const pct = z.capacity_threshold ? Math.min(100, (z.count / z.capacity_threshold) * 100) : 0;
                const over = z.capacity_threshold && z.count > z.capacity_threshold;
                return (
                  <li key={z.zone_name}>
                    <div className="flex justify-between text-sm">
                      <span className="text-slate-200">{z.zone_name}</span>
                      <span className={over ? "font-semibold text-red-400" : "text-slate-400"}>
                        {z.count} / {z.capacity_threshold ?? "—"} {z.object_label}
                      </span>
                    </div>
                    <div className="mt-1 h-2 w-full overflow-hidden rounded-full bg-slate-800">
                      <div
                        className={`h-full rounded-full ${over ? "bg-red-500" : "bg-emerald-500"}`}
                        style={{ width: `${pct}%` }}
                      />
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </section>
      </div>

      <section className="rounded-xl border border-slate-800 bg-slate-900/50 p-4">
        <h3 className="mb-3 text-sm font-semibold uppercase tracking-wide text-slate-400">Eventos recientes</h3>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead>
              <tr className="border-b border-slate-800 text-slate-500">
                <th className="py-2 pr-4 font-medium">Fecha</th>
                <th className="py-2 pr-4 font-medium">Tipo</th>
                <th className="py-2 pr-4 font-medium">Etiqueta</th>
                <th className="py-2 font-medium">Severidad</th>
              </tr>
            </thead>
            <tbody>
              {events.map((ev) => (
                <tr key={ev.id} className="border-b border-slate-800/60">
                  <td className="py-2 pr-4 text-slate-300">{new Date(ev.started_at).toLocaleString()}</td>
                  <td className="py-2 pr-4 text-slate-300">{ev.event_type}</td>
                  <td className="py-2 pr-4 text-slate-300">{ev.sub_label || ev.label || "—"}</td>
                  <td className="py-2">
                    <SeverityBadge severity={ev.severity} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {events.length === 0 && !loading && <p className="py-3 text-sm text-slate-500">Sin eventos.</p>}
        </div>
      </section>
    </div>
  );
}

function toFeedShape(alert) {
  return {
    alert_id: alert.id,
    description: alert.rule_triggered,
    camera: null,
    severity: alert.severity,
    timestamp: alert.created_at,
  };
}
