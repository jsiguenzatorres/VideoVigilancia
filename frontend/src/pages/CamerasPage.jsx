import { useEffect, useState } from "react";
import { useAuth } from "../context/AuthContext.jsx";
import { camerasApi } from "../lib/api.js";

const CAN_MANAGE = ["admin", "operator"];
const CAN_DELETE = ["admin"];

const EMPTY_FORM = {
  frigate_name: "",
  display_name: "",
  location: "",
  weapon_detection_enabled: false,
  audio_risk_enabled: true,
  monitor_after_hours: true,
};

function Checkbox({ checked, onChange, label }) {
  return (
    <label className="flex items-center gap-1.5 text-xs text-slate-300">
      <input type="checkbox" checked={checked} onChange={onChange} className="accent-sky-500" />
      {label}
    </label>
  );
}

export default function CamerasPage() {
  const { token, role } = useAuth();
  const canManage = CAN_MANAGE.includes(role);
  const canDelete = CAN_DELETE.includes(role);

  const [cameras, setCameras] = useState([]);
  const [error, setError] = useState(null);
  const [form, setForm] = useState(EMPTY_FORM);
  const [submitting, setSubmitting] = useState(false);
  const [editingId, setEditingId] = useState(null);
  const [editForm, setEditForm] = useState(null);

  function reload() {
    return camerasApi.list(token).then(setCameras);
  }

  useEffect(() => {
    reload().catch((err) => setError(err.message));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function handleCreate(e) {
    e.preventDefault();
    if (!form.frigate_name.trim() || !form.display_name.trim()) return;
    setSubmitting(true);
    setError(null);
    try {
      await camerasApi.create(token, {
        ...form,
        frigate_name: form.frigate_name.trim(),
        display_name: form.display_name.trim(),
        location: form.location.trim() || null,
      });
      setForm(EMPTY_FORM);
      await reload();
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  }

  function startEdit(camera) {
    setEditingId(camera.id);
    setEditForm({
      display_name: camera.display_name,
      location: camera.location || "",
      weapon_detection_enabled: camera.weapon_detection_enabled,
      audio_risk_enabled: camera.audio_risk_enabled,
      monitor_after_hours: camera.monitor_after_hours !== false,
      enabled: camera.enabled,
    });
  }

  async function saveEdit(cameraId) {
    setSubmitting(true);
    setError(null);
    try {
      await camerasApi.update(token, cameraId, { ...editForm, location: editForm.location.trim() || null });
      setEditingId(null);
      await reload();
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  }

  async function handleDelete(cameraId) {
    if (!window.confirm("¿Eliminar esta cámara? Falla si hay eventos/flota/aforo que la referencian.")) return;
    setError(null);
    try {
      await camerasApi.remove(token, cameraId);
      await reload();
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <div className="space-y-4">
      <div>
        <h2 className="text-xl font-semibold text-slate-100">Cámaras</h2>
        <p className="text-sm text-slate-500">
          Se registran automáticamente según llegan eventos de Frigate — créala aquí antes si quieres
          configurar sus flags desde ya.
        </p>
      </div>

      {canManage && (
        <form
          onSubmit={handleCreate}
          className="flex flex-wrap items-end gap-3 rounded-xl border border-slate-800 bg-slate-900/50 p-4"
        >
          <div>
            <label className="block text-xs text-slate-500">Nombre en Frigate</label>
            <input
              value={form.frigate_name}
              onChange={(e) => setForm({ ...form, frigate_name: e.target.value })}
              placeholder="anden_1"
              className="mt-1 w-36 rounded-lg border border-slate-700 bg-slate-800/60 px-3 py-2 text-sm text-slate-100 outline-none focus:border-sky-500"
            />
          </div>
          <div>
            <label className="block text-xs text-slate-500">Nombre visible</label>
            <input
              value={form.display_name}
              onChange={(e) => setForm({ ...form, display_name: e.target.value })}
              placeholder="Andén 1"
              className="mt-1 w-40 rounded-lg border border-slate-700 bg-slate-800/60 px-3 py-2 text-sm text-slate-100 outline-none focus:border-sky-500"
            />
          </div>
          <div>
            <label className="block text-xs text-slate-500">Ubicación</label>
            <input
              value={form.location}
              onChange={(e) => setForm({ ...form, location: e.target.value })}
              placeholder="Opcional"
              className="mt-1 w-40 rounded-lg border border-slate-700 bg-slate-800/60 px-3 py-2 text-sm text-slate-100 outline-none focus:border-sky-500"
            />
          </div>
          <Checkbox
            checked={form.weapon_detection_enabled}
            onChange={(e) => setForm({ ...form, weapon_detection_enabled: e.target.checked })}
            label="Detección de armas"
          />
          <Checkbox
            checked={form.audio_risk_enabled}
            onChange={(e) => setForm({ ...form, audio_risk_enabled: e.target.checked })}
            label="Audio de riesgo"
          />
          <Checkbox
            checked={form.monitor_after_hours}
            onChange={(e) => setForm({ ...form, monitor_after_hours: e.target.checked })}
            label="Vigilar fuera de horario"
          />
          <button
            type="submit"
            disabled={submitting}
            className="rounded-lg bg-sky-600 px-4 py-2 text-sm font-semibold text-white hover:bg-sky-500 disabled:opacity-60"
          >
            Crear
          </button>
        </form>
      )}

      {canManage && (
        <p className="text-xs text-slate-500">
          Desmárcala en cámaras de 24 h (cajero, patio de buses) para que no alerten fuera de horario.
        </p>
      )}

      {error && <p className="text-sm text-red-400">{error}</p>}

      <div className="overflow-hidden rounded-xl border border-slate-800 bg-slate-900/50">
        <table className="w-full text-left text-sm">
          <thead>
            <tr className="border-b border-slate-800 text-slate-500">
              <th className="px-4 py-3 font-medium">Nombre (Frigate)</th>
              <th className="px-4 py-3 font-medium">Nombre visible</th>
              <th className="px-4 py-3 font-medium">Ubicación</th>
              <th className="px-4 py-3 font-medium">Detección de armas</th>
              <th className="px-4 py-3 font-medium">Audio de riesgo</th>
              <th className="px-4 py-3 font-medium">Fuera de horario</th>
              <th className="px-4 py-3 font-medium">Estado</th>
              {canManage && <th className="px-4 py-3" />}
            </tr>
          </thead>
          <tbody>
            {cameras.map((c) =>
              editingId === c.id ? (
                <tr key={c.id} className="border-b border-slate-800/60 bg-slate-800/20">
                  <td className="px-4 py-3 font-mono text-xs text-slate-500">{c.frigate_name}</td>
                  <td className="px-4 py-3">
                    <input
                      value={editForm.display_name}
                      onChange={(e) => setEditForm({ ...editForm, display_name: e.target.value })}
                      className="w-32 rounded border border-slate-700 bg-slate-800/60 px-2 py-1 text-sm text-slate-100 outline-none focus:border-sky-500"
                    />
                  </td>
                  <td className="px-4 py-3">
                    <input
                      value={editForm.location}
                      onChange={(e) => setEditForm({ ...editForm, location: e.target.value })}
                      className="w-32 rounded border border-slate-700 bg-slate-800/60 px-2 py-1 text-sm text-slate-100 outline-none focus:border-sky-500"
                    />
                  </td>
                  <td className="px-4 py-3">
                    <Checkbox
                      checked={editForm.weapon_detection_enabled}
                      onChange={(e) => setEditForm({ ...editForm, weapon_detection_enabled: e.target.checked })}
                      label=""
                    />
                  </td>
                  <td className="px-4 py-3">
                    <Checkbox
                      checked={editForm.audio_risk_enabled}
                      onChange={(e) => setEditForm({ ...editForm, audio_risk_enabled: e.target.checked })}
                      label=""
                    />
                  </td>
                  <td className="px-4 py-3">
                    <Checkbox
                      checked={editForm.monitor_after_hours}
                      onChange={(e) => setEditForm({ ...editForm, monitor_after_hours: e.target.checked })}
                      label=""
                    />
                  </td>
                  <td className="px-4 py-3">
                    <Checkbox
                      checked={editForm.enabled}
                      onChange={(e) => setEditForm({ ...editForm, enabled: e.target.checked })}
                      label="Activa"
                    />
                  </td>
                  <td className="flex gap-2 px-4 py-3 text-right">
                    <button
                      onClick={() => saveEdit(c.id)}
                      disabled={submitting}
                      className="text-emerald-400 hover:text-emerald-300"
                    >
                      Guardar
                    </button>
                    <button onClick={() => setEditingId(null)} className="text-slate-400 hover:text-slate-200">
                      Cancelar
                    </button>
                  </td>
                </tr>
              ) : (
                <tr key={c.id} className="border-b border-slate-800/60">
                  <td className="px-4 py-3 font-mono text-xs text-slate-300">{c.frigate_name}</td>
                  <td className="px-4 py-3 text-slate-200">{c.display_name}</td>
                  <td className="px-4 py-3 text-slate-400">{c.location || "—"}</td>
                  <td className="px-4 py-3 text-slate-400">{c.weapon_detection_enabled ? "Sí" : "No"}</td>
                  <td className="px-4 py-3 text-slate-400">{c.audio_risk_enabled ? "Sí" : "No"}</td>
                  <td className="px-4 py-3 text-slate-400">{c.monitor_after_hours !== false ? "Sí" : "No"}</td>
                  <td className="px-4 py-3 text-slate-400">{c.enabled ? "Activa" : "Inactiva"}</td>
                  {canManage && (
                    <td className="flex justify-end gap-3 px-4 py-3 text-right">
                      <button onClick={() => startEdit(c)} className="text-sky-400 hover:text-sky-300">
                        Editar
                      </button>
                      {canDelete && (
                        <button onClick={() => handleDelete(c.id)} className="text-red-400 hover:text-red-300">
                          Eliminar
                        </button>
                      )}
                    </td>
                  )}
                </tr>
              )
            )}
          </tbody>
        </table>
        {cameras.length === 0 && (
          <p className="px-4 py-6 text-center text-sm text-slate-500">
            Sin cámaras todavía — aparecen aquí en cuanto llegue el primer evento de cada una, o créala arriba.
          </p>
        )}
      </div>
    </div>
  );
}
