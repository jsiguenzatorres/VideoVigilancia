import { NavLink, Outlet } from "react-router-dom";
import PanicButton from "./PanicButton.jsx";
import ToastStack from "./ToastStack.jsx";
import { useAuth } from "../context/AuthContext.jsx";
import { useLiveAlerts } from "../context/LiveAlertsContext.jsx";

const NAV_ITEMS = [
  { to: "/", label: "Resumen", icon: "📊", end: true },
  { to: "/alertas", label: "Alertas", icon: "🔔" },
  { to: "/camaras", label: "Cámaras", icon: "📷" },
  { to: "/aforo", label: "Aforo", icon: "👥" },
  { to: "/flota", label: "Flota autorizada", icon: "🚌" },
  { to: "/watchlist", label: "Placas vigiladas", icon: "🚗" },
  { to: "/reglas", label: "Reglas de alerta", icon: "🎚️" },
  { to: "/informes", label: "Informes", icon: "📈" },
  { to: "/privacidad", label: "Privacidad y retención", icon: "🔒", roles: ["admin", "operator"] },
  { to: "/rostros", label: "Lista de rostros", icon: "🧑", roles: ["admin", "operator"] },
  { to: "/diagnostico", label: "Diagnóstico", icon: "🩺", roles: ["admin"] },
  { to: "/usuarios", label: "Usuarios", icon: "🧑‍💼", roles: ["admin"] },
  { to: "/auditoria", label: "Bitácora de cambios", icon: "📜", roles: ["admin"] },
  { to: "/ajustes", label: "Ajustes", icon: "⚙️" },
];

function ConnectionDot({ connected }) {
  return (
    <span className="flex items-center gap-1.5 text-xs text-slate-400">
      <span className={`h-2 w-2 rounded-full ${connected ? "bg-emerald-500" : "bg-slate-600"}`} />
      {connected ? "En vivo" : "Sin conexión en vivo"}
    </span>
  );
}

export default function Layout() {
  const { username, role, logout } = useAuth();
  const { connected } = useLiveAlerts();

  const visibleItems = NAV_ITEMS.filter((item) => !item.roles || item.roles.includes(role));

  return (
    <div className="flex h-screen bg-slate-950 text-slate-100">
      <aside className="flex w-60 flex-col border-r border-slate-800 bg-slate-900/50">
        <div className="border-b border-slate-800 px-5 py-5">
          <h1 className="text-lg font-bold tracking-tight">Vigilancia</h1>
          <p className="text-xs text-slate-500">Panel de control</p>
        </div>
        <nav className="flex-1 space-y-1 px-3 py-4">
          {visibleItems.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={({ isActive }) =>
                `flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition ${
                  isActive
                    ? "bg-sky-500/15 text-sky-300"
                    : "text-slate-400 hover:bg-slate-800 hover:text-slate-100"
                }`
              }
            >
              <span aria-hidden>{item.icon}</span>
              {item.label}
            </NavLink>
          ))}
        </nav>
        <div className="border-t border-slate-800 px-5 py-4">
          <ConnectionDot connected={connected} />
        </div>
      </aside>

      <div className="flex flex-1 flex-col overflow-hidden">
        <header className="flex items-center justify-between border-b border-slate-800 bg-slate-900/30 px-6 py-3">
          <div>
            <p className="text-sm text-slate-400">
              Sesión: <span className="font-medium text-slate-200">{username}</span>{" "}
              <span className="text-slate-600">·</span> {role}
            </p>
          </div>
          <div className="flex items-center gap-4">
            <PanicButton />
            <button
              type="button"
              onClick={logout}
              className="rounded-lg border border-slate-700 px-3 py-2 text-sm text-slate-300 transition hover:bg-slate-800"
            >
              Cerrar sesión
            </button>
          </div>
        </header>

        <main className="flex-1 overflow-y-auto p-6">
          <Outlet />
        </main>
      </div>

      <ToastStack />
    </div>
  );
}
