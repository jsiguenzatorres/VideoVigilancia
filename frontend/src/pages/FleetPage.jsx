import { useEffect, useState } from "react";
import { useAuth } from "../context/AuthContext.jsx";
import { camerasApi, fleetApi } from "../lib/api.js";

const CAN_MANAGE = ["admin", "operator"];

export default function FleetPage() {
  const { token, role } = useAuth();
  const canManage = CAN_MANAGE.includes(role);

  const [fleet, setFleet] = useState([]);
  const [cameras, setCameras] = useState([]);
  const [error, setError] = useState(null);
  const [form, setForm] = useState({ plate_text: "", route_name: "", camera_id: "" });
  const [submitting, setSubmitting] = useState(false);

  function reload() {
    return Promise.all([fleetApi.list(token), camerasApi.list(token)]).then(([f, c]) => {
      setFleet(f);
      setCameras(c);
    });
  }

  useEffect(() => {
    reload().catch((err) => setError(err.message));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function cameraName(cameraId) {
    if (!cameraId) return "Cualquier andén (global)";
    return cameras.find((c) => c.id === cameraId)?.display_name || `Cámara #${cameraId}`;
  }

  async function handleSubmit(e) {
    e.preventDefault();
    if (!form.plate_text.trim()) return;
    setSubmitting(true);
    setError(null);
    try {
      await fleetApi.add(token, {
        plate_text: form.plate_text.trim().toUpperCase(),
        route_name: form.route_name.trim() || null,
        camera_id: form.camera_id ? Number(form.camera_id) : null,
      });
      setForm({ plate_text: "", route_name: "", camera_id: "" });
      await reload();
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  }

  async function handleRemove(id) {
    if (!window.confirm("¿Quitar esta placa de la flota autorizada?")) return;
    try {
      await fleetApi.remove(token, id);
      await reload();
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <div className="space-y-4">
      <div>
        <h2 className="text-xl font-semibold text-slate-100">Flota autorizada</h2>
        <p className="text-sm text-slate-500">
          Un andén/cámara sin ninguna fila aquí no aplica control de flota (no se interpreta como "toda placa
          es sospechosa"). Ver <code className="text-slate-400">docs/aforo-y-flota.md</code>.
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
          <div>
            <label className="block text-xs text-slate-500">Ruta</label>
            <input
              value={form.route_name}
              onChange={(e) => setForm({ ...form, route_name: e.target.value })}
              className="mt-1 w-40 rounded-lg border border-slate-700 bg-slate-800/60 px-3 py-2 text-sm text-slate-100 outline-none focus:border-sky-500"
              placeholder="Ej. Ruta 12"
            />
          </div>
          <div>
            <label className="block text-xs text-slate-500">Andén / cámara</label>
            <select
              value={form.camera_id}
              onChange={(e) => setForm({ ...form, camera_id: e.target.value })}
              className="mt-1 rounded-lg border border-slate-700 bg-slate-800/60 px-3 py-2 text-sm text-slate-100 outline-none focus:border-sky-500"
            >
              <option value="">Cualquier andén (global)</option>
              {cameras.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.display_name}
                </option>
              ))}
            </select>
          </div>
          <button
            type="submit"
            disabled={submitting}
            className="rounded-lg bg-sky-600 px-4 py-2 text-sm font-semibold text-white hover:bg-sky-500 disabled:opacity-60"
          >
            Autorizar
          </button>
        </form>
      )}

      {error && <p className="text-sm text-red-400">{error}</p>}

      <div className="overflow-hidden rounded-xl border border-slate-800 bg-slate-900/50">
        <table className="w-full text-left text-sm">
          <thead>
            <tr className="border-b border-slate-800 text-slate-500">
              <th className="px-4 py-3 font-medium">Placa</th>
              <th className="px-4 py-3 font-medium">Ruta</th>
              <th className="px-4 py-3 font-medium">Andén / cámara</th>
              <th className="px-4 py-3 font-medium">Activa</th>
              {canManage && <th className="px-4 py-3" />}
            </tr>
          </thead>
          <tbody>
            {fleet.map((f) => (
              <tr key={f.id} className="border-b border-slate-800/60">
                <td className="px-4 py-3 font-mono text-slate-200">{f.plate_text}</td>
                <td className="px-4 py-3 text-slate-400">{f.route_name || "—"}</td>
                <td className="px-4 py-3 text-slate-400">{cameraName(f.camera_id)}</td>
                <td className="px-4 py-3 text-slate-400">{f.active ? "Sí" : "No"}</td>
                {canManage && (
                  <td className="px-4 py-3 text-right">
                    <button onClick={() => handleRemove(f.id)} className="text-red-400 hover:text-red-300">
                      Quitar
                    </button>
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
        {fleet.length === 0 && (
          <p className="px-4 py-6 text-center text-sm text-slate-500">No hay flota autorizada configurada.</p>
        )}
      </div>
    </div>
  );
}
