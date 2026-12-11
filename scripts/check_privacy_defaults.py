"""Comprueba que el reconocimiento facial y el de placas vienen APAGADOS en las
4 configuraciones de Frigate. Evidencia reproducible de la tarea T1 (ola 1):

    python scripts/check_privacy_defaults.py

Sale con código 1 si alguna config los trae encendidos. Requiere PyYAML."""

from __future__ import annotations

import sys
from pathlib import Path

import yaml

CONFIG_DIR = Path(__file__).resolve().parent.parent / "frigate" / "config"
FEATURES = ("lpr", "face_recognition")


def main() -> int:
    files = sorted(CONFIG_DIR.glob("config.*.yml"))
    if len(files) != 4:
        print(f"ERROR: se esperaban 4 configuraciones y hay {len(files)}: {[f.name for f in files]}")
        return 1

    failed = False
    for path in files:
        config = yaml.safe_load(path.read_text(encoding="utf-8"))
        for feature in FEATURES:
            enabled = (config.get(feature) or {}).get("enabled")
            # Una cámara no puede reactivarlo en silencio: se revisa también por cámara.
            per_camera = [
                name for name, cam in (config.get("cameras") or {}).items()
                if isinstance(cam, dict) and (cam.get(feature) or {}).get("enabled") is True
            ]
            ok = enabled is False and not per_camera
            failed |= not ok
            extra = f" (encendido en cámaras: {per_camera})" if per_camera else ""
            print(f"{'OK ' if ok else 'FALLA'} {path.name}: {feature}.enabled = {enabled}{extra}")
    print("\nTodo apagado por defecto." if not failed else "\nHay funciones biométricas encendidas por defecto.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
