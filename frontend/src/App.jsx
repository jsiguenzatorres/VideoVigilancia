import { useState } from "react";
import { fetchEvents, login } from "./api.js";

export default function App() {
  const [token, setToken] = useState(null);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [events, setEvents] = useState([]);
  const [error, setError] = useState(null);

  async function handleLogin(e) {
    e.preventDefault();
    setError(null);
    try {
      const { access_token } = await login(username, password);
      setToken(access_token);
      const data = await fetchEvents(access_token);
      setEvents(data);
    } catch (err) {
      setError(err.message);
    }
  }

  if (!token) {
    return (
      <div style={{ maxWidth: 320, margin: "80px auto", fontFamily: "sans-serif" }}>
        <h1>Vigilancia</h1>
        <p style={{ color: "#666", fontSize: 14 }}>
          Scaffold inicial — falta construir el dashboard real (Fase 5, ver README.md raíz).
        </p>
        <form onSubmit={handleLogin}>
          <div style={{ marginBottom: 8 }}>
            <input placeholder="Usuario" value={username} onChange={(e) => setUsername(e.target.value)} />
          </div>
          <div style={{ marginBottom: 8 }}>
            <input
              type="password"
              placeholder="Contraseña"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </div>
          <button type="submit">Entrar</button>
        </form>
        {error && <p style={{ color: "crimson" }}>{error}</p>}
      </div>
    );
  }

  return (
    <div style={{ maxWidth: 800, margin: "40px auto", fontFamily: "sans-serif" }}>
      <h1>Eventos recientes</h1>
      <table width="100%" cellPadding={6} style={{ borderCollapse: "collapse" }}>
        <thead>
          <tr style={{ textAlign: "left", borderBottom: "1px solid #ccc" }}>
            <th>Fecha</th>
            <th>Tipo</th>
            <th>Etiqueta</th>
            <th>Severidad</th>
          </tr>
        </thead>
        <tbody>
          {events.map((ev) => (
            <tr key={ev.id} style={{ borderBottom: "1px solid #eee" }}>
              <td>{new Date(ev.started_at).toLocaleString()}</td>
              <td>{ev.event_type}</td>
              <td>{ev.sub_label || ev.label}</td>
              <td>{ev.severity}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
