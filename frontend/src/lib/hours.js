/** Helpers compartidos del "horario de operación" del sitio (Reglas de alerta
 * y Bitácora). Los días viajan como "mon".."sun" (contrato del backend). */

export const DAY_KEYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"];

export const DAY_LABELS = {
  mon: "Lun",
  tue: "Mar",
  wed: "Mié",
  thu: "Jue",
  fri: "Vie",
  sat: "Sáb",
  sun: "Dom",
};

export const DEFAULT_TIMEZONE = "America/El_Salvador";

/** ["mon","tue","wed","thu","fri"] -> "Lun–Vie"; ["sat","sun"] -> "Sáb, Dom";
 * ["mon","wed","fri"] -> "Lun, Mié, Vie". Las rachas de 3+ días seguidos se agrupan. */
export function describeDays(days) {
  const idx = [...new Set((days || []).map((d) => DAY_KEYS.indexOf(d)).filter((i) => i >= 0))].sort((a, b) => a - b);
  if (idx.length === 0) return "—";
  if (idx.length === 7) return "Todos los días";

  const runs = [];
  let start = idx[0];
  let prev = idx[0];
  for (const i of idx.slice(1)) {
    if (i === prev + 1) {
      prev = i;
    } else {
      runs.push([start, prev]);
      start = i;
      prev = i;
    }
  }
  runs.push([start, prev]);

  const label = (i) => DAY_LABELS[DAY_KEYS[i]];
  return runs
    .map(([from, to]) => {
      if (from === to) return label(from);
      if (to === from + 1) return `${label(from)}, ${label(to)}`;
      return `${label(from)}–${label(to)}`;
    })
    .join(", ");
}

/** { days, start, end } -> "Lun–Vie 06:30–17:30" (+ nota si cruza medianoche). */
export function describeWindow(w) {
  const crosses = w.start && w.end && w.end <= w.start;
  return `${describeDays(w.days)} ${w.start}–${w.end}${crosses ? " (cruza medianoche)" : ""}`;
}

/** "2026-12-25" se deja igual; "2026-12-01/2027-01-15" -> "2026-12-01 al 2027-01-15". */
export function describeClosedDate(entry) {
  return String(entry).includes("/") ? String(entry).split("/").join(" al ") : String(entry);
}

export function isHoursConfigured(config) {
  return Boolean(config && config.configured);
}
