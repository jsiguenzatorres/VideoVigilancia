import { useEffect, useMemo, useState } from "react";
import HoursSummary from "../components/HoursSummary.jsx";
import SeverityBadge from "../components/SeverityBadge.jsx";
import { useAuth } from "../context/AuthContext.jsx";
import { rulesApi, siteApi } from "../lib/api.js";
import { DAY_KEYS, DAY_LABELS, DEFAULT_TIMEZONE } from "../lib/hours.js";

const MIN_REASON = 5;
const INPUT_CLASS =
  "rounded-lg border border-slate-700 bg-slate-800/60 px-3 py-2 text-sm text-slate-100 outline-none focus:border-sky-500";

const PILL_STYLES = {
  emerald: "bg-emerald-500/15 text-emerald-400 border-emerald-500/40",
  amber: "bg-amber-500/15 text-amber-400 border-amber-500/40",
  slate: "bg-slate-500/15 text-slate-300 border-slate-500/40",
  sky: "bg-sky-500/15 text-sky-300 border-sky-500/40",
};

const NEW_WINDOW = { days: ["mon", "tue", "wed", "thu", "fri"], start: "08:00", end: "17:00" };

function hoursToForm(hours) {
  if (hours && hours.configured) {
    return {
      timezone: hours.timezone || DEFAULT_TIMEZONE,
      windows: hours.windows.map((w) => ({ days: [...w.days], start: w.start, end: w.end })),
      closedText: (hours.closed_dates || []).join("\n"),
      reason: "",
    };
  }
  return { timezone: DEFAULT_TIMEZONE, windows: [{ ...NEW_WINDOW, days: [...NEW_WINDOW.days] }], closedText: "", reason: "" };
}

// Un feriado por línea (también se aceptan comas); ignora líneas vacías.
function parseClosedDates(text) {
  return text
    .split(/[\n,]+/)
    .map((s) => s.trim())
    .filter(Boolean);
}

function Pill({ tone, title, children }) {
  return (
    <span
      title={title}
      className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-medium ${PILL_STYLES[tone]}`}
    >
      {children}
    </span>
  );
}

function Switch({ checked, disabled, label, onClick }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      onClick={onClick}
      className={`relative mt-0.5 inline-flex h-5 w-9 shrink-0 items-center rounded-full transition disabled:cursor-not-allowed disabled:opacity-50 ${
        checked ? "bg-emerald-500" : "bg-slate-600"
      }`}
    >
      <span
        className={`inline-block h-4 w-4 rounded-full bg-white transition-transform ${
          checked ? "translate-x-[18px]" : "translate-x-[2px]"
        }`}
      />
    </button>
  );
}

// Detecciones cuyo modelo propio aún no existe (armas, fuego/humo, rostro cubierto): se marcan «en desarrollo».
// Mismo criterio que el doctor del API (routers/doctor.py): el catálogo dice «con un modelo entrenado».
function needsTrainedModel(rule) {
  return Boolean(rule.requires && rule.requires.toLowerCase().includes("modelo entrenado"));
}

function alertsText(n) {
  return `${n} ${n === 1 ? "alerta" : "alertas"}`;
}

export default function AlertRulesPage() {
  const { token, role } = useAuth();
  const isAdmin = role === "admin";

  const [profile, setProfile] = useState(null);
  const [rules, setRules] = useState(null);
  const [error, setError] = useState(null);

  const [selectedType, setSelectedType] = useState("");
  const [confirmingProfile, setConfirmingProfile] = useState(false);
  const [profileReason, setProfileReason] = useState("");
  const [submittingProfile, setSubmittingProfile] = useState(false);

  const [disableTarget, setDisableTarget] = useState(null);
  const [disableReason, setDisableReason] = useState("");
  const [busyRule, setBusyRule] = useState(null);
  const [ruleError, setRuleError] = useState(null);

  const [hours, setHours] = useState(null);
  const [hoursForm, setHoursForm] = useState(null); // null = no se está editando
  const [clearingHours, setClearingHours] = useState(false);
  const [clearReason, setClearReason] = useState("");
  const [submittingHours, setSubmittingHours] = useState(false);
  const [hoursError, setHoursError] = useState(null);

  function reload() {
    return Promise.all([
      siteApi.getProfile(token).then((p) => {
        setProfile(p);
        setSelectedType((current) => current || p.business_type || "");
      }),
      rulesApi.list(token).then(setRules),
      siteApi.getHours(token).then(setHours),
    ]);
  }

  useEffect(() => {
    reload().catch((err) => setError(err.message));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Vista previa calculada en el cliente: una regla queda activa si es
  // bloqueada (siempre activa) o si el tipo elegido la sugiere.
  const preview = useMemo(() => {
    if (!rules || !selectedType) return { toEnable: [], toDisable: [] };
    const willBeEnabled = (r) => r.locked || r.profiles.includes(selectedType);
    return {
      toEnable: rules.filter((r) => willBeEnabled(r) && !r.enabled),
      toDisable: rules.filter((r) => !willBeEnabled(r) && r.enabled),
    };
  }, [rules, selectedType]);

  const groups = useMemo(() => {
    const byCategory = new Map();
    (rules || []).forEach((r) => {
      if (!byCategory.has(r.category)) byCategory.set(r.category, []);
      byCategory.get(r.category).push(r);
    });
    return [...byCategory.entries()];
  }, [rules]);

  async function handleApplyProfile(e) {
    e.preventDefault();
    if (profileReason.trim().length < MIN_REASON) return;
    setSubmittingProfile(true);
    setError(null);
    try {
      await siteApi.setProfile(token, selectedType, profileReason.trim());
      setConfirmingProfile(false);
      setProfileReason("");
      await reload();
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmittingProfile(false);
    }
  }

  async function applyToggle(rule, enabled, reason) {
    setBusyRule(rule.name);
    setRuleError(null);
    try {
      await rulesApi.setEnabled(token, rule.name, enabled, reason);
      setDisableTarget(null);
      setDisableReason("");
      await reload();
    } catch (err) {
      setRuleError({ name: rule.name, message: err.message });
    } finally {
      setBusyRule(null);
    }
  }

  function handleToggle(rule) {
    setRuleError(null);
    if (rule.enabled) {
      setDisableTarget(rule.name);
      setDisableReason("");
    } else {
      setDisableTarget(null);
      applyToggle(rule, true, null);
    }
  }

  function handleConfirmDisable(e, rule) {
    e.preventDefault();
    if (disableReason.trim().length < MIN_REASON) return;
    applyToggle(rule, false, disableReason.trim());
  }

  // Reglas activas que dependen del horario de operación mientras no esté configurado.
  const rulesNeedingHours = useMemo(() => {
    if (!hours || hours.configured || !rules) return [];
    return rules.filter((r) => r.uses_operating_hours === true && r.enabled);
  }, [hours, rules]);

  function startEditHours() {
    setHoursError(null);
    setClearingHours(false);
    setClearReason("");
    setHoursForm(hoursToForm(hours));
  }

  function cancelEditHours() {
    setHoursForm(null);
    setHoursError(null);
  }

  function updateWindow(index, patch) {
    setHoursForm((f) => ({ ...f, windows: f.windows.map((w, i) => (i === index ? { ...w, ...patch } : w)) }));
  }

  function toggleWindowDay(index, day) {
    setHoursForm((f) => ({
      ...f,
      windows: f.windows.map((w, i) => {
        if (i !== index) return w;
        const days = w.days.includes(day) ? w.days.filter((d) => d !== day) : [...w.days, day];
        return { ...w, days: DAY_KEYS.filter((d) => days.includes(d)) };
      }),
    }));
  }

  function addWindow() {
    setHoursForm((f) => ({ ...f, windows: [...f.windows, { days: [], start: "08:00", end: "17:00" }] }));
  }

  function removeWindow(index) {
    setHoursForm((f) => ({ ...f, windows: f.windows.filter((_, i) => i !== index) }));
  }

  async function handleSaveHours(e) {
    e.preventDefault();
    if (!hoursForm || hoursForm.reason.trim().length < MIN_REASON) return;
    if (!hoursForm.timezone.trim()) {
      setHoursError("Indica la zona horaria (por ejemplo America/El_Salvador).");
      return;
    }
    if (hoursForm.windows.some((w) => w.days.length === 0 || !w.start || !w.end)) {
      setHoursError("Cada ventana necesita al menos un día y una hora de inicio y de fin.");
      return;
    }
    setSubmittingHours(true);
    setHoursError(null);
    try {
      await siteApi.setHours(
        token,
        {
          timezone: hoursForm.timezone.trim(),
          windows: hoursForm.windows.map((w) => ({ days: w.days, start: w.start, end: w.end })),
          closed_dates: parseClosedDates(hoursForm.closedText),
        },
        hoursForm.reason.trim()
      );
      setHoursForm(null);
      await reload();
    } catch (err) {
      setHoursError(err.message);
    } finally {
      setSubmittingHours(false);
    }
  }

  async function handleClearHours(e) {
    e.preventDefault();
    if (clearReason.trim().length < MIN_REASON) return;
    setSubmittingHours(true);
    setHoursError(null);
    try {
      await siteApi.clearHours(token, clearReason.trim());
      setClearingHours(false);
      setClearReason("");
      await reload();
    } catch (err) {
      setHoursError(err.message);
    } finally {
      setSubmittingHours(false);
    }
  }

  const selectedLabel = profile?.business_types.find((t) => t.id === selectedType)?.label;

  return (
    <div className="space-y-4">
      <div>
        <h2 className="text-xl font-semibold text-slate-100">Reglas de alerta</h2>
        <p className="text-sm text-slate-500">
          Elige qué alertas están activas según el tipo de organización.
          {!isAdmin && " Solo un administrador puede cambiar estas opciones."}
        </p>
      </div>

      {error && <p className="text-sm text-red-400">{error}</p>}

      {rulesNeedingHours.length > 0 && (
        <p className="rounded-lg border border-amber-500/40 bg-amber-500/15 px-3 py-2 text-sm text-amber-400">
          {rulesNeedingHours.length === 1
            ? "1 alerta necesita el horario de operación para funcionar: "
            : `${rulesNeedingHours.length} alertas necesitan el horario de operación para funcionar: `}
          {rulesNeedingHours.map((r) => r.title).join(", ")}
        </p>
      )}

      <div className="space-y-3 rounded-xl border border-slate-800 bg-slate-900/50 p-4">
        <h3 className="text-sm font-semibold text-slate-200">Tipo de organización</h3>

        {profile &&
          (profile.business_type ? (
            <p className="text-sm text-slate-300">
              Tipo actual: <span className="font-semibold">{profile.business_type_label}</span>
              {profile.applied_by && profile.applied_at && (
                <span className="text-slate-500">
                  {" "}
                  — aplicado por {profile.applied_by} el {new Date(profile.applied_at).toLocaleString()}
                </span>
              )}
            </p>
          ) : (
            <p className="rounded-lg border border-slate-700 bg-slate-800/40 px-3 py-2 text-sm text-slate-300">
              Aún no has elegido el tipo de organización: todas las alertas están activas.
            </p>
          ))}

        <div className="flex flex-wrap items-end gap-3">
          <div>
            <label htmlFor="business-type" className="block text-xs text-slate-500">
              Tipo
            </label>
            <select
              id="business-type"
              value={selectedType}
              disabled={!isAdmin || !profile}
              onChange={(e) => {
                setSelectedType(e.target.value);
                setConfirmingProfile(false);
              }}
              className={`mt-1 ${INPUT_CLASS} disabled:opacity-60`}
            >
              <option value="">Selecciona un tipo…</option>
              {(profile?.business_types || []).map((t) => (
                <option key={t.id} value={t.id}>
                  {t.label} — {t.recommended_count} alertas sugeridas
                </option>
              ))}
            </select>
          </div>
          <button
            type="button"
            disabled={!isAdmin || !selectedType || !rules || confirmingProfile}
            onClick={() => setConfirmingProfile(true)}
            className="rounded-lg bg-sky-600 px-4 py-2 text-sm font-semibold text-white hover:bg-sky-500 disabled:opacity-60"
          >
            Aplicar sugerencias
          </button>
        </div>

        {confirmingProfile && selectedType && (
          <form
            onSubmit={handleApplyProfile}
            className="space-y-3 rounded-xl border border-amber-700/40 bg-amber-950/20 p-4"
          >
            <p className="text-sm text-slate-300">
              Al aplicar <span className="font-semibold">{selectedLabel}</span>: se activarán{" "}
              {alertsText(preview.toEnable.length)} y se desactivarán {preview.toDisable.length}.
            </p>
            {preview.toEnable.length > 0 && (
              <p className="text-xs text-slate-400">
                <span className="text-emerald-400">Se activan:</span>{" "}
                {preview.toEnable.map((r) => r.title).join(", ")}
              </p>
            )}
            {preview.toDisable.length > 0 && (
              <p className="text-xs text-slate-400">
                <span className="text-amber-400">Se desactivan:</span>{" "}
                {preview.toDisable.map((r) => r.title).join(", ")}
              </p>
            )}
            <div>
              <label htmlFor="profile-reason" className="block text-xs text-slate-500">
                Motivo (mínimo {MIN_REASON} caracteres) — este cambio queda registrado en la bitácora
              </label>
              <textarea
                id="profile-reason"
                value={profileReason}
                onChange={(e) => setProfileReason(e.target.value)}
                rows={2}
                className={`mt-1 w-full max-w-xl ${INPUT_CLASS}`}
                autoFocus
              />
            </div>
            <div className="flex items-center gap-3">
              <button
                type="submit"
                disabled={submittingProfile || profileReason.trim().length < MIN_REASON}
                className="rounded-lg bg-amber-600 px-4 py-2 text-sm font-semibold text-white hover:bg-amber-500 disabled:opacity-60"
              >
                Confirmar y aplicar
              </button>
              <button
                type="button"
                onClick={() => {
                  setConfirmingProfile(false);
                  setProfileReason("");
                }}
                className="text-sm text-slate-400 hover:text-slate-200"
              >
                Cancelar
              </button>
            </div>
          </form>
        )}
      </div>

      <div className="space-y-3 rounded-xl border border-slate-800 bg-slate-900/50 p-4">
        <h3 className="text-sm font-semibold text-slate-200">Horario de operación</h3>

        {hours &&
          (hours.configured ? (
            <HoursSummary config={hours} />
          ) : (
            <div className="space-y-1">
              <p className="text-sm text-slate-300">Sin configurar</p>
              <p className="text-xs text-slate-500">
                Las alertas de presencia fuera de horario no se activan hasta que lo configures.
              </p>
            </div>
          ))}

        {hoursError && !hoursForm && <p className="text-sm text-red-400">{hoursError}</p>}

        {isAdmin && hours && !hoursForm && (
          <div className="flex flex-wrap items-center gap-3">
            <button
              type="button"
              onClick={startEditHours}
              className="rounded-lg bg-sky-600 px-4 py-2 text-sm font-semibold text-white hover:bg-sky-500 disabled:opacity-60"
            >
              {hours.configured ? "Editar horario" : "Configurar horario"}
            </button>
            {hours.configured && !clearingHours && (
              <button
                type="button"
                onClick={() => {
                  setHoursError(null);
                  setClearingHours(true);
                  setClearReason("");
                }}
                className="rounded-lg border border-slate-700 px-4 py-2 text-sm text-slate-300 transition hover:bg-slate-800"
              >
                Quitar horario
              </button>
            )}
          </div>
        )}

        {isAdmin && clearingHours && !hoursForm && (
          <form
            onSubmit={handleClearHours}
            className="space-y-2 rounded-xl border border-amber-700/40 bg-amber-950/20 p-4"
          >
            <p className="text-sm text-slate-300">
              Al quitar el horario, las alertas de presencia fuera de horario dejan de activarse hasta que lo
              configures de nuevo.
            </p>
            <label htmlFor="hours-clear-reason" className="block text-xs text-slate-400">
              Motivo (mínimo {MIN_REASON} caracteres) — este cambio queda registrado en la bitácora
            </label>
            <input
              id="hours-clear-reason"
              value={clearReason}
              onChange={(e) => setClearReason(e.target.value)}
              className={`w-full max-w-xl ${INPUT_CLASS}`}
              autoFocus
            />
            <div className="flex items-center gap-3">
              <button
                type="submit"
                disabled={submittingHours || clearReason.trim().length < MIN_REASON}
                className="rounded-lg bg-amber-600 px-3 py-1.5 text-sm font-semibold text-white hover:bg-amber-500 disabled:opacity-60"
              >
                Quitar horario
              </button>
              <button
                type="button"
                onClick={() => {
                  setClearingHours(false);
                  setClearReason("");
                  setHoursError(null);
                }}
                className="text-sm text-slate-400 hover:text-slate-200"
              >
                Cancelar
              </button>
            </div>
          </form>
        )}

        {isAdmin && hoursForm && (
          <form
            onSubmit={handleSaveHours}
            className="space-y-4 rounded-xl border border-amber-700/40 bg-amber-950/20 p-4"
          >
            <div>
              <label htmlFor="hours-timezone" className="block text-xs text-slate-500">
                Zona horaria
              </label>
              <input
                id="hours-timezone"
                value={hoursForm.timezone}
                onChange={(e) => setHoursForm({ ...hoursForm, timezone: e.target.value })}
                placeholder={DEFAULT_TIMEZONE}
                className={`mt-1 w-full max-w-xs ${INPUT_CLASS}`}
              />
            </div>

            <div className="space-y-2">
              <p className="text-xs text-slate-500">Ventanas de operación</p>
              {hoursForm.windows.length === 0 && (
                <p className="text-xs text-slate-500">Sin ventanas: agrega al menos una para definir el horario.</p>
              )}
              {hoursForm.windows.map((w, i) => (
                <div
                  key={i}
                  className="flex flex-wrap items-center gap-x-4 gap-y-2 rounded-lg border border-slate-800 bg-slate-900/50 px-3 py-2"
                >
                  <div className="flex flex-wrap items-center gap-3">
                    {DAY_KEYS.map((d) => (
                      <label key={d} className="flex items-center gap-1 text-xs text-slate-300">
                        <input
                          type="checkbox"
                          checked={w.days.includes(d)}
                          onChange={() => toggleWindowDay(i, d)}
                          className="accent-sky-500"
                        />
                        {DAY_LABELS[d]}
                      </label>
                    ))}
                  </div>
                  <div className="flex items-center gap-2 text-xs text-slate-500">
                    <label htmlFor={`hours-start-${i}`}>De</label>
                    <input
                      id={`hours-start-${i}`}
                      type="time"
                      value={w.start}
                      onChange={(e) => updateWindow(i, { start: e.target.value })}
                      className={`${INPUT_CLASS} [color-scheme:dark]`}
                    />
                    <label htmlFor={`hours-end-${i}`}>a</label>
                    <input
                      id={`hours-end-${i}`}
                      type="time"
                      value={w.end}
                      onChange={(e) => updateWindow(i, { end: e.target.value })}
                      className={`${INPUT_CLASS} [color-scheme:dark]`}
                    />
                  </div>
                  <button
                    type="button"
                    onClick={() => removeWindow(i)}
                    className="text-sm text-red-400 hover:text-red-300"
                  >
                    Quitar ventana
                  </button>
                </div>
              ))}
              <button
                type="button"
                onClick={addWindow}
                className="rounded-lg border border-slate-700 px-3 py-1.5 text-sm text-slate-300 transition hover:bg-slate-800"
              >
                Agregar ventana
              </button>
              <p className="text-xs text-slate-500">
                Si la hora de fin es anterior a la de inicio, la ventana cruza la medianoche (por ejemplo
                22:00–06:00) y pertenece al día en que empieza.
              </p>
            </div>

            <div>
              <label htmlFor="hours-closed" className="block text-xs text-slate-500">
                Feriados y vacaciones (uno por línea)
              </label>
              <textarea
                id="hours-closed"
                value={hoursForm.closedText}
                onChange={(e) => setHoursForm({ ...hoursForm, closedText: e.target.value })}
                rows={3}
                placeholder={"2026-12-25\n2026-12-01/2027-01-15"}
                className={`mt-1 w-full max-w-xs font-mono ${INPUT_CLASS}`}
              />
              <p className="mt-1 text-xs text-slate-500">
                Fecha AAAA-MM-DD o rango AAAA-MM-DD/AAAA-MM-DD. Esos días el sitio se considera cerrado todo el día.
              </p>
            </div>

            <div>
              <label htmlFor="hours-reason" className="block text-xs text-slate-500">
                Motivo (mínimo {MIN_REASON} caracteres) — este cambio queda registrado en la bitácora
              </label>
              <input
                id="hours-reason"
                value={hoursForm.reason}
                onChange={(e) => setHoursForm({ ...hoursForm, reason: e.target.value })}
                className={`mt-1 w-full max-w-xl ${INPUT_CLASS}`}
              />
            </div>

            {hoursError && <p className="text-sm text-red-400">{hoursError}</p>}

            <div className="flex items-center gap-3">
              <button
                type="submit"
                disabled={submittingHours || hoursForm.reason.trim().length < MIN_REASON}
                className="rounded-lg bg-amber-600 px-4 py-2 text-sm font-semibold text-white hover:bg-amber-500 disabled:opacity-60"
              >
                Guardar horario
              </button>
              <button
                type="button"
                onClick={cancelEditHours}
                className="text-sm text-slate-400 hover:text-slate-200"
              >
                Cancelar
              </button>
            </div>
          </form>
        )}
      </div>

      <p className="text-xs text-slate-500">
        Una alerta desactivada no genera notificación ni se degrada a otra alerta de menor severidad.
      </p>

      {rules === null && !error && <p className="text-sm text-slate-500">Cargando…</p>}

      {groups.map(([category, categoryRules]) => (
        <section key={category} className="overflow-hidden rounded-xl border border-slate-800 bg-slate-900/50">
          <h3 className="border-b border-slate-800 px-4 py-3 text-sm font-semibold text-slate-200">{category}</h3>
          <ul>
            {categoryRules.map((r) => (
              <li key={r.name} className="border-b border-slate-800/60 px-4 py-3 last:border-b-0">
                <div className="flex items-start gap-3">
                  <Switch
                    checked={r.enabled}
                    label={r.title}
                    disabled={!isAdmin || busyRule === r.name || (r.locked && r.enabled)}
                    onClick={() => handleToggle(r)}
                  />
                  <div className="min-w-0 flex-1 space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-sm font-medium text-slate-100">{r.title}</span>
                      <SeverityBadge severity={r.severity} />
                      {r.recommended === true && <Pill tone="emerald">Sugerida</Pill>}
                      {r.customized === true && <Pill tone="amber">Personalizada</Pill>}
                      {r.uses_operating_hours === true && (
                        <Pill tone="sky" title="Solo funciona una vez configurado el horario de operación">
                          Usa horario de operación
                        </Pill>
                      )}
                      {needsTrainedModel(r) && (
                        <Pill
                          tone="amber"
                          title="Esta detección necesita un modelo entrenado que aún no existe en el sistema: no dispara hasta tenerlo"
                        >
                          En desarrollo
                        </Pill>
                      )}
                      {r.locked && (
                        <Pill tone="slate" title="Siempre activa: es de seguridad crítica">
                          Bloqueada
                        </Pill>
                      )}
                    </div>
                    <p className="text-sm text-slate-500">{r.description}</p>
                    {r.requires && <p className="text-xs text-slate-500">Requiere: {r.requires}</p>}
                    {ruleError?.name === r.name && <p className="text-sm text-red-400">{ruleError.message}</p>}

                    {disableTarget === r.name && (
                      <form
                        onSubmit={(e) => handleConfirmDisable(e, r)}
                        className="mt-2 space-y-2 rounded-lg border border-amber-700/40 bg-amber-950/20 p-3"
                      >
                        <label htmlFor={`reason-${r.name}`} className="block text-xs text-slate-400">
                          Motivo para desactivar (mínimo {MIN_REASON} caracteres) — este cambio queda registrado en
                          la bitácora
                        </label>
                        <input
                          id={`reason-${r.name}`}
                          value={disableReason}
                          onChange={(e) => setDisableReason(e.target.value)}
                          className={`w-full max-w-xl ${INPUT_CLASS}`}
                          autoFocus
                        />
                        <div className="flex items-center gap-3">
                          <button
                            type="submit"
                            disabled={busyRule === r.name || disableReason.trim().length < MIN_REASON}
                            className="rounded-lg bg-amber-600 px-3 py-1.5 text-sm font-semibold text-white hover:bg-amber-500 disabled:opacity-60"
                          >
                            Desactivar
                          </button>
                          <button
                            type="button"
                            onClick={() => {
                              setDisableTarget(null);
                              setDisableReason("");
                            }}
                            className="text-sm text-slate-400 hover:text-slate-200"
                          >
                            Cancelar
                          </button>
                        </div>
                      </form>
                    )}
                  </div>
                </div>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}
