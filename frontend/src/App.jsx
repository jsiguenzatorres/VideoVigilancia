import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import Layout from "./components/Layout.jsx";
import ProtectedRoute from "./components/ProtectedRoute.jsx";
import { AuthProvider } from "./context/AuthContext.jsx";
import { LiveAlertsProvider } from "./context/LiveAlertsContext.jsx";
import AlertDetailPage from "./pages/AlertDetailPage.jsx";
import AlertRulesPage from "./pages/AlertRulesPage.jsx";
import AlertsPage from "./pages/AlertsPage.jsx";
import AuditLogPage from "./pages/AuditLogPage.jsx";
import CamerasPage from "./pages/CamerasPage.jsx";
import DashboardPage from "./pages/DashboardPage.jsx";
import DoctorPage from "./pages/DoctorPage.jsx";
import FacesPage from "./pages/FacesPage.jsx";
import FleetPage from "./pages/FleetPage.jsx";
import LoginPage from "./pages/LoginPage.jsx";
import OccupancyPage from "./pages/OccupancyPage.jsx";
import PrivacyPage from "./pages/PrivacyPage.jsx";
import ReportsPage from "./pages/ReportsPage.jsx";
import SettingsPage from "./pages/SettingsPage.jsx";
import UsersPage from "./pages/UsersPage.jsx";
import WatchlistPage from "./pages/WatchlistPage.jsx";

export default function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <LiveAlertsProvider>
          <Routes>
            <Route path="/login" element={<LoginPage />} />

            <Route element={<ProtectedRoute />}>
              <Route element={<Layout />}>
                <Route index element={<DashboardPage />} />
                <Route path="alertas" element={<AlertsPage />} />
                <Route path="alertas/:alertId" element={<AlertDetailPage />} />
                <Route path="camaras" element={<CamerasPage />} />
                <Route path="aforo" element={<OccupancyPage />} />
                <Route path="flota" element={<FleetPage />} />
                <Route path="watchlist" element={<WatchlistPage />} />
                <Route path="reglas" element={<AlertRulesPage />} />
                <Route path="informes" element={<ReportsPage />} />
                <Route path="ajustes" element={<SettingsPage />} />

                <Route element={<ProtectedRoute roles={["admin", "operator"]} />}>
                  <Route path="privacidad" element={<PrivacyPage />} />
                  <Route path="rostros" element={<FacesPage />} />
                </Route>

                <Route element={<ProtectedRoute roles={["admin"]} />}>
                  <Route path="usuarios" element={<UsersPage />} />
                  <Route path="auditoria" element={<AuditLogPage />} />
                  <Route path="diagnostico" element={<DoctorPage />} />
                </Route>
              </Route>
            </Route>

            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </LiveAlertsProvider>
      </AuthProvider>
    </BrowserRouter>
  );
}
