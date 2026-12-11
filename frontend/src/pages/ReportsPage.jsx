import { useEffect, useState } from "react";
import { useAuth } from "../context/AuthContext.jsx";
import { reportsApi } from "../lib/api.js";

const RANGES = [7, 30, 90];
const hourLabel = (h) => `${String(h).padStart(2, "0")}:00`;

function RangePicker({ days, onChange }) {
  return (
    <div className="flex gap-1">
      {RANGES.map((d) => (
        <button
          key={d}
          type="button"
          onClick={() => onChange(d)}
          className={`rounded-lg px-3 py-1.5 text-xs font-medium ${
            days === d ? "bg-sky-500/20 text-sky-300" : "text-slate-400 hover:bg-slate-800"
          }`}
        >
          {d} días
        </button>
      ))}
    </div>
  );
}

function CsvButton({ report, days }) {
  const { token } = useAuth();
  const [error, setError] = useState(null);
  return (
    <span>
      <button
        type="button"
        onClick={() => reportsApi.downloadCsv(token, report, days).catch((e) => setError(e.message))}
        className="rounded-lg border border-slate-700 px-3 py-1.5 text-xs text-slate-300 hover:bg-slate-800"
      >
        Descargar CSV
      </button>
      {error && <span className="ml-2 text-xs text-red-400">{error}</span>}
    </span>
  );
}

function FalseAlertsSection({ days }) {
  const { token } = useAuth();
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    setData(null);
    reportsApi.falseAlerts(token, days).then(setData).catch((e) => setError(e.message));
  }, [token, days]);

  if (error) return <p className="text-sm text-red-400">{error}</p>;
  if (!data) return <p className="text-sm text-slate-500">Cargando…</p>;

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        <p className="text-sm text-slate-400">
          {data.totals.total} alertas · {data.totals.false_positive} marcadas falsas · {data.totals.confirmed} confirmadas ·{" "}
          {data.totals.unreviewed} sin revisar
        </p>
        <CsvButton report="false-alerts" days={days} />
      </div>
      <div className="overflow-hidden rounded-xl border border-slate-800 bg-slate-900/50">
        <table className="w-full text-left text-sm">
          <thead>
            <tr className="border-b border-slate-800 text-slate-500">
              <th className="px-4 py-3 font-medium">Regla</th>
              <th className="px-4 py-3 font-medium">Alertas</th>
              <th className="px-4 py-3 font-medium">Falsas</th>
              <th className="px-4 py-3 font-medium">Confirmadas</th>
              <th className="px-4 py-3 font-medium">Tasa de falsas</th>
              <th className="px-4 py-3 font-medium">Umbral sugerido</th>
            </tr>
          </thead>
          <tbody>
            {data.rules.map((r) => (
              <tr key={r.rule} className="border-b border-slate-800/60 align-top">
                <td className="px-4 py-3">
                  <p className="text-slate-200">{r.title}</p>
                  <p className="font-mono text-xs text-slate-600">{r.rule}</p>
                </td>
                <td className="px-4 py-3 text-slate-300">{r.total}</td>
                <td className="px-4 py-3 text-slate-300">{r.false_positive}</td>
                <td className="px-4 py-3 text-slate-300">{r.confirmed}</td>
                <td className="px-4 py-3 text-slate-300">
                  {r.false_rate_reviewed === null ? (
                    <span className="text-slate-600">Sin revisar</span>
                  ) : (
                    <>
                      {Math.round(r.false_rate_reviewed * 100)} %
                      {!r.reliable && <span className="block text-[11px] text-amber-400/80">pocas revisadas: no fiable</span>}
                    </>
                  )}
                </td>
                <td className="px-4 py-3 text-xs text-slate-300">
                  {r.threshold_suggestion ? (
                    <>
                      <code className="text-sky-300">min_confidence: {r.threshold_suggestion.min_confidence}</code>
                      <span className="block text-slate-500">
                        habría evitado {r.threshold_suggestion.false_avoided} falsa(s), sin perder confirmadas
                      </span>
                    </>
                  ) : (
                    <span className="text-slate-600">—</span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {data.rules.length === 0 && <p className="px-4 py-6 text-center text-sm text-slate-500">Sin alertas en el periodo.</p>}
      </div>
      <p className="text-xs text-slate-600">{data.note}</p>
    </div>
  );
}

function HourlySection({ days, kind }) {
  const { token } = useAuth();
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const isQueue = kind === "queues";

  useEffect(() => {
    setData(null);
    (isQueue ? reportsApi.queues : reportsApi.occupancy)(token, days)
      .then(setData)
      .catch((e) => setError(e.message));
  }, [token, days, isQueue]);

  if (error) return <p className="text-sm text-red-400">{error}</p>;
  if (!data) return <p className="text-sm text-slate-500">Cargando…</p>;

  const valueKey = isQueue ? "avg_length" : "avg_count";
  return (
    <div className="space-y-3">
      <div className="flex justify-end">
        <CsvButton report={isQueue ? "queues-hourly" : "occupancy-hourly"} days={days} />
      </div>
      {data.zones.length === 0 && (
        <p className="rounded-xl border border-slate-800 bg-slate-900/50 px-4 py-6 text-center text-sm text-slate-500">
          Sin datos en el periodo. Se llenan solos cuando occupancy-monitor está corriendo con zonas configuradas.
        </p>
      )}
      {data.zones.map((z) => {
        const max = Math.max(...z.hours.map((h) => h[valueKey]), 0.01);
        return (
          <div key={z.zone} className="rounded-xl border border-slate-800 bg-slate-900/50 p-4">
            <div className="flex items-baseline justify-between">
              <h4 className="font-medium text-slate-200">{z.zone}</h4>
              <p className="text-xs text-slate-500">
                Horas pico: {z.peak_hours.length ? z.peak_hours.map(hourLabel).join(", ") : "—"}
              </p>
            </div>
            <div className="mt-3 flex h-28 items-end gap-1">
              {z.hours.map((h) => (
                <div key={h.hour} className="flex flex-1 flex-col items-center justify-end gap-1" title={`${hourLabel(h.hour)}: promedio ${h[valueKey]}, máximo ${isQueue ? h.max_length : h.max_count}`}>
                  <div
                    className={`w-full rounded-t ${z.peak_hours.includes(h.hour) ? "bg-amber-500/70" : "bg-sky-500/60"}`}
                    style={{ height: `${Math.max(4, Math.round((h[valueKey] / max) * 88))}px` }}
                  />
                  <span className="text-[10px] text-slate-600">{h.hour}</span>
                </div>
              ))}
            </div>
            <p className="mt-2 text-xs text-slate-600">
              {isQueue ? "Largo promedio de la fila por hora del día." : "Personas promedio por hora del día."} Barras naranja =
              horas pico.
            </p>
          </div>
        );
      })}
      <p className="text-xs text-slate-600">{data.note}</p>
    </div>
  );
}

const TABS = [
  { id: "false", label: "Falsas alertas" },
  { id: "occupancy", label: "Aforo por hora" },
  { id: "queues", label: "Colas y esperas" },
];

export default function ReportsPage() {
  const [days, setDays] = useState(30);
  const [tab, setTab] = useState("false");

  return (
    <div className="max-w-5xl space-y-4">
      <div className="flex items-end justify-between">
        <div>
          <h2 className="text-xl font-semibold text-slate-100">Informes</h2>
          <p className="text-sm text-slate-500">
            Aforo y colas son conteos agregados, sin rostros ni placas. Las falsas alertas salen de lo que tu equipo marca en
            cada alerta.
          </p>
        </div>
        <RangePicker days={days} onChange={setDays} />
      </div>

      <div className="flex gap-1 border-b border-slate-800">
        {TABS.map((t) => (
          <button
            key={t.id}
            type="button"
            onClick={() => setTab(t.id)}
            className={`-mb-px border-b-2 px-4 py-2 text-sm font-medium ${
              tab === t.id ? "border-sky-500 text-sky-300" : "border-transparent text-slate-400 hover:text-slate-200"
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {tab === "false" && <FalseAlertsSection days={days} />}
      {tab === "occupancy" && <HourlySection days={days} kind="occupancy" />}
      {tab === "queues" && <HourlySection days={days} kind="queues" />}
    </div>
  );
}
