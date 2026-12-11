import { useState } from "react";
import { incidentsApi } from "../lib/api.js";
import { useAuth } from "../context/AuthContext.jsx";

export default function PanicButton() {
  const { token } = useAuth();
  const [sending, setSending] = useState(false);
  const [feedback, setFeedback] = useState(null);

  async function handleClick() {
    const confirmed = window.confirm(
      "¿Confirmas activar la alerta de PÁNICO?\n\nEsto notifica de inmediato a todos los canales configurados (Telegram, email, push, etc.) como severidad crítica."
    );
    if (!confirmed) return;

    setSending(true);
    setFeedback(null);
    try {
      await incidentsApi.panic(token, {});
      setFeedback({ ok: true, message: "Alerta enviada" });
    } catch (err) {
      setFeedback({ ok: false, message: err.message });
    } finally {
      setSending(false);
      setTimeout(() => setFeedback(null), 5000);
    }
  }

  return (
    <div className="flex items-center gap-3">
      {feedback && (
        <span className={`text-xs font-medium ${feedback.ok ? "text-emerald-400" : "text-red-400"}`}>
          {feedback.message}
        </span>
      )}
      <button
        type="button"
        onClick={handleClick}
        disabled={sending}
        className="flex items-center gap-2 rounded-lg bg-red-600 px-4 py-2 text-sm font-bold text-white shadow-lg shadow-red-950/50 transition hover:bg-red-500 disabled:cursor-not-allowed disabled:opacity-60"
      >
        <span aria-hidden>🚨</span>
        {sending ? "Enviando…" : "PÁNICO"}
      </button>
    </div>
  );
}
