export const API_BASE = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";

export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

/** Wrapper de fetch compartido por todos los módulos de lib/api.js: agrega
 * el header de auth, serializa el body, y normaliza errores (usa el
 * `detail` que devuelve FastAPI cuando existe). */
export async function request(path, { method = "GET", token, body } = {}) {
  const headers = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body !== undefined) headers["Content-Type"] = "application/json";

  const resp = await fetch(`${API_BASE}${path}`, {
    method,
    headers,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });

  if (resp.status === 204) return null;

  const text = await resp.text();
  let data = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = text;
    }
  }

  if (!resp.ok) {
    const detail = data && typeof data === "object" ? data.detail : null;
    const message = typeof detail === "string" ? detail : `Error ${resp.status} en ${path}`;
    throw new ApiError(message, resp.status);
  }

  return data;
}
