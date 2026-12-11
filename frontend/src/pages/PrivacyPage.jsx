import { useEffect, useState } from "react";
import { useAuth } from "../context/AuthContext.jsx";
import { privacyApi, retentionApi } from "../lib/api.js";

const INPUT =
  "mt-1 w-full rounded-lg border border-slate-700 bg-slate-800/60 px-3 py-2 text-sm text-slate-100 outline-none focus:border-sky-500";
const EMPTY_FORM = {
  purpose: "",
  legal_basis: "",
  legal_basis_detail: "",
  responsible: "",
  retention_days: 30,
  legal_review_confirmed: false,
};

function Field({ label, hint, children }) {
  return (
    <label className="block text-xs text-slate-500">
      {label}
      {children}
      {hint && <span className="mt-1 block text-[11px] text-slate-600">{hint}</span>}
    </label>
  );
}

function FeatureCard({ feature, legalBases, isAdmin, onChanged }) {
  const { token } = useAuth();
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState(EMPTY_FORM);
  const [offReason, setOffReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState(null);

  async function submit(e, body) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const out = await privacyApi.setFeature(token, feature.feature, body);
      setNotice(out.frigate_action_required);
      setOpen(false);
      setOffReason("");
      await onChanged();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-5">
      <div className="flex items-start justify-between gap-3">
        <div>
          <h3 className="font-semibold text-slate-100">{feature.label}</h3>
          <p className="text-xs text-slate-500">Dato sensible: {feature.sensitive}</p>
        </div>
        <span
          className={`rounded-full border px-2.5 py-0.5 text-xs font-medium ${
            feature.enabled
              ? "border-amber-500/40 bg-amber-500/15 text-amber-300"
              : "border-slate-600 bg-slate-700/30 text-slate-300"
          }`}
        >
          {feature.enabled ? "Registrado como activo" : "Apagado"}
        </span>
      </div>

      {feature.enabled && (
        <dl className="mt-4 grid grid-cols-2 gap-3 text-sm">
          <div className="col-span-2">
            <dt className="text-slate-500">Finalidad</dt>
            <dd className="text-slate-200">{feature.purpose}</dd>
          </div>
          <div>
            <dt className="text-slate-500">Base legal declarada</dt>
            <dd className="text-slate-200">{legalBases[feature.legal_basis] || feature.legal_basis}</dd>
          </div>
          <div>
            <dt className="text-slate-500">Responsable</dt>
            <dd className="text-slate-200">{feature.responsible}</dd>
          </div>
          <div className="col-span-2">
            <dt className="text-slate-500">Detalle de la base legal</dt>
            <dd className="text-slate-200">{feature.legal_basis_detail}</dd>
          </div>
          <div>
            <dt className="text-slate-500">Retención</dt>
            <dd className="text-slate-200">{feature.retention_days} días</dd>
          </div>
          <div>
            <dt className="text-slate-500">Activado por</dt>
            <dd className="text-slate-200">
              {feature.activated_by} · {feature.activated_at && new Date(feature.activated_at).toLocaleDateString()}
            </dd>
          </div>
        </dl>
      )}

      {notice && (
        <p className="mt-4 rounded-lg border border-sky-700/40 bg-sky-950/30 p-3 text-xs text-sky-200">{notice}</p>
      )}
      {error && <p className="mt-3 text-sm text-red-400">{error}</p>}

      {isAdmin && !feature.enabled && !open && (
        <button
          type="button"
          onClick={() => setOpen(true)}
          className="mt-4 rounded-lg bg-sky-600 px-4 py-2 text-sm font-semibold text-white hover:bg-sky-500"
        >
          Activar con asistente…
        </button>
      )}

      {isAdmin && open && (
        <form
          onSubmit={(e) => submit(e, { enabled: true, ...form, retention_days: Number(form.retention_days) })}
          className="mt-4 space-y-3 rounded-lg border border-slate-700 bg-slate-950/40 p-4"
        >
          <p className="text-xs text-slate-400">
            Para encenderlo hay que dejar por escrito para qué se usa y con qué base legal. Todo queda en la bitácora.
          </p>
          <Field label="Finalidad concreta (mín. 20 caracteres)">
            <textarea
              required
              rows={2}
              value={form.purpose}
              onChange={(e) => setForm({ ...form, purpose: e.target.value })}
              className={INPUT}
              placeholder="Ej. Avisar si entra un vehículo no autorizado al andén 3."
            />
          </Field>
          <Field label="Base legal">
            <select
              required
              value={form.legal_basis}
              onChange={(e) => setForm({ ...form, legal_basis: e.target.value })}
              className={INPUT}
            >
              <option value="">Elige…</option>
              {Object.entries(legalBases).map(([key, label]) => (
                <option key={key} value={key}>
                  {label}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Explica la base legal elegida (mín. 20 caracteres)">
            <textarea
              required
              rows={2}
              value={form.legal_basis_detail}
              onChange={(e) => setForm({ ...form, legal_basis_detail: e.target.value })}
              className={INPUT}
            />
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Responsable del tratamiento">
              <input
                required
                value={form.responsible}
                onChange={(e) => setForm({ ...form, responsible: e.target.value })}
                className={INPUT}
                placeholder="Nombre o cargo"
              />
            </Field>
            <Field label="Días de retención (1 a 365)">
              <input
                required
                type="number"
                min={1}
                max={365}
                value={form.retention_days}
                onChange={(e) => setForm({ ...form, retention_days: e.target.value })}
                className={INPUT}
              />
            </Field>
          </div>
          <label className="flex items-start gap-2 text-sm text-slate-300">
            <input
              type="checkbox"
              checked={form.legal_review_confirmed}
              onChange={(e) => setForm({ ...form, legal_review_confirmed: e.target.checked })}
              className="mt-1"
            />
            Confirmo que la base legal fue revisada con asesoría legal local. Este sistema no la sustituye.
          </label>
          <div className="flex gap-2">
            <button
              type="submit"
              disabled={busy}
              className="rounded-lg bg-sky-600 px-4 py-2 text-sm font-semibold text-white hover:bg-sky-500 disabled:opacity-60"
            >
              Registrar y activar
            </button>
            <button
              type="button"
              onClick={() => setOpen(false)}
              className="rounded-lg border border-slate-700 px-4 py-2 text-sm text-slate-300 hover:bg-slate-800"
            >
              Cancelar
            </button>
          </div>
        </form>
      )}

      {isAdmin && feature.enabled && (
        <form onSubmit={(e) => submit(e, { enabled: false, reason: offReason })} className="mt-4 flex gap-2">
          <input
            required
            value={offReason}
            onChange={(e) => setOffReason(e.target.value)}
            placeholder="Motivo para desactivar (mín. 5 caracteres)"
            className="flex-1 rounded-lg border border-slate-700 bg-slate-800/60 px-3 py-2 text-sm text-slate-100 outline-none focus:border-sky-500"
          />
          <button
            type="submit"
            disabled={busy}
            className="rounded-lg border border-red-700/60 px-4 py-2 text-sm font-medium text-red-300 hover:bg-red-950/40 disabled:opacity-60"
          >
            Desactivar
          </button>
        </form>
      )}
    </div>
  );
}

function PendingText({ pending }) {
  const total = Object.values(pending).reduce((a, b) => a + b, 0);
  if (total === 0) return <span className="text-slate-500">Nada vencido</span>;
  return <span className="text-amber-300">{total} registro(s) vencido(s) por purgar</span>;
}

function RetentionRow({ item, isAdmin, onChanged }) {
  const { token } = useAuth();
  const [days, setDays] = useState(item.days);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const dirty = Number(days) !== item.days;

  async function save(e) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await retentionApi.set(token, item.data_type, Number(days), reason);
      setReason("");
      await onChanged();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <tr className="border-b border-slate-800/60 align-top">
      <td className="px-4 py-3">
        <p className="text-slate-200">{item.label}</p>
        <p className="text-xs text-slate-500">{item.covers}</p>
        {item.personal && <p className="text-xs text-amber-400/80">Dato personal</p>}
      </td>
      <td className="px-4 py-3">
        {isAdmin ? (
          <form onSubmit={save} className="space-y-2">
            <div className="flex items-center gap-2">
              <input
                type="number"
                min={1}
                value={days}
                onChange={(e) => setDays(e.target.value)}
                className="w-24 rounded-lg border border-slate-700 bg-slate-800/60 px-2 py-1.5 text-sm text-slate-100 outline-none focus:border-sky-500"
              />
              <span className="text-xs text-slate-500">días {item.is_default && "(valor inicial)"}</span>
            </div>
            {dirty && (
              <div className="flex gap-2">
                <input
                  required
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                  placeholder="Motivo del cambio"
                  className="w-48 rounded-lg border border-slate-700 bg-slate-800/60 px-2 py-1.5 text-xs text-slate-100 outline-none focus:border-sky-500"
                />
                <button
                  type="submit"
                  disabled={busy}
                  className="rounded-lg bg-sky-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-sky-500 disabled:opacity-60"
                >
                  Guardar
                </button>
              </div>
            )}
            {error && <p className="text-xs text-red-400">{error}</p>}
          </form>
        ) : (
          <span className="text-slate-200">{item.days} días</span>
        )}
      </td>
      <td className="px-4 py-3 text-sm">
        <PendingText pending={item.pending_purge} />
      </td>
    </tr>
  );
}

export default function PrivacyPage() {
  const { token, role } = useAuth();
  const isAdmin = role === "admin";
  const [privacy, setPrivacy] = useState(null);
  const [retention, setRetention] = useState(null);
  const [error, setError] = useState(null);
  const [purgeReason, setPurgeReason] = useState("");
  const [purgeResult, setPurgeResult] = useState(null);
  const [purging, setPurging] = useState(false);

  function reload() {
    return Promise.all([privacyApi.get(token).then(setPrivacy), retentionApi.get(token).then(setRetention)]);
  }

  useEffect(() => {
    reload().catch((err) => setError(err.message));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function handlePurge(e) {
    e.preventDefault();
    setPurging(true);
    setError(null);
    try {
      setPurgeResult(await retentionApi.purge(token, purgeReason));
      setPurgeReason("");
      await reload();
    } catch (err) {
      setError(err.message);
    } finally {
      setPurging(false);
    }
  }

  if (error && !privacy) return <p className="text-sm text-red-400">{error}</p>;
  if (!privacy || !retention) return <p className="text-sm text-slate-500">Cargando…</p>;

  return (
    <div className="max-w-4xl space-y-6">
      <div>
        <h2 className="text-xl font-semibold text-slate-100">Privacidad y retención</h2>
        <p className="text-sm text-slate-500">
          El reconocimiento de rostros y de placas viene apagado. {privacy.disclaimer}
        </p>
      </div>

      <div className="grid gap-4 md:grid-cols-2">
        {privacy.features.map((f) => (
          <FeatureCard key={f.feature} feature={f} legalBases={privacy.legal_bases} isAdmin={isAdmin} onChanged={reload} />
        ))}
      </div>

      <div className="space-y-3">
        <div>
          <h3 className="text-lg font-semibold text-slate-100">Retención por tipo de dato</h3>
          <p className="text-sm text-slate-500">{retention.note}</p>
          <p className="text-xs text-slate-600">
            Purga automática: {retention.scheduled_every_hours > 0 ? `cada ${retention.scheduled_every_hours} h` : "desactivada"}.
          </p>
        </div>
        <div className="overflow-hidden rounded-xl border border-slate-800 bg-slate-900/50">
          <table className="w-full text-left text-sm">
            <thead>
              <tr className="border-b border-slate-800 text-slate-500">
                <th className="px-4 py-3 font-medium">Dato</th>
                <th className="px-4 py-3 font-medium">Se conserva</th>
                <th className="px-4 py-3 font-medium">Estado</th>
              </tr>
            </thead>
            <tbody>
              {retention.items.map((item) => (
                <RetentionRow key={`${item.data_type}-${item.days}`} item={item} isAdmin={isAdmin} onChanged={reload} />
              ))}
            </tbody>
          </table>
        </div>

        {isAdmin && (
          <form onSubmit={handlePurge} className="flex gap-2">
            <input
              required
              value={purgeReason}
              onChange={(e) => setPurgeReason(e.target.value)}
              placeholder="Motivo para purgar ahora (queda en la bitácora)"
              className="flex-1 rounded-lg border border-slate-700 bg-slate-800/60 px-3 py-2 text-sm text-slate-100 outline-none focus:border-sky-500"
            />
            <button
              type="submit"
              disabled={purging}
              className="rounded-lg border border-amber-600/60 px-4 py-2 text-sm font-medium text-amber-300 hover:bg-amber-950/40 disabled:opacity-60"
            >
              Purgar vencidos ahora
            </button>
          </form>
        )}
        {purgeResult && (
          <p className="text-sm text-slate-300">Purga hecha: {purgeResult.total} registro(s) afectados.</p>
        )}
        {error && <p className="text-sm text-red-400">{error}</p>}
      </div>
    </div>
  );
}
