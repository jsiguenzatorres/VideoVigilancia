const STYLES = {
  critical: "bg-red-500/15 text-red-400 border-red-500/40",
  high: "bg-orange-500/15 text-orange-400 border-orange-500/40",
  medium: "bg-amber-500/15 text-amber-400 border-amber-500/40",
  low: "bg-sky-500/15 text-sky-400 border-sky-500/40",
  info: "bg-slate-500/15 text-slate-300 border-slate-500/40",
};

export default function SeverityBadge({ severity }) {
  const style = STYLES[severity] || STYLES.info;
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-semibold uppercase tracking-wide ${style}`}
    >
      {severity || "—"}
    </span>
  );
}
