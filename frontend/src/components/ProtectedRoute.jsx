import { Navigate, Outlet } from "react-router-dom";
import { useAuth } from "../context/AuthContext.jsx";

/** roles: opcional — si se pasa, solo esos roles pueden ver la ruta (las
 * demás personas autenticadas se redirigen al resumen en vez de a login). */
export default function ProtectedRoute({ roles }) {
  const { isAuthenticated, role } = useAuth();

  if (!isAuthenticated) return <Navigate to="/login" replace />;
  if (roles && !roles.includes(role)) return <Navigate to="/" replace />;

  return <Outlet />;
}
