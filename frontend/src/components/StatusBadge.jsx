const STYLES = {
  pending: "bg-slate-500/15 text-slate-300 border-slate-500/40",
  sent: "bg-emerald-500/15 text-emerald-400 border-emerald-500/40",
  failed: "bg-red-500/15 text-red-400 border-red-500/40",
  acknowledged: "bg-sky-500/15 text-sky-400 border-sky-500/40",
  resolved: "bg-emerald-500/15 text-emerald-400 border-emerald-500/40",
};

const LABELS = {
  pending: "Pendiente",
  sent: "Enviada",
  failed: "Fallida",
  acknowledged: "Reconocida",
  resolved: "Resuelta",
};

export default function StatusBadge({ status }) {
  const style = STYLES[status] || STYLES.pending;
  return (
    <span className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium ${style}`}>
      {LABELS[status] || status}
    </span>
  );
}
