"""Configura Telegram para las alertas: guarda token y chat_id en .env y envía una prueba.

Antes: en Telegram habla con @BotFather, crea un bot con /newbot y copia el token.
Uso (desde la raíz del repo, en una terminal interactiva):
    python scripts/configurar_telegram.py

Solo usa la librería estándar. El token se pide sin mostrarlo y nunca se imprime.
"""
from __future__ import annotations

import getpass
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ENV = Path(__file__).resolve().parent.parent / ".env"


def leer(clave: str) -> str:
    m = re.search(rf"^{clave}=(.*)$", ENV.read_text(encoding="utf-8"), re.M)
    return m.group(1).strip() if m else ""


def guardar(clave: str, valor: str) -> None:
    txt = ENV.read_text(encoding="utf-8")
    if re.search(rf"^{clave}=.*$", txt, re.M):
        txt = re.sub(rf"^{clave}=.*$", lambda _: f"{clave}={valor}", txt, flags=re.M)
    else:
        txt += f"\n{clave}={valor}\n"
    ENV.write_text(txt, encoding="utf-8")


def api(token: str, metodo: str, **params):
    url = f"https://api.telegram.org/bot{token}/{metodo}"
    data = urllib.parse.urlencode(params).encode() if params else None
    with urllib.request.urlopen(urllib.request.Request(url, data=data), timeout=15) as r:
        return json.load(r)


def main() -> int:
    if not ENV.exists():
        print("No existe .env: copia .env.example a .env primero.")
        return 1

    token = leer("TELEGRAM_BOT_TOKEN")
    if not token:
        token = getpass.getpass("Token del bot (no se muestra al escribir): ").strip()
    try:
        bot = api(token, "getMe")["result"]
    except urllib.error.HTTPError:
        print("Telegram rechazó el token. Revisa que lo copiaste completo desde @BotFather.")
        return 1
    guardar("TELEGRAM_BOT_TOKEN", token)
    print(f"Bot válido: @{bot['username']}")

    chat = leer("TELEGRAM_DEFAULT_CHAT_ID")
    if not chat:
        print(f"\nAbre Telegram, busca @{bot['username']}, pulsa Iniciar y escríbele cualquier mensaje.")
        print("Esperando tu mensaje (hasta 2 minutos)...")
        fin = time.time() + 120
        while time.time() < fin and not chat:
            for u in api(token, "getUpdates", timeout=5).get("result", []):
                msg = u.get("message") or u.get("my_chat_member") or {}
                if msg.get("chat", {}).get("type") == "private":
                    chat = str(msg["chat"]["id"])
            time.sleep(2)
        if not chat:
            print("No llegó ningún mensaje. Vuelve a correr el script cuando le hayas escrito al bot.")
            return 1
        guardar("TELEGRAM_DEFAULT_CHAT_ID", chat)
    print("Chat detectado y guardado.")

    api(token, "sendMessage", chat_id=chat, text="Prueba de Vigilancia: Telegram quedó configurado.")
    print("Mensaje de prueba enviado: revisa tu celular.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
