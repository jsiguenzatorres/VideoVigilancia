import { useEffect, useState } from "react";
import { useAuth } from "../context/AuthContext.jsx";
import { watchlistApi } from "../lib/api.js";

const CAN_MANAGE = ["admin", "operator"];

export default function WatchlistPage() {
  const { token, role } = useAuth();
  const canManage = CAN_MANAGE.includes(role);

  const [plates, setPlates] = useState([]);
  const [error, setError] = useState(null);
  const [form, setForm] = useState({ plate_text: "", reason: "", severity: "high" });
  const [submitting, setSubmitting] = useState(false);

  function reload() {
    return watchlistApi.list(token).then(setPlates);
  }

  useEffect(() => {
    reload().catch((err) => setError(err.message));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function handleSubmit(e) {
    e.preventDefault();
    if (!form.plate_text.trim()) return;
    setSubmitting(true);
    setError(null);
    try {
      await watchlistApi.add(token, { ...form, plate_text: form.plate_text.trim().toUpperCase() });
      setForm({ plate_text: "", reason: "", severity: "high" });
      await reload();
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="space-y-4">
      <div>
        <h2 className="text-xl font-semibold text-slate-100">Placas vigiladas</h2>
        <p className="text-sm text-slate-500">
          Genera una alerta si el LPR de Frigate detecta cualquiera de estas placas en cualquier cámara.
        </p>
      </div>

      {canManage && (
        <form onSubmit={handleSubmit} className="flex flex-wrap items-end gap-3 rounded-xl border border-slate-800 bg-slate-900/50 p-4">
          <div>
            <label className="block text-xs text-slate-500">Placa</label>
            <input
              value={form.plate_text}
              onChange={(e) => setForm({ ...form, plate_text: e.target.value })}
              className="mt-1 w-36 rounded-lg border border-slate-700 bg-slate-800/60 px-3 py-2 text-sm text-slate-100 outline-none focus:border-sky-500"
              placeholder="ABC1234"
            />
          </div>
          <div className="flex-1">
            <label className="block text-xs text-slate-500">Motivo</label>
            <input
              value={form.reason}
              onChange={(e) => setForm({ ...form, reason: e.target.value })}
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-800/60 px-3 py-2 text-sm text-slate-100 outline-none focus:border-sky-500"
              placeholder="Opcional"
            />
          </div>
          <div>
            <label className="block text-xs text-slate-500">Severidad</label>
            <select
              value={form.severity}
              onChange={(e) => setForm({ ...form, severity: e.target.value })}
              className="mt-1 rounded-lg border border-slate-700 bg-slate-800/60 px-3 py-2 text-sm text-slate-100 outline-none focus:border-sky-500"
            >
              <option value="critical">Crítica</option>
              <option value="high">Alta</option>
              <option value="medium">Media</option>
              <option value="low">Baja</option>
            </select>
          </div>
          <button
            type="submit"
            disabled={submitting}
            className="rounded-lg bg-sky-600 px-4 py-2 text-sm font-semibold text-white hover:bg-sky-500 disabled:opacity-60"
          >
            Agregar
          </button>
        </form>
      )}

      {error && <p className="text-sm text-red-400">{error}</p>}

      <div className="overflow-hidden rounded-xl border border-slate-800 bg-slate-900/50">
        <table className="w-full text-left text-sm">
          <thead>
            <tr className="border-b border-slate-800 text-slate-500">
              <th className="px-4 py-3 font-medium">Placa</th>
              <th className="px-4 py-3 font-medium">Motivo</th>
              <th className="px-4 py-3 font-medium">Severidad</th>
              <th className="px-4 py-3 font-medium">Activa</th>
            </tr>
          </thead>
          <tbody>
            {plates.map((p) => (
              <tr key={p.id} className="border-b border-slate-800/60">
                <td className="px-4 py-3 font-mono text-slate-200">{p.plate_text}</td>
                <td className="px-4 py-3 text-slate-400">{p.reason || "—"}</td>
                <td className="px-4 py-3 text-slate-400">{p.severity}</td>
                <td className="px-4 py-3 text-slate-400">{p.active ? "Sí" : "No"}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {plates.length === 0 && <p className="px-4 py-6 text-center text-sm text-slate-500">Sin placas vigiladas.</p>}
      </div>
    </div>
  );
}
