import { useEffect, useState } from "react";
import { useAuth } from "../context/AuthContext.jsx";
import { usersApi } from "../lib/api.js";

const ROLES = ["admin", "operator", "viewer"];
const EMPTY_FORM = { username: "", email: "", password: "", role: "viewer" };

export default function UsersPage() {
  const { token, username: myUsername } = useAuth();
  const [users, setUsers] = useState([]);
  const [error, setError] = useState(null);
  const [form, setForm] = useState(EMPTY_FORM);
  const [submitting, setSubmitting] = useState(false);
  const [resetTarget, setResetTarget] = useState(null);
  const [newPassword, setNewPassword] = useState("");

  function reload() {
    return usersApi.list(token).then(setUsers);
  }

  useEffect(() => {
    reload().catch((err) => setError(err.message));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function handleCreate(e) {
    e.preventDefault();
    if (!form.username.trim() || !form.email.trim() || form.password.length < 8) {
      setError("Usuario, email y una contraseña de al menos 8 caracteres son obligatorios.");
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      await usersApi.create(token, { ...form, username: form.username.trim(), email: form.email.trim() });
      setForm(EMPTY_FORM);
      await reload();
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  }

  async function handleRoleChange(user, role) {
    setError(null);
    try {
      await usersApi.update(token, user.id, { role });
      await reload();
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleToggleActive(user) {
    setError(null);
    try {
      await usersApi.update(token, user.id, { is_active: !user.is_active });
      await reload();
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleResetPassword(e) {
    e.preventDefault();
    if (newPassword.length < 8) {
      setError("La contraseña debe tener al menos 8 caracteres.");
      return;
    }
    setError(null);
    try {
      await usersApi.resetPassword(token, resetTarget.id, newPassword);
      setResetTarget(null);
      setNewPassword("");
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleDelete(user) {
    if (!window.confirm(`¿Eliminar el usuario "${user.username}"? No se puede deshacer.`)) return;
    setError(null);
    try {
      await usersApi.remove(token, user.id);
      await reload();
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <div className="space-y-4">
      <div>
        <h2 className="text-xl font-semibold text-slate-100">Usuarios</h2>
        <p className="text-sm text-slate-500">Solo visible para administradores.</p>
      </div>

      <form
        onSubmit={handleCreate}
        className="flex flex-wrap items-end gap-3 rounded-xl border border-slate-800 bg-slate-900/50 p-4"
      >
        <div>
          <label className="block text-xs text-slate-500">Usuario</label>
          <input
            value={form.username}
            onChange={(e) => setForm({ ...form, username: e.target.value })}
            className="mt-1 w-32 rounded-lg border border-slate-700 bg-slate-800/60 px-3 py-2 text-sm text-slate-100 outline-none focus:border-sky-500"
          />
        </div>
        <div>
          <label className="block text-xs text-slate-500">Email</label>
          <input
            type="email"
            value={form.email}
            onChange={(e) => setForm({ ...form, email: e.target.value })}
            className="mt-1 w-48 rounded-lg border border-slate-700 bg-slate-800/60 px-3 py-2 text-sm text-slate-100 outline-none focus:border-sky-500"
          />
        </div>
        <div>
          <label className="block text-xs text-slate-500">Contraseña</label>
          <input
            type="password"
            value={form.password}
            onChange={(e) => setForm({ ...form, password: e.target.value })}
            className="mt-1 w-36 rounded-lg border border-slate-700 bg-slate-800/60 px-3 py-2 text-sm text-slate-100 outline-none focus:border-sky-500"
          />
        </div>
        <div>
          <label className="block text-xs text-slate-500">Rol</label>
          <select
            value={form.role}
            onChange={(e) => setForm({ ...form, role: e.target.value })}
            className="mt-1 rounded-lg border border-slate-700 bg-slate-800/60 px-3 py-2 text-sm text-slate-100 outline-none focus:border-sky-500"
          >
            {ROLES.map((r) => (
              <option key={r} value={r}>
                {r}
              </option>
            ))}
          </select>
        </div>
        <button
          type="submit"
          disabled={submitting}
          className="rounded-lg bg-sky-600 px-4 py-2 text-sm font-semibold text-white hover:bg-sky-500 disabled:opacity-60"
        >
          Crear usuario
        </button>
      </form>

      {error && <p className="text-sm text-red-400">{error}</p>}

      {resetTarget && (
        <form
          onSubmit={handleResetPassword}
          className="flex items-end gap-3 rounded-xl border border-amber-700/40 bg-amber-950/20 p-4"
        >
          <p className="text-sm text-slate-300">
            Nueva contraseña para <span className="font-semibold">{resetTarget.username}</span>:
          </p>
          <input
            type="password"
            value={newPassword}
            onChange={(e) => setNewPassword(e.target.value)}
            className="w-40 rounded-lg border border-slate-700 bg-slate-800/60 px-3 py-2 text-sm text-slate-100 outline-none focus:border-sky-500"
            autoFocus
          />
          <button
            type="submit"
            className="rounded-lg bg-amber-600 px-4 py-2 text-sm font-semibold text-white hover:bg-amber-500"
          >
            Guardar
          </button>
          <button
            type="button"
            onClick={() => {
              setResetTarget(null);
              setNewPassword("");
            }}
            className="text-sm text-slate-400 hover:text-slate-200"
          >
            Cancelar
          </button>
        </form>
      )}

      <div className="overflow-hidden rounded-xl border border-slate-800 bg-slate-900/50">
        <table className="w-full text-left text-sm">
          <thead>
            <tr className="border-b border-slate-800 text-slate-500">
              <th className="px-4 py-3 font-medium">Usuario</th>
              <th className="px-4 py-3 font-medium">Email</th>
              <th className="px-4 py-3 font-medium">Rol</th>
              <th className="px-4 py-3 font-medium">Activo</th>
              <th className="px-4 py-3" />
            </tr>
          </thead>
          <tbody>
            {users.map((u) => {
              const isSelf = u.username === myUsername;
              return (
                <tr key={u.id} className="border-b border-slate-800/60">
                  <td className="px-4 py-3 text-slate-200">
                    {u.username} {isSelf && <span className="text-xs text-slate-500">(tú)</span>}
                  </td>
                  <td className="px-4 py-3 text-slate-400">{u.email}</td>
                  <td className="px-4 py-3">
                    <select
                      value={u.role}
                      onChange={(e) => handleRoleChange(u, e.target.value)}
                      className="rounded border border-slate-700 bg-slate-800/60 px-2 py-1 text-sm text-slate-100 outline-none focus:border-sky-500"
                    >
                      {ROLES.map((r) => (
                        <option key={r} value={r}>
                          {r}
                        </option>
                      ))}
                    </select>
                  </td>
                  <td className="px-4 py-3">
                    <button
                      onClick={() => handleToggleActive(u)}
                      disabled={isSelf}
                      className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${
                        u.is_active
                          ? "bg-emerald-500/15 text-emerald-400"
                          : "bg-slate-500/15 text-slate-400"
                      } disabled:cursor-not-allowed disabled:opacity-60`}
                    >
                      {u.is_active ? "Activo" : "Inactivo"}
                    </button>
                  </td>
                  <td className="flex justify-end gap-3 px-4 py-3 text-right">
                    <button onClick={() => setResetTarget(u)} className="text-sky-400 hover:text-sky-300">
                      Restablecer contraseña
                    </button>
                    <button
                      onClick={() => handleDelete(u)}
                      disabled={isSelf}
                      className="text-red-400 hover:text-red-300 disabled:cursor-not-allowed disabled:opacity-40"
                    >
                      Eliminar
                    </button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
