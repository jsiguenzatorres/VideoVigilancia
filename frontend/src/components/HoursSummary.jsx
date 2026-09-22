import { describeClosedDate, describeWindow } from "../lib/hours.js";

/** Resumen de solo lectura de una configuración de horario (forma del GET
 * /api/site/hours). Si no hay horario configurado muestra `emptyLabel`. */
export default function HoursSummary({ config, emptyLabel = "Sin configurar" }) {
  if (!config || !config.configured) {
    return <p className="text-sm text-slate-400">{emptyLabel}</p>;
  }
  const windows = config.windows || [];
  const closed = config.closed_dates || [];
  return (
    <div className="space-y-1 text-sm text-slate-300">
      <p>
        <span className="text-slate-500">Zona horaria:</span> <span className="font-mono">{config.timezone}</span>
      </p>
      <div>
        <span className="text-slate-500">Horario:</span>
        {windows.length === 0 ? (
          <span> sin ventanas</span>
        ) : (
          <ul className="ml-4 list-disc">
            {windows.map((w, i) => (
              <li key={i}>{describeWindow(w)}</li>
            ))}
          </ul>
        )}
      </div>
      <p>
        <span className="text-slate-500">Feriados y vacaciones:</span>{" "}
        {closed.length === 0 ? "ninguno" : closed.map(describeClosedDate).join(", ")}
      </p>
    </div>
  );
}
