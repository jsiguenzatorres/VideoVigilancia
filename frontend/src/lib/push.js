import { API_BASE } from "./apiClient.js";

// applicationServerKey debe ser un Uint8Array, pero el backend la sirve como
// base64url (mismo formato que genera scripts/generate_vapid_keys.py).
function urlBase64ToUint8Array(base64String) {
  const padding = "=".repeat((4 - (base64String.length % 4)) % 4);
  const base64 = (base64String + padding).replace(/-/g, "+").replace(/_/g, "/");
  const rawData = atob(base64);
  return Uint8Array.from([...rawData].map((c) => c.charCodeAt(0)));
}

export function isPushSupported() {
  return "serviceWorker" in navigator && "PushManager" in window;
}

/** Registra el service worker, pide permiso, se suscribe con la clave VAPID
 * pública del servidor, y guarda la suscripción en el backend (asociada al
 * usuario autenticado vía el JWT). Lanza un Error con mensaje legible si
 * algo falla en cualquier paso. */
export async function enablePushNotifications(token) {
  if (!isPushSupported()) {
    throw new Error("Este navegador no soporta notificaciones push");
  }

  const permission = await Notification.requestPermission();
  if (permission !== "granted") {
    throw new Error("Permiso de notificaciones denegado");
  }

  const keyResp = await fetch(`${API_BASE}/api/push/vapid-public-key`);
  if (!keyResp.ok) throw new Error("No se pudo obtener la clave VAPID del servidor");
  const { public_key: publicKey } = await keyResp.json();
  if (!publicKey) {
    throw new Error(
      "El servidor no tiene configurada VAPID_PUBLIC_KEY (ver scripts/generate_vapid_keys.py)"
    );
  }

  const registration = await navigator.serviceWorker.register("/sw.js");
  await navigator.serviceWorker.ready;

  let subscription = await registration.pushManager.getSubscription();
  if (!subscription) {
    subscription = await registration.pushManager.subscribe({
      userVisibleOnly: true,
      applicationServerKey: urlBase64ToUint8Array(publicKey),
    });
  }

  const subJson = subscription.toJSON();
  const resp = await fetch(`${API_BASE}/api/push/subscribe`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
    body: JSON.stringify({ endpoint: subJson.endpoint, keys: subJson.keys }),
  });
  if (!resp.ok) throw new Error("No se pudo registrar la suscripción en el servidor");

  return subscription;
}

export async function disablePushNotifications(token) {
  if (!isPushSupported()) return;

  const registration = await navigator.serviceWorker.getRegistration("/sw.js");
  const subscription = registration && (await registration.pushManager.getSubscription());
  if (subscription) await subscription.unsubscribe();

  await fetch(`${API_BASE}/api/push/subscribe`, {
    method: "DELETE",
    headers: { Authorization: `Bearer ${token}` },
  });
}
