import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import SeverityBadge from "../components/SeverityBadge.jsx";
import StatusBadge from "../components/StatusBadge.jsx";
import { useAuth } from "../context/AuthContext.jsx";
import { alertsApi } from "../lib/api.js";

const STATUS_FILTERS = [
  { value: "", label: "Todas" },
  { value: "pending", label: "Pendientes" },
  { value: "sent", label: "Enviadas" },
  { value: "acknowledged", label: "Reconocidas" },
  { value: "resolved", label: "Resueltas" },
  { value: "failed", label: "Fallidas" },
];

export default function AlertsPage() {
  const { token } = useAuth();
  const [alerts, setAlerts] = useState([]);
  const [statusFilter, setStatusFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    alertsApi
      .list(token, { limit: 100, status: statusFilter || undefined })
      .then((data) => !cancelled && setAlerts(data))
      .catch((err) => !cancelled && setError(err.message))
      .finally(() => !cancelled && setLoading(false));
    return () => {
      cancelled = true;
    };
  }, [token, statusFilter]);

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <h2 className="text-xl font-semibold text-slate-100">Alertas</h2>
        <div className="flex gap-1 rounded-lg border border-slate-800 bg-slate-900/50 p-1">
          {STATUS_FILTERS.map((f) => (
            <button
              key={f.value}
              onClick={() => setStatusFilter(f.value)}
              className={`rounded-md px-3 py-1.5 text-xs font-medium transition ${
                statusFilter === f.value ? "bg-sky-500/20 text-sky-300" : "text-slate-400 hover:text-slate-200"
              }`}
            >
              {f.label}
            </button>
          ))}
        </div>
      </div>

      {error && <p className="text-sm text-red-400">{error}</p>}

      <div className="overflow-hidden rounded-xl border border-slate-800 bg-slate-900/50">
        <table className="w-full text-left text-sm">
          <thead>
            <tr className="border-b border-slate-800 text-slate-500">
              <th className="px-4 py-3 font-medium">Fecha</th>
              <th className="px-4 py-3 font-medium">Regla</th>
              <th className="px-4 py-3 font-medium">Severidad</th>
              <th className="px-4 py-3 font-medium">Estado</th>
              <th className="px-4 py-3 font-medium">Canales</th>
              <th className="px-4 py-3" />
            </tr>
          </thead>
          <tbody>
            {alerts.map((a) => (
              <tr key={a.id} className="border-b border-slate-800/60 hover:bg-slate-800/30">
                <td className="px-4 py-3 text-slate-300">{new Date(a.created_at).toLocaleString()}</td>
                <td className="px-4 py-3 text-slate-200">{a.rule_triggered}</td>
                <td className="px-4 py-3">
                  <SeverityBadge severity={a.severity} />
                </td>
                <td className="px-4 py-3">
                  <StatusBadge status={a.status} />
                </td>
                <td className="px-4 py-3 text-slate-400">
                  {a.channels_notified?.length ? a.channels_notified.join(", ") : "—"}
                </td>
                <td className="px-4 py-3 text-right">
                  <Link to={`/alertas/${a.id}`} className="text-sky-400 hover:text-sky-300">
                    Detalle →
                  </Link>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {!loading && alerts.length === 0 && (
          <p className="px-4 py-6 text-center text-sm text-slate-500">No hay alertas con este filtro.</p>
        )}
        {loading && <p className="px-4 py-6 text-center text-sm text-slate-500">Cargando…</p>}
      </div>
    </div>
  );
}
