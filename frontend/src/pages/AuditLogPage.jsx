import { Fragment, useEffect, useState } from "react";
import { useAuth } from "../context/AuthContext.jsx";
import HoursSummary from "../components/HoursSummary.jsx";
import { auditApi } from "../lib/api.js";

const PAGE_SIZE = 50;

const ACTIONS = {
  "rule.enabled": { label: "Alerta activada", style: "text-emerald-400" },
  "rule.disabled": { label: "Alerta desactivada", style: "text-amber-400" },
  "profile.applied": { label: "Perfil aplicado", style: "text-sky-400" },
  "hours.updated": { label: "Horario modificado", style: "text-sky-400" },
  "hours.cleared": { label: "Horario eliminado", style: "text-amber-400" },
  "camera.updated": { label: "Cámara modificada", style: "text-sky-400" },
};

const CAMERA_FIELDS = {
  display_name: "Nombre visible",
  location: "Ubicación",
  weapon_detection_enabled: "Detección de armas",
  audio_risk_enabled: "Audio de riesgo",
  monitor_after_hours: "Vigilar fuera de horario",
  enabled: "Activa",
};

function targetLabel(target) {
  if (target === "site:profile") return "Tipo de organización";
  if (target === "site:hours") return "Horario de operación";
  if (target.startsWith("camera:")) return target.slice("camera:".length);
  return target.startsWith("rule:") ? target.slice("rule:".length) : target;
}

function formatFieldValue(value) {
  if (value === true) return "Sí";
  if (value === false) return "No";
  if (value === null || value === undefined || value === "") return "—";
  return String(value);
}

// old_value/new_value de camera.updated traen solo los campos que cambiaron.
function CameraChanges({ oldValue, newValue }) {
  const fields = [...new Set([...Object.keys(oldValue || {}), ...Object.keys(newValue || {})])];
  if (fields.length === 0) return <p className="text-xs text-slate-500">Sin campos registrados.</p>;
  return (
    <ul className="space-y-1">
      {fields.map((f) => (
        <li key={f} className="text-xs text-slate-400">
          <span className="text-slate-300">{CAMERA_FIELDS[f] || f}:</span>{" "}
          <span className="font-mono text-slate-300">{formatFieldValue(oldValue?.[f])}</span> →{" "}
          <span className="font-mono text-slate-300">{formatFieldValue(newValue?.[f])}</span>
        </li>
      ))}
    </ul>
  );
}

function shortHash(hash) {
  return hash ? `${hash.slice(0, 12)}…${hash.slice(-6)}` : "—";
}

function RuleList({ label, names, style }) {
  if (!names || names.length === 0) return null;
  return (
    <p className="text-xs text-slate-400">
      <span className={style}>
        {label} ({names.length}):
      </span>{" "}
      <span className="font-mono">{names.join(", ")}</span>
    </p>
  );
}

function EntryDetail({ entry }) {
  const isProfile = entry.action === "profile.applied";
  const isHours = entry.action === "hours.updated" || entry.action === "hours.cleared";
  const isCamera = entry.action === "camera.updated";
  return (
    <div className="space-y-2">
      {isHours ? (
        <div className="grid gap-3 sm:grid-cols-2">
          <div>
            <p className="text-xs text-slate-500">Antes</p>
            <HoursSummary config={entry.old_value ? { configured: true, ...entry.old_value } : null} />
          </div>
          <div>
            <p className="text-xs text-slate-500">Después</p>
            <HoursSummary config={entry.new_value ? { configured: true, ...entry.new_value } : null} />
          </div>
        </div>
      ) : isCamera ? (
        <CameraChanges oldValue={entry.old_value} newValue={entry.new_value} />
      ) : isProfile ? (
        <>
          <p className="text-xs text-slate-400">
            Tipo anterior:{" "}
            <span className="font-mono text-slate-300">{entry.old_value?.business_type ?? "ninguno"}</span> → nuevo:{" "}
            <span className="font-mono text-slate-300">{entry.new_value?.business_type ?? "—"}</span>
          </p>
          <RuleList label="Activadas" names={entry.new_value?.enabled} style="text-emerald-400" />
          <RuleList label="Desactivadas" names={entry.new_value?.disabled} style="text-amber-400" />
        </>
      ) : (
        <div className="grid gap-3 sm:grid-cols-2">
          <div>
            <p className="text-xs text-slate-500">Antes</p>
            <pre className="font-mono text-xs text-slate-300">{JSON.stringify(entry.old_value, null, 2) ?? "—"}</pre>
          </div>
          <div>
            <p className="text-xs text-slate-500">Después</p>
            <pre className="font-mono text-xs text-slate-300">{JSON.stringify(entry.new_value, null, 2) ?? "—"}</pre>
          </div>
        </div>
      )}
      <p className="break-all text-xs text-slate-500">
        Hash de la entrada: <span className="font-mono text-slate-400">{entry.entry_hash}</span>
      </p>
      <p className="break-all text-xs text-slate-500">
        Hash anterior: <span className="font-mono text-slate-400">{entry.prev_hash}</span>
      </p>
    </div>
  );
}

export default function AuditLogPage() {
  const { token } = useAuth();
  const [entries, setEntries] = useState([]);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(true);
  const [hasMore, setHasMore] = useState(false);
  const [action, setAction] = useState("");
  const [expandedId, setExpandedId] = useState(null);
  const [verifying, setVerifying] = useState(false);
  const [verification, setVerification] = useState(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    setExpandedId(null);
    auditApi
      .list(token, { limit: PAGE_SIZE, offset: 0, action })
      .then((rows) => {
        if (cancelled) return;
        setEntries(rows);
        setHasMore(rows.length === PAGE_SIZE);
      })
      .catch((err) => !cancelled && setError(err.message))
      .finally(() => !cancelled && setLoading(false));
    return () => {
      cancelled = true;
    };
  }, [token, action]);

  async function handleLoadMore() {
    setLoading(true);
    setError(null);
    try {
      const rows = await auditApi.list(token, { limit: PAGE_SIZE, offset: entries.length, action });
      setEntries((prev) => [...prev, ...rows]);
      setHasMore(rows.length === PAGE_SIZE);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  async function handleVerify() {
    setVerifying(true);
    setVerification(null);
    setError(null);
    try {
      setVerification(await auditApi.verify(token));
    } catch (err) {
      setError(err.message);
    } finally {
      setVerifying(false);
    }
  }

  return (
    <div className="space-y-4">
      <div>
        <h2 className="text-xl font-semibold text-slate-100">Bitácora de cambios</h2>
        <p className="text-sm text-slate-500">
          Registro protegido: cada entrada está encadenada con la anterior mediante HMAC; no se puede editar ni borrar
          sin que la verificación lo detecte.
        </p>
      </div>

      <div className="flex flex-wrap items-center gap-3 rounded-xl border border-slate-800 bg-slate-900/50 p-4">
        <button
          type="button"
          onClick={handleVerify}
          disabled={verifying}
          className="rounded-lg bg-sky-600 px-4 py-2 text-sm font-semibold text-white hover:bg-sky-500 disabled:opacity-60"
        >
          {verifying ? "Verificando…" : "Verificar integridad"}
        </button>

        {verification &&
          (verification.ok ? (
            <p className="rounded-lg border border-emerald-500/40 bg-emerald-500/15 px-3 py-2 text-sm text-emerald-400">
              Íntegra: {verification.entries} entradas verificadas
              {verification.head_hash && (
                <>
                  {" "}
                  <span className="text-emerald-300/70">· hash de cabeza</span>{" "}
                  <span className="font-mono text-xs" title={verification.head_hash}>
                    {shortHash(verification.head_hash)}
                  </span>
                </>
              )}
            </p>
          ) : (
            <p className="rounded-lg border border-red-500/40 bg-red-500/15 px-3 py-2 text-sm text-red-400">
              Cadena alterada
              {verification.first_invalid_id != null && ` en la entrada #${verification.first_invalid_id}`}
              {verification.detail && `: ${verification.detail}`}
            </p>
          ))}
      </div>

      <div className="flex items-center gap-2">
        <label htmlFor="audit-action" className="text-xs text-slate-500">
          Acción
        </label>
        <select
          id="audit-action"
          value={action}
          onChange={(e) => setAction(e.target.value)}
          className="rounded-lg border border-slate-700 bg-slate-800/60 px-3 py-2 text-sm text-slate-100 outline-none focus:border-sky-500"
        >
          <option value="">Todas</option>
          {Object.entries(ACTIONS).map(([id, a]) => (
            <option key={id} value={id}>
              {a.label}
            </option>
          ))}
        </select>
      </div>

      {error && <p className="text-sm text-red-400">{error}</p>}

      <div className="overflow-hidden rounded-xl border border-slate-800 bg-slate-900/50">
        <table className="w-full text-left text-sm">
          <thead>
            <tr className="border-b border-slate-800 text-slate-500">
              <th className="px-4 py-3 font-medium">Fecha</th>
              <th className="px-4 py-3 font-medium">Usuario</th>
              <th className="px-4 py-3 font-medium">Acción</th>
              <th className="px-4 py-3 font-medium">Objetivo</th>
              <th className="px-4 py-3 font-medium">Motivo</th>
              <th className="px-4 py-3" />
            </tr>
          </thead>
          <tbody>
            {entries.map((e) => {
              const meta = ACTIONS[e.action];
              const expanded = expandedId === e.id;
              return (
                <Fragment key={e.id}>
                  <tr className="border-b border-slate-800/60">
                    <td className="px-4 py-3 text-slate-300">{new Date(e.created_at).toLocaleString()}</td>
                    <td className="px-4 py-3 text-slate-200">{e.actor_username}</td>
                    <td className={`px-4 py-3 font-medium ${meta?.style || "text-slate-300"}`}>
                      {meta?.label || e.action}
                    </td>
                    <td className="px-4 py-3 font-mono text-xs text-slate-300">{targetLabel(e.target)}</td>
                    <td className="px-4 py-3 text-slate-400">{e.reason || "—"}</td>
                    <td className="px-4 py-3 text-right">
                      <button
                        type="button"
                        aria-expanded={expanded}
                        onClick={() => setExpandedId(expanded ? null : e.id)}
                        className="text-sky-400 hover:text-sky-300"
                      >
                        {expanded ? "Ocultar" : "Detalle"}
                      </button>
                    </td>
                  </tr>
                  {expanded && (
                    <tr className="border-b border-slate-800/60 bg-slate-800/20">
                      <td colSpan={6} className="px-4 py-3">
                        <EntryDetail entry={e} />
                      </td>
                    </tr>
                  )}
                </Fragment>
              );
            })}
          </tbody>
        </table>
        {!loading && entries.length === 0 && (
          <p className="px-4 py-6 text-center text-sm text-slate-500">Sin cambios registrados todavía.</p>
        )}
        {loading && entries.length === 0 && (
          <p className="px-4 py-6 text-center text-sm text-slate-500">Cargando…</p>
        )}
      </div>

      {hasMore && (
        <div className="text-center">
          <button
            type="button"
            onClick={handleLoadMore}
            disabled={loading}
            className="rounded-lg border border-slate-700 px-4 py-2 text-sm text-slate-300 transition hover:bg-slate-800 disabled:opacity-60"
          >
            {loading ? "Cargando…" : "Cargar más"}
          </button>
        </div>
      )}
    </div>
  );
}
