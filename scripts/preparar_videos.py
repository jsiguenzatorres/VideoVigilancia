"""Prepara los clips de la prueba con videos (docs/prueba-con-videos.md).

Toma cada archivo de pruebas/videos/originales/ cuyo nombre (sin extensión) sea una cámara de
frigate/config/config.video.yml (bodega, caja, entrada, estacionamiento) y deja pruebas/videos/<cámara>.mp4
en 1280x720, H.264, 15 fps y sin audio, que es lo que go2rtc publica sin recodificar. Los videos verticales
quedan centrados con bandas negras; la rotación del celular se respeta.

Usa el ffmpeg de la imagen de Frigate (no hace falta instalar ffmpeg). Requiere Docker Desktop encendido.

Uso:
  python scripts/preparar_videos.py               # convierte todo lo que haya en originales/
  python scripts/preparar_videos.py --sintetico   # clips de prueba sin personas (solo comprueba el circuito)
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
VIDEOS = RAIZ / "pruebas" / "videos"
CAMARAS = ("bodega", "caja", "entrada", "estacionamiento")
FFMPEG = "/usr/lib/ffmpeg/7.0/bin/ffmpeg"
SALIDA = [
    "-vf", "scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2,fps=15",
    "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-g", "30", "-pix_fmt", "yuv420p", "-an",
]


def ffmpeg(*args: str) -> None:
    cmd = ["docker", "compose", "run", "--rm", "--no-deps", "-T", "-v", f"{VIDEOS}:/v", "--entrypoint", FFMPEG,
           "frigate", "-hide_banner", "-loglevel", "error", "-y", *args]
    subprocess.run(cmd, cwd=RAIZ, check=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sintetico", action="store_true", help="genera bodega.mp4 y caja.mp4 de prueba (sin personas)")
    a = ap.parse_args()

    if a.sintetico:
        for cam in ("bodega", "caja"):
            print(f"Generando {cam}.mp4 sintético (20 s)...", flush=True)
            ffmpeg("-f", "lavfi", "-i", f"testsrc2=size=1280x720:rate=15:duration=20", *SALIDA, f"/v/{cam}.mp4")
        print("Listo. Sirve para ver que go2rtc y Frigate leen los clips; no hay personas que detectar.")
        return 0

    originales = sorted(p for p in (VIDEOS / "originales").glob("*") if p.is_file())
    hechos = 0
    for p in originales:
        if p.stem.lower() not in CAMARAS:
            print(f"Se omite {p.name}: el nombre debe ser una cámara ({', '.join(CAMARAS)})")
            continue
        print(f"Convirtiendo {p.name} -> {p.stem.lower()}.mp4 ...", flush=True)
        ffmpeg("-i", f"/v/originales/{p.name}", *SALIDA, f"/v/{p.stem.lower()}.mp4")
        hechos += 1
    if not hechos:
        print(f"No hay clips que convertir en {VIDEOS / 'originales'}")
        return 1
    print(f"{hechos} clip(s) listos. Reinicia Frigate para que los tome: docker compose restart frigate")
    return 0


if __name__ == "__main__":
    sys.exit(main())
