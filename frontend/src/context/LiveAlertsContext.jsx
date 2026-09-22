import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { API_BASE } from "../lib/apiClient.js";
import { useAuth } from "./AuthContext.jsx";

const LiveAlertsContext = createContext(null);
const MAX_ALERTS = 100;
const RECONNECT_DELAY_MS = 3000;
const TOAST_DURATION_MS = 8000;

/** Un solo WebSocket para toda la app (ver services/api-backend/app/ws.py) —
 * vive en un provider de alto nivel para que cualquier página pueda mostrar
 * el feed en vivo y para que los toasts aparezcan sin importar en qué
 * pantalla esté el operador cuando llega una alerta crítica. */
export function LiveAlertsProvider({ children }) {
  const { token, isAuthenticated } = useAuth();
  const [alerts, setAlerts] = useState([]);
  const [toasts, setToasts] = useState([]);
  const [connected, setConnected] = useState(false);
  const wsRef = useRef(null);

  useEffect(() => {
    if (!isAuthenticated || !token) {
      setAlerts([]);
      return undefined;
    }

    let cancelled = false;
    let reconnectTimer;

    function connect() {
      const wsUrl = `${API_BASE.replace(/^http/, "ws")}/ws/events?token=${encodeURIComponent(token)}`;
      const ws = new WebSocket(wsUrl);
      wsRef.current = ws;

      ws.onopen = () => setConnected(true);

      ws.onclose = () => {
        setConnected(false);
        if (!cancelled) reconnectTimer = setTimeout(connect, RECONNECT_DELAY_MS);
      };

      ws.onerror = () => ws.close();

      ws.onmessage = (event) => {
        let alert;
        try {
          alert = JSON.parse(event.data);
        } catch {
          return;
        }
        setAlerts((prev) => [alert, ...prev].slice(0, MAX_ALERTS));

        const toastId = `${alert.alert_id ?? "alerta"}-${Date.now()}`;
        setToasts((prev) => [...prev, { id: toastId, alert }]);
        setTimeout(() => {
          setToasts((prev) => prev.filter((t) => t.id !== toastId));
        }, TOAST_DURATION_MS);
      };
    }

    connect();
    return () => {
      cancelled = true;
      clearTimeout(reconnectTimer);
      wsRef.current?.close();
    };
  }, [isAuthenticated, token]);

  const dismissToast = useCallback((id) => {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  }, []);

  return (
    <LiveAlertsContext.Provider value={{ alerts, toasts, connected, dismissToast }}>
      {children}
    </LiveAlertsContext.Provider>
  );
}

export function useLiveAlerts() {
  const ctx = useContext(LiveAlertsContext);
  if (!ctx) throw new Error("useLiveAlerts debe usarse dentro de <LiveAlertsProvider>");
  return ctx;
}
