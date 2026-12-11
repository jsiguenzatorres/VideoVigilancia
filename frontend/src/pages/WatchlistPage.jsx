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
  const [removeTarget, setRemoveTarget] = useState(null);
  const [removeReason, setRemoveReason] = useState("");
  const [detected, setDetected] = useState(null);

  function reload() {
    return watchlistApi.list(token).then(setPlates);
  }

  useEffect(() => {
    reload().catch((err) => setError(err.message));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function handleRemove(e) {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      await watchlistApi.remove(token, removeTarget.id, removeReason);
      setRemoveTarget(null);
      setRemoveReason("");
      await reload();
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  }

  async function handleShowDetected() {
    setError(null);
    try {
      setDetected(await watchlistApi.detected(token));
    } catch (err) {
      setError(err.message);
    }
  }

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
          Genera una alerta si el LPR de Frigate detecta cualquiera de estas placas en cualquier cámara. El
          reconocimiento de placas viene apagado: se activa en Privacidad registrando finalidad y base legal. Agregar y
          borrar placas exige un motivo y queda en la bitácora (con la placa enmascarada).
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
              required
              placeholder="Obligatorio: ¿por qué se vigila esta placa?"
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
              {canManage && <th className="px-4 py-3" />}
            </tr>
          </thead>
          <tbody>
            {plates.map((p) => (
              <tr key={p.id} className="border-b border-slate-800/60">
                <td className="px-4 py-3 font-mono text-slate-200">{p.plate_text}</td>
                <td className="px-4 py-3 text-slate-400">{p.reason || "—"}</td>
                <td className="px-4 py-3 text-slate-400">{p.severity}</td>
                <td className="px-4 py-3 text-slate-400">{p.active ? "Sí" : "No"}</td>
                {canManage && (
                  <td className="px-4 py-3 text-right">
                    <button type="button" onClick={() => setRemoveTarget(p)} className="text-xs text-red-400 hover:text-red-300">
                      Borrar…
                    </button>
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
        {plates.length === 0 && <p className="px-4 py-6 text-center text-sm text-slate-500">Sin placas vigiladas.</p>}
      </div>

      {removeTarget && (
        <form onSubmit={handleRemove} className="space-y-2 rounded-lg border border-red-800/50 bg-red-950/20 p-4">
          <p className="text-sm text-slate-200">
            Borrar la placa <span className="font-mono">{removeTarget.plate_text}</span> de la lista. No se puede deshacer.
          </p>
          <input
            required
            value={removeReason}
            onChange={(e) => setRemoveReason(e.target.value)}
            placeholder="Motivo (mín. 5 caracteres)"
            className="w-full rounded-lg border border-slate-700 bg-slate-800/60 px-3 py-2 text-sm text-slate-100 outline-none focus:border-sky-500"
          />
          <div className="flex gap-2">
            <button type="submit" disabled={submitting} className="rounded-lg bg-red-700 px-4 py-2 text-sm font-semibold text-white hover:bg-red-600 disabled:opacity-60">
              Borrar definitivamente
            </button>
            <button type="button" onClick={() => setRemoveTarget(null)} className="rounded-lg border border-slate-700 px-4 py-2 text-sm text-slate-300 hover:bg-slate-800">
              Cancelar
            </button>
          </div>
        </form>
      )}

      {canManage && (
        <div className="space-y-2">
          <button
            type="button"
            onClick={handleShowDetected}
            className="rounded-lg border border-slate-700 px-4 py-2 text-sm text-slate-300 hover:bg-slate-800"
          >
            Ver placas reconocidas recientemente
          </button>
          <p className="text-xs text-slate-600">Cada consulta queda registrada en la bitácora (quién y cuándo).</p>
          {detected && (
            <div className="overflow-hidden rounded-xl border border-slate-800 bg-slate-900/50">
              <table className="w-full text-left text-sm">
                <tbody>
                  {detected.map((d) => (
                    <tr key={d.event_id} className="border-b border-slate-800/60">
                      <td className="px-4 py-2 font-mono text-slate-200">{d.plate_text}</td>
                      <td className="px-4 py-2 text-slate-400">{new Date(d.detected_at).toLocaleString()}</td>
                      <td className="px-4 py-2 text-slate-400">{d.on_watchlist ? "En la lista" : ""}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {detected.length === 0 && <p className="px-4 py-4 text-sm text-slate-500">Sin placas reconocidas.</p>}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
