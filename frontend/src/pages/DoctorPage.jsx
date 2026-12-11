import { useState } from "react";
import { useAuth } from "../context/AuthContext.jsx";
import { doctorApi } from "../lib/api.js";

const STYLE = {
  ok: { label: "Bien", cls: "border-emerald-500/40 bg-emerald-500/15 text-emerald-300" },
  warn: { label: "Aviso", cls: "border-amber-500/40 bg-amber-500/15 text-amber-300" },
  fail: { label: "Falla", cls: "border-red-500/40 bg-red-500/15 text-red-300" },
  skip: { label: "Sin comprobar", cls: "border-slate-600 bg-slate-700/30 text-slate-300" },
};
const VERDICT_TEXT = {
  ok: "Todo en orden.",
  warn: "Funciona, pero hay avisos que conviene resolver antes de dejar el sistema solo.",
  fail: "Hay fallos que impiden o ponen en riesgo la operación.",
};

export default function DoctorPage() {
  const { token } = useAuth();
  const [report, setReport] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  async function run() {
    setBusy(true);
    setError(null);
    try {
      setReport(await doctorApi.run(token));
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  const order = { fail: 0, warn: 1, skip: 2, ok: 3 };
  const checks = report ? [...report.checks].sort((a, b) => order[a.status] - order[b.status]) : [];

  return (
    <div className="max-w-4xl space-y-4">
      <div className="flex items-end justify-between">
        <div>
          <h2 className="text-xl font-semibold text-slate-100">Diagnóstico de la instalación</h2>
          <p className="text-sm text-slate-500">
            Revisa base de datos, Frigate, cámaras (RTSP), MQTT y configuración, y dice cómo arreglar lo que falle.
          </p>
        </div>
        <button
          type="button"
          onClick={run}
          disabled={busy}
          className="rounded-lg bg-sky-600 px-4 py-2 text-sm font-semibold text-white hover:bg-sky-500 disabled:opacity-60"
        >
          {busy ? "Revisando…" : report ? "Revisar de nuevo" : "Revisar ahora"}
        </button>
      </div>

      {error && <p className="text-sm text-red-400">{error}</p>}

      {report && (
        <>
          <div className={`rounded-xl border p-4 ${STYLE[report.summary.verdict].cls}`}>
            <p className="font-semibold">{VERDICT_TEXT[report.summary.verdict]}</p>
            <p className="text-xs opacity-80">
              {report.summary.ok} bien · {report.summary.warn} avisos · {report.summary.fail} fallos · {report.summary.skip} sin
              comprobar
            </p>
          </div>

          <ul className="space-y-2">
            {checks.map((c) => (
              <li key={c.id} className="rounded-xl border border-slate-800 bg-slate-900/50 p-4">
                <div className="flex items-start justify-between gap-3">
                  <p className="font-medium text-slate-200">{c.title}</p>
                  <span className={`shrink-0 rounded-full border px-2 py-0.5 text-[11px] font-medium ${STYLE[c.status].cls}`}>
                    {STYLE[c.status].label}
                  </span>
                </div>
                <p className="mt-1 text-sm text-slate-400">{c.detail}</p>
                {c.fix && c.status !== "ok" && <p className="mt-1 text-sm text-sky-300">Cómo arreglarlo: {c.fix}</p>}
              </li>
            ))}
          </ul>
          <p className="text-xs text-slate-600">{report.not_covered}</p>
        </>
      )}
    </div>
  );
}
