import { Link } from "react-router-dom";
import SeverityBadge from "./SeverityBadge.jsx";
import { useLiveAlerts } from "../context/LiveAlertsContext.jsx";

/** Notificaciones emergentes para alertas que llegan mientras el operador
 * está viendo cualquier pantalla — complementa (no reemplaza) las
 * notificaciones push del sistema operativo, ver docs/notificaciones-push.md. */
export default function ToastStack() {
  const { toasts, dismissToast } = useLiveAlerts();

  if (toasts.length === 0) return null;

  return (
    <div className="fixed right-4 top-4 z-50 flex w-80 flex-col gap-2">
      {toasts.map(({ id, alert }) => (
        <div
          key={id}
          className="animate-in slide-in-from-right rounded-lg border border-slate-700 bg-slate-900/95 p-3 shadow-2xl backdrop-blur"
        >
          <div className="flex items-start justify-between gap-2">
            <SeverityBadge severity={alert.severity} />
            <button
              type="button"
              onClick={() => dismissToast(id)}
              className="text-slate-500 hover:text-slate-300"
              aria-label="Cerrar"
            >
              ✕
            </button>
          </div>
          <p className="mt-2 text-sm font-medium text-slate-100">{alert.description}</p>
          <p className="mt-1 text-xs text-slate-400">Cámara: {alert.camera}</p>
          {alert.alert_id && (
            <Link
              to={`/alertas/${alert.alert_id}`}
              onClick={() => dismissToast(id)}
              className="mt-2 inline-block text-xs font-semibold text-sky-400 hover:text-sky-300"
            >
              Ver detalle →
            </Link>
          )}
        </div>
      ))}
    </div>
  );
}
