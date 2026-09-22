import { request } from "./apiClient.js";

export const authApi = {
  login: (username, password) => request("/api/auth/login", { method: "POST", body: { username, password } }),
};

export const eventsApi = {
  list: (token, { limit = 50 } = {}) => request(`/api/events?limit=${limit}`, { token }),
};

export const alertsApi = {
  list: (token, { limit = 50, status } = {}) => {
    const qs = new URLSearchParams({ limit: String(limit) });
    if (status) qs.set("status", status);
    return request(`/api/alerts?${qs.toString()}`, { token });
  },
  get: (token, alertId) => request(`/api/alerts/${alertId}`, { token }),
  acknowledge: (token, alertId) => request(`/api/alerts/${alertId}/acknowledge`, { method: "POST", token }),
  resolve: (token, alertId, note) =>
    request(`/api/alerts/${alertId}/resolve`, { method: "POST", token, body: { note } }),
  listNotes: (token, alertId) => request(`/api/alerts/${alertId}/notes`, { token }),
  addNote: (token, alertId, note) =>
    request(`/api/alerts/${alertId}/notes`, { method: "POST", token, body: { note } }),
  exportReport: (token, alertId) => request(`/api/alerts/${alertId}/export`, { token }),
};

export const camerasApi = {
  list: (token) => request("/api/cameras", { token }),
  create: (token, body) => request("/api/cameras", { method: "POST", token, body }),
  update: (token, cameraId, body) => request(`/api/cameras/${cameraId}`, { method: "PUT", token, body }),
  remove: (token, cameraId) => request(`/api/cameras/${cameraId}`, { method: "DELETE", token }),
};

export const fleetApi = {
  list: (token) => request("/api/fleet", { token }),
  add: (token, body) => request("/api/fleet", { method: "POST", token, body }),
  remove: (token, fleetId) => request(`/api/fleet/${fleetId}`, { method: "DELETE", token }),
};

export const occupancyApi = {
  current: (token) => request("/api/occupancy", { token }),
  history: (token, zoneName, { limit = 50 } = {}) =>
    request(`/api/occupancy/${encodeURIComponent(zoneName)}/history?limit=${limit}`, { token }),
};

export const queueApi = {
  list: (token) => request("/api/queue", { token }),
  history: (token, zoneName, { limit = 100 } = {}) =>
    request(`/api/queue/${encodeURIComponent(zoneName)}/history?limit=${limit}`, { token }),
};

export const watchlistApi = {
  list: (token) => request("/api/plates/watchlist", { token }),
  add: (token, body) => request("/api/plates/watchlist", { method: "POST", token, body }),
};

export const usersApi = {
  list: (token) => request("/api/users", { token }),
  create: (token, body) => request("/api/users", { method: "POST", token, body }),
  update: (token, userId, body) => request(`/api/users/${userId}`, { method: "PUT", token, body }),
  resetPassword: (token, userId, newPassword) =>
    request(`/api/users/${userId}/reset-password`, { method: "POST", token, body: { new_password: newPassword } }),
  remove: (token, userId) => request(`/api/users/${userId}`, { method: "DELETE", token }),
};

export const siteApi = {
  getProfile: (token) => request("/api/site/profile", { token }),
  setProfile: (token, businessType, reason) =>
    request("/api/site/profile", { method: "PUT", token, body: { business_type: businessType, reason } }),
  getHours: (token) => request("/api/site/hours", { token }),
  setHours: (token, { timezone, windows, closed_dates }, reason) =>
    request("/api/site/hours", { method: "PUT", token, body: { timezone, windows, closed_dates, reason } }),
  clearHours: (token, reason) => request("/api/site/hours/clear", { method: "POST", token, body: { reason } }),
};

export const rulesApi = {
  list: (token) => request("/api/alert-rules", { token }),
  setEnabled: (token, name, enabled, reason = null) =>
    request(`/api/alert-rules/${encodeURIComponent(name)}`, { method: "PATCH", token, body: { enabled, reason } }),
};

export const auditApi = {
  list: (token, { limit = 50, offset = 0, action } = {}) => {
    const qs = new URLSearchParams({ limit: String(limit), offset: String(offset) });
    if (action) qs.set("action", action);
    return request(`/api/audit-log?${qs.toString()}`, { token });
  },
  verify: (token) => request("/api/audit-log/verify", { token }),
};

export const incidentsApi = {
  panic: (token, body) => request("/api/incidents/panic", { method: "POST", token, body }),
};
