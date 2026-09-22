import { useState } from "react";
import { useAuth } from "../context/AuthContext.jsx";
import { disablePushNotifications, enablePushNotifications, isPushSupported } from "../lib/push.js";

export default function SettingsPage() {
  const { token, username, role } = useAuth();
  const [pushStatus, setPushStatus] = useState(null);
  const [busy, setBusy] = useState(false);

  async function handleEnable() {
    setBusy(true);
    setPushStatus(null);
    try {
      await enablePushNotifications(token);
      setPushStatus({ ok: true, message: "Notificaciones push activadas en este navegador." });
    } catch (err) {
      setPushStatus({ ok: false, message: err.message });
    } finally {
      setBusy(false);
    }
  }

  async function handleDisable() {
    setBusy(true);
    setPushStatus(null);
    try {
      await disablePushNotifications(token);
      setPushStatus({ ok: true, message: "Notificaciones push desactivadas." });
    } catch (err) {
      setPushStatus({ ok: false, message: err.message });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="max-w-xl space-y-6">
      <h2 className="text-xl font-semibold text-slate-100">Ajustes</h2>

      <section className="rounded-xl border border-slate-800 bg-slate-900/50 p-5">
        <h3 className="text-sm font-semibold uppercase tracking-wide text-slate-400">Cuenta</h3>
        <dl className="mt-3 grid grid-cols-2 gap-2 text-sm">
          <dt className="text-slate-500">Usuario</dt>
          <dd className="text-slate-200">{username}</dd>
          <dt className="text-slate-500">Rol</dt>
          <dd className="text-slate-200">{role}</dd>
        </dl>
      </section>

      <section className="rounded-xl border border-slate-800 bg-slate-900/50 p-5">
        <h3 className="text-sm font-semibold uppercase tracking-wide text-slate-400">
          Notificaciones push
        </h3>
        <p className="mt-1 text-sm text-slate-500">
          Recibe alertas críticas como notificación del sistema operativo, incluso con el dashboard cerrado.
          Ver <code className="text-slate-400">docs/notificaciones-push.md</code>.
        </p>

        {!isPushSupported() ? (
          <p className="mt-3 text-sm text-amber-400">Este navegador no soporta notificaciones push.</p>
        ) : (
          <div className="mt-3 flex gap-2">
            <button
              onClick={handleEnable}
              disabled={busy}
              className="rounded-lg bg-sky-600 px-4 py-2 text-sm font-semibold text-white hover:bg-sky-500 disabled:opacity-60"
            >
              Activar
            </button>
            <button
              onClick={handleDisable}
              disabled={busy}
              className="rounded-lg border border-slate-700 px-4 py-2 text-sm text-slate-200 hover:bg-slate-800 disabled:opacity-60"
            >
              Desactivar
            </button>
          </div>
        )}

        {pushStatus && (
          <p className={`mt-3 text-sm ${pushStatus.ok ? "text-emerald-400" : "text-red-400"}`}>
            {pushStatus.message}
          </p>
        )}
      </section>
    </div>
  );
}
