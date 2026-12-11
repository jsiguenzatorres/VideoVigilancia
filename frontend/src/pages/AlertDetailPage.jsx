import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import SeverityBadge from "../components/SeverityBadge.jsx";
import StatusBadge from "../components/StatusBadge.jsx";
import { useAuth } from "../context/AuthContext.jsx";
import { alertsApi } from "../lib/api.js";

const CAN_MANAGE = ["admin", "operator"];

export default function AlertDetailPage() {
  const { alertId } = useParams();
  const { token, role } = useAuth();
  const canManage = CAN_MANAGE.includes(role);

  const [alert, setAlert] = useState(null);
  const [notes, setNotes] = useState([]);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [noteText, setNoteText] = useState("");
  const [resolveNote, setResolveNote] = useState("");
  const [exportResult, setExportResult] = useState(null);
  const [feedback, setFeedback] = useState(null);
  const [falseReason, setFalseReason] = useState("");
  const [markingFalse, setMarkingFalse] = useState(false);

  async function reload() {
    const [alertData, notesData, feedbackData] = await Promise.all([
      alertsApi.get(token, alertId),
      alertsApi.listNotes(token, alertId),
      alertsApi.getFeedback(token, alertId),
    ]);
    setAlert(alertData);
    setNotes(notesData);
    setFeedback(feedbackData);
  }

  useEffect(() => {
    reload().catch((err) => setError(err.message));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [alertId]);

  async function withBusy(fn) {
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

  function handleAcknowledge() {
    withBusy(() => alertsApi.acknowledge(token, alertId));
  }

  function handleAddNote(e) {
    e.preventDefault();
    if (!noteText.trim()) return;
    withBusy(async () => {
      await alertsApi.addNote(token, alertId, noteText.trim());
      setNoteText("");
    });
  }

  function handleResolve(e) {
    e.preventDefault();
    if (!resolveNote.trim()) return;
    withBusy(async () => {
      await alertsApi.resolve(token, alertId, resolveNote.trim());
      setResolveNote("");
    });
  }

  function handleFalse(e) {
    e.preventDefault();
    withBusy(async () => {
      await alertsApi.setFeedback(token, alertId, "false_positive", falseReason.trim());
      setFalseReason("");
      setMarkingFalse(false);
    });
  }

  function handleConfirmed() {
    withBusy(() => alertsApi.setFeedback(token, alertId, "confirmed", null));
  }

  async function handleExport() {
    setBusy(true);
    setError(null);
    try {
      const result = await alertsApi.exportReport(token, alertId);
      setExportResult(result);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  if (error && !alert) {
    return <p className="text-sm text-red-400">{error}</p>;
  }
  if (!alert) {
    return <p className="text-sm text-slate-500">Cargando…</p>;
  }

  return (
    <div className="max-w-3xl space-y-6">
      <Link to="/alertas" className="text-sm text-sky-400 hover:text-sky-300">
        ← Volver a alertas
      </Link>

      <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-5">
        <div className="flex items-start justify-between">
          <div>
            <h2 className="text-lg font-semibold text-slate-100">{alert.rule_triggered}</h2>
            <p className="mt-1 text-sm text-slate-500">{new Date(alert.created_at).toLocaleString()}</p>
          </div>
          <div className="flex gap-2">
            <SeverityBadge severity={alert.severity} />
            <StatusBadge status={alert.status} />
          </div>
        </div>

        <dl className="mt-4 grid grid-cols-2 gap-3 text-sm">
          <div>
            <dt className="text-slate-500">Canales notificados</dt>
            <dd className="text-slate-200">
              {alert.channels_notified?.length ? alert.channels_notified.join(", ") : "Ninguno"}
            </dd>
          </div>
          <div>
            <dt className="text-slate-500">Reconocida por</dt>
            <dd className="text-slate-200">
              {alert.acknowledged_at ? new Date(alert.acknowledged_at).toLocaleString() : "Sin reconocer"}
            </dd>
          </div>
        </dl>

        {canManage && alert.status === "pending" && (
          <button
            onClick={handleAcknowledge}
            disabled={busy}
            className="mt-4 rounded-lg bg-sky-600 px-4 py-2 text-sm font-semibold text-white hover:bg-sky-500 disabled:opacity-60"
          >
            Reconocer alerta
          </button>
        )}
      </div>

      <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-5">
        <h3 className="text-sm font-semibold uppercase tracking-wide text-slate-400">¿Fue una falsa alerta?</h3>
        <p className="mt-1 text-xs text-slate-500">
          Tu veredicto alimenta el informe de falsas alertas por regla (Informes) y sirve para ajustar la regla.
        </p>
        {feedback && (
          <p className={`mt-3 text-sm ${feedback.verdict === "false_positive" ? "text-amber-300" : "text-emerald-300"}`}>
            {feedback.verdict === "false_positive" ? "Marcada como falsa" : "Confirmada como real"} por {feedback.marked_by}
            {feedback.reason ? `: ${feedback.reason}` : ""}
          </p>
        )}
        {canManage && !markingFalse && (
          <div className="mt-3 flex gap-2">
            <button
              type="button"
              onClick={() => setMarkingFalse(true)}
              disabled={busy}
              className="rounded-lg border border-amber-600/60 px-4 py-2 text-sm font-medium text-amber-300 hover:bg-amber-950/40 disabled:opacity-60"
            >
              Marcar como falsa
            </button>
            <button
              type="button"
              onClick={handleConfirmed}
              disabled={busy}
              className="rounded-lg border border-emerald-600/60 px-4 py-2 text-sm font-medium text-emerald-300 hover:bg-emerald-950/40 disabled:opacity-60"
            >
              Confirmar como real
            </button>
          </div>
        )}
        {canManage && markingFalse && (
          <form onSubmit={handleFalse} className="mt-3 flex gap-2">
            <input
              required
              value={falseReason}
              onChange={(e) => setFalseReason(e.target.value)}
              placeholder="¿Qué la causó? Ej. sombra de un árbol, cámara movida por el viento"
              className="flex-1 rounded-lg border border-slate-700 bg-slate-800/60 px-3 py-2 text-sm text-slate-100 outline-none focus:border-sky-500"
            />
            <button type="submit" disabled={busy} className="rounded-lg bg-amber-600 px-4 py-2 text-sm font-semibold text-white hover:bg-amber-500 disabled:opacity-60">
              Guardar
            </button>
            <button type="button" onClick={() => setMarkingFalse(false)} className="rounded-lg border border-slate-700 px-4 py-2 text-sm text-slate-300 hover:bg-slate-800">
              Cancelar
            </button>
          </form>
        )}
      </div>

      <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-5">
        <h3 className="text-sm font-semibold uppercase tracking-wide text-slate-400">Bitácora</h3>
        <ul className="mt-3 space-y-3">
          {notes.map((n) => (
            <li key={n.id} className="rounded-lg border border-slate-800 bg-slate-950/40 p-3 text-sm">
              <p className="text-slate-200">{n.note}</p>
              <p className="mt-1 text-xs text-slate-500">{new Date(n.created_at).toLocaleString()}</p>
            </li>
          ))}
          {notes.length === 0 && <p className="text-sm text-slate-500">Sin notas todavía.</p>}
        </ul>

        {canManage && (
          <form onSubmit={handleAddNote} className="mt-4 flex gap-2">
            <input
              value={noteText}
              onChange={(e) => setNoteText(e.target.value)}
              placeholder="Agregar nota a la bitácora…"
              className="flex-1 rounded-lg border border-slate-700 bg-slate-800/60 px-3 py-2 text-sm text-slate-100 outline-none focus:border-sky-500"
            />
            <button
              type="submit"
              disabled={busy}
              className="rounded-lg border border-slate-700 px-4 py-2 text-sm font-medium text-slate-200 hover:bg-slate-800 disabled:opacity-60"
            >
              Agregar
            </button>
          </form>
        )}
      </div>

      {canManage && alert.status !== "resolved" && (
        <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-5">
          <h3 className="text-sm font-semibold uppercase tracking-wide text-slate-400">Cerrar incidente</h3>
          <p className="mt-1 text-xs text-slate-500">
            Describe qué se hizo — queda registrado en la bitácora como el motivo de la resolución.
          </p>
          <form onSubmit={handleResolve} className="mt-3 flex gap-2">
            <input
              value={resolveNote}
              onChange={(e) => setResolveNote(e.target.value)}
              placeholder="Ej. Falsa alarma, verificado en sitio por seguridad."
              className="flex-1 rounded-lg border border-slate-700 bg-slate-800/60 px-3 py-2 text-sm text-slate-100 outline-none focus:border-sky-500"
            />
            <button
              type="submit"
              disabled={busy}
              className="rounded-lg bg-emerald-600 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-500 disabled:opacity-60"
            >
              Resolver
            </button>
          </form>
        </div>
      )}

      {canManage && (
        <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-5">
          <h3 className="text-sm font-semibold uppercase tracking-wide text-slate-400">
            Informe de incidente
          </h3>
          <p className="mt-1 text-xs text-slate-500">
            Genera un informe con hash SHA-256 de integridad — para entregar a autoridades.
          </p>
          <button
            onClick={handleExport}
            disabled={busy}
            className="mt-3 rounded-lg border border-slate-700 px-4 py-2 text-sm font-medium text-slate-200 hover:bg-slate-800 disabled:opacity-60"
          >
            Exportar informe
          </button>
          {exportResult && (
            <div className="mt-3 space-y-2 rounded-lg border border-slate-800 bg-slate-950/60 p-3 text-xs">
              <p className="text-slate-400">
                Exportado por <span className="text-slate-200">{exportResult.exported_by}</span> el{" "}
                {new Date(exportResult.exported_at).toLocaleString()}
              </p>
              <p className="break-all font-mono text-slate-300">SHA-256: {exportResult.integrity_sha256}</p>
              <pre className="max-h-64 overflow-auto rounded bg-slate-900 p-2 text-slate-400">
                {JSON.stringify(exportResult.report, null, 2)}
              </pre>
            </div>
          )}
        </div>
      )}

      {error && <p className="text-sm text-red-400">{error}</p>}
    </div>
  );
}
