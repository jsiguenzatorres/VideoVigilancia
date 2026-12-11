# frontend — dashboard

React + Vite + React Router + Tailwind CSS v4. Consume `services/api-backend`
vía REST y el WebSocket `/ws/events` para alertas en vivo.

## Estructura

```
src/
  lib/
    apiClient.js   # fetch wrapper compartido (auth header, errores normalizados)
    api.js         # funciones por dominio (authApi, alertsApi, fleetApi, ...)
    push.js        # Web Push (VAPID) — ver docs/notificaciones-push.md
    hours.js       # helpers del horario de operación (días en español, resumen de ventanas)
  context/
    AuthContext.jsx        # sesión: token en localStorage, decodifica el JWT para username/role
    LiveAlertsContext.jsx  # un solo WebSocket para toda la app — feed + toasts
  components/
    Layout.jsx        # sidebar + topbar (incluye el botón de pánico, siempre visible)
    ProtectedRoute.jsx # exige sesión, opcionalmente un rol específico
    SeverityBadge.jsx, StatusBadge.jsx, PanicButton.jsx, ToastStack.jsx
    Sparkline.jsx     # sparkline SVG a mano, compartido por aforo y colas
  pages/
    LoginPage, DashboardPage, AlertsPage, AlertDetailPage, CamerasPage,
    OccupancyPage, FleetPage, WatchlistPage, UsersPage, SettingsPage,
    AlertRulesPage (/reglas), AuditLogPage (/auditoria, solo admin)
```

`OccupancyPage` (/aforo) incluye además la sección **"Colas y tiempos de espera"** (`GET /api/queue` + histórico por zona): por zona de cola muestra personas en cola, espera más larga/promedio y atendidos en los últimos 30 min, con alertas de color contra `max_length`/`max_wait_seconds` y aviso de datos desactualizados (>10 min).

`AlertRulesPage` también gestiona el **horario de operación** del sitio (zona horaria, ventanas por día, feriados; solo admin edita) y `CamerasPage` tiene el flag por cámara "Vigilar fuera de horario" (desmarcar en cámaras de 24 h).

## Desarrollo

```bash
npm install
npm run dev      # http://localhost:3000 — necesita api-backend corriendo (VITE_API_BASE_URL, default http://localhost:8000)
npm run build
```

## Decisiones

- **Sesión**: el JWT se guarda en `localStorage` y se decodifica en el cliente (sin verificar firma — solo para leer `username`/`role`/`exp` y adaptar la UI; el backend sigue siendo quien valida la firma en cada request). Se cierra sola cuando expira.
- **RBAC en la UI**: `admin` | `operator` | `viewer`. `operator` y `admin` pueden escribir (agregar notas, reconocer/resolver alertas, gestionar flota/watchlist); `viewer` solo lee. Solo `admin` ve "Usuarios" y "Bitácora de cambios"; "Reglas de alerta" la ven todos los roles, pero solo `admin` puede cambiarlas (los demás ven los controles deshabilitados). Esto es UX, no seguridad — la autorización real la sigue haciendo `api-backend` en cada endpoint (`require_role(...)`).
- **Tiempo real**: un solo WebSocket (`LiveAlertsContext`) para toda la app, con reconexión simple cada 3s si se cae. Alimenta tanto el feed del Resumen como los toasts que aparecen en cualquier página — complementa (no reemplaza) las notificaciones push del sistema operativo.
- **Sin librería de gráficos**: el histórico de aforo y las colas usan un sparkline SVG a mano (`components/Sparkline.jsx`) en vez de agregar una dependencia pesada — suficiente para la única vista que lo necesita.

## Qué falta (ver README raíz, "Próximos pasos")

Paginación real en Alertas/Eventos (hoy es solo `limit`, sin cursor ni
scroll infinito) — no debería importar hasta que el volumen de datos reales
lo justifique.
