import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "../context/AuthContext.jsx";
import { facesApi } from "../lib/api.js";

const INPUT =
  "mt-1 rounded-lg border border-slate-700 bg-slate-800/60 px-3 py-2 text-sm text-slate-100 outline-none focus:border-sky-500";
const CATEGORIES = { known: "Conocido", employee: "Empleado", blacklist: "Lista negra" };

export default function FacesPage() {
  const { token, role } = useAuth();
  const isAdmin = role === "admin";
  const [faces, setFaces] = useState([]);
  const [error, setError] = useState(null);
  const [form, setForm] = useState({ frigate_face_name: "", display_name: "", category: "known", reason: "" });
  const [removeTarget, setRemoveTarget] = useState(null);
  const [removeReason, setRemoveReason] = useState("");
  const [notice, setNotice] = useState(null);
  const [busy, setBusy] = useState(false);

  function reload() {
    return facesApi.list(token).then(setFaces);
  }

  useEffect(() => {
    reload().catch((err) => setError(err.message));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function run(fn) {
    setBusy(true);
    setError(null);
    try {
      await fn();
      await reload();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  function handleAdd(e) {
    e.preventDefault();
    run(async () => {
      await facesApi.add(token, form);
      setForm({ frigate_face_name: "", display_name: "", category: "known", reason: "" });
    });
  }

  function handleRemove(e) {
    e.preventDefault();
    run(async () => {
      const out = await facesApi.remove(token, removeTarget.id, removeReason);
      setNotice(out.frigate_action_required);
      setRemoveTarget(null);
      setRemoveReason("");
    });
  }

  return (
    <div className="max-w-4xl space-y-4">
      <div>
        <h2 className="text-xl font-semibold text-slate-100">Lista de rostros</h2>
        <p className="text-sm text-slate-500">
          Dato biométrico sensible. Solo se agregan rostros con el reconocimiento facial registrado en{" "}
          <Link to="/privacidad" className="text-sky-400 hover:text-sky-300">
            Privacidad
          </Link>
          . Cada alta, cambio y baja queda en la bitácora sin el nombre de la persona. Las fotos de entrenamiento viven en
          Frigate (Face Library).
        </p>
      </div>

      {isAdmin && (
        <form onSubmit={handleAdd} className="flex flex-wrap items-end gap-3 rounded-xl border border-slate-800 bg-slate-900/50 p-4">
          <label className="text-xs text-slate-500">
            Nombre en Frigate
            <input
              required
              value={form.frigate_face_name}
              onChange={(e) => setForm({ ...form, frigate_face_name: e.target.value })}
              className={`${INPUT} block w-40`}
              placeholder="juan_perez"
            />
          </label>
          <label className="text-xs text-slate-500">
            Nombre a mostrar
            <input
              required
              value={form.display_name}
              onChange={(e) => setForm({ ...form, display_name: e.target.value })}
              className={`${INPUT} block w-44`}
            />
          </label>
          <label className="text-xs text-slate-500">
            Categoría
            <select
              value={form.category}
              onChange={(e) => setForm({ ...form, category: e.target.value })}
              className={`${INPUT} block`}
            >
              {Object.entries(CATEGORIES).map(([key, label]) => (
                <option key={key} value={key}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          <label className="flex-1 text-xs text-slate-500">
            Motivo (obligatorio)
            <input
              required
              value={form.reason}
              onChange={(e) => setForm({ ...form, reason: e.target.value })}
              className={`${INPUT} block w-full`}
              placeholder="Ej. Prohibición de ingreso por resolución de la dirección"
            />
          </label>
          <button
            type="submit"
            disabled={busy}
            className="rounded-lg bg-sky-600 px-4 py-2 text-sm font-semibold text-white hover:bg-sky-500 disabled:opacity-60"
          >
            Agregar
          </button>
        </form>
      )}

      {error && <p className="text-sm text-red-400">{error}</p>}
      {notice && <p className="rounded-lg border border-sky-700/40 bg-sky-950/30 p-3 text-xs text-sky-200">{notice}</p>}

      <div className="overflow-hidden rounded-xl border border-slate-800 bg-slate-900/50">
        <table className="w-full text-left text-sm">
          <thead>
            <tr className="border-b border-slate-800 text-slate-500">
              <th className="px-4 py-3 font-medium">Nombre</th>
              <th className="px-4 py-3 font-medium">Categoría</th>
              <th className="px-4 py-3 font-medium">Motivo</th>
              <th className="px-4 py-3 font-medium">Activo</th>
              {isAdmin && <th className="px-4 py-3" />}
            </tr>
          </thead>
          <tbody>
            {faces.map((f) => (
              <tr key={f.id} className="border-b border-slate-800/60">
                <td className="px-4 py-3 text-slate-200">
                  {f.display_name} <span className="font-mono text-xs text-slate-600">{f.frigate_face_name}</span>
                </td>
                <td className="px-4 py-3 text-slate-400">{f.category_label}</td>
                <td className="px-4 py-3 text-slate-400">{f.reason || "—"}</td>
                <td className="px-4 py-3 text-slate-400">{f.active ? "Sí" : "No"}</td>
                {isAdmin && (
                  <td className="px-4 py-3 text-right">
                    <button
                      type="button"
                      onClick={() => setRemoveTarget(f)}
                      className="text-xs text-red-400 hover:text-red-300"
                    >
                      Borrar…
                    </button>
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
        {faces.length === 0 && <p className="px-4 py-6 text-center text-sm text-slate-500">Sin rostros registrados.</p>}
      </div>

      {removeTarget && (
        <form onSubmit={handleRemove} className="space-y-2 rounded-lg border border-red-800/50 bg-red-950/20 p-4">
          <p className="text-sm text-slate-200">
            Borrar a <strong>{removeTarget.display_name}</strong> de la lista. No se puede deshacer.
          </p>
          <input
            required
            value={removeReason}
            onChange={(e) => setRemoveReason(e.target.value)}
            placeholder="Motivo (mín. 5 caracteres)"
            className={`${INPUT} w-full`}
          />
          <div className="flex gap-2">
            <button type="submit" disabled={busy} className="rounded-lg bg-red-700 px-4 py-2 text-sm font-semibold text-white hover:bg-red-600 disabled:opacity-60">
              Borrar definitivamente
            </button>
            <button
              type="button"
              onClick={() => setRemoveTarget(null)}
              className="rounded-lg border border-slate-700 px-4 py-2 text-sm text-slate-300 hover:bg-slate-800"
            >
              Cancelar
            </button>
          </div>
        </form>
      )}
    </div>
  );
}
