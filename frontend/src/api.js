const API_BASE = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";

export async function login(username, password) {
  const resp = await fetch(`${API_BASE}/api/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username, password }),
  });
  if (!resp.ok) throw new Error("Credenciales inválidas");
  return resp.json(); // { access_token, token_type }
}

export async function fetchEvents(token) {
  const resp = await fetch(`${API_BASE}/api/events`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!resp.ok) throw new Error("No se pudieron cargar los eventos");
  return resp.json();
}
