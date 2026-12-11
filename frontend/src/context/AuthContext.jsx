import { createContext, useContext, useEffect, useMemo, useState } from "react";
import { authApi } from "../lib/api.js";

const AuthContext = createContext(null);
const STORAGE_KEY = "vigilancia.token";

/** Decodifica el payload de un JWT sin verificar la firma — es seguro
 * porque el token viene de nuestro propio login, solo se usa para leer
 * username/role/exp y adaptar la UI (el backend sigue siendo quien valida
 * la firma en cada request). */
function decodeJwt(token) {
  try {
    const payload = token.split(".")[1];
    const base64 = payload.replace(/-/g, "+").replace(/_/g, "/");
    const padded = base64.padEnd(base64.length + ((4 - (base64.length % 4)) % 4), "=");
    return JSON.parse(atob(padded));
  } catch {
    return null;
  }
}

export function AuthProvider({ children }) {
  const [token, setTokenState] = useState(() => localStorage.getItem(STORAGE_KEY));
  const claims = useMemo(() => (token ? decodeJwt(token) : null), [token]);

  function setToken(newToken) {
    if (newToken) localStorage.setItem(STORAGE_KEY, newToken);
    else localStorage.removeItem(STORAGE_KEY);
    setTokenState(newToken);
  }

  function logout() {
    setToken(null);
  }

  // Cierra sesión sola cuando el JWT expira (JWT_EXPIRE_MINUTES en el backend).
  useEffect(() => {
    if (!claims?.exp) return undefined;
    const msLeft = claims.exp * 1000 - Date.now();
    if (msLeft <= 0) {
      logout();
      return undefined;
    }
    const timer = setTimeout(logout, msLeft);
    return () => clearTimeout(timer);
  }, [claims]);

  async function login(username, password) {
    const { access_token } = await authApi.login(username, password);
    setToken(access_token);
  }

  const value = {
    token,
    username: claims?.username ?? null,
    role: claims?.role ?? null,
    isAuthenticated: Boolean(token),
    login,
    logout,
  };

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth debe usarse dentro de <AuthProvider>");
  return ctx;
}
