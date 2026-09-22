"""Exporta un checkpoint COCO **pre-entrenado** de YOLOX a ONNX — sin
entrenar nada. Sirve para services/abandoned-object-detector, que solo
necesita las 80 clases estándar de COCO (incluye "backpack", "handbag",
"suitcase" — no hace falta ningún dataset ni entrenamiento propio, a
diferencia de weapon-detector).

YOLOX es Apache-2.0 (Megvii-BaseDetection/YOLOX) — código y pesos
pre-entrenados libres para uso comercial/privado sin licencia adicional. Ver
services/weapon-detector/README.md para la comparación completa contra
Ultralytics YOLOv8 (AGPL-3.0) que motivó usar YOLOX en este proyecto.

Uso:
    python scripts/export_stock_coco_model.py --variant s
    python scripts/export_stock_coco_model.py --variant tiny --dest services/behavior-detector/models

behavior-detector usa el mismo modelo, pero corre a ~8 fps: ahí conviene "tiny" o "nano" (entrada de 416 px).

Variantes (de más liviano/rápido a más preciso/lento): nano, tiny, s, m.
Para detectar bultos pequeños a distancia, "s" suele ser un mejor punto de
partida que "nano" — ajusta según tu hardware si el rendimiento no alcanza.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent
WORKDIR = HERE / "_coco_model_export"
YOLOX_DIR = WORKDIR / "YOLOX"
YOLOX_REPO_URL = "https://github.com/Megvii-BaseDetection/YOLOX.git"
CKPT_URL_TEMPLATE = "https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_{variant}.pth"

DEST_DIR = REPO_ROOT / "services" / "abandoned-object-detector" / "models"


def run(cmd: list[str], cwd: Path | None = None) -> None:
    print(f"$ {' '.join(cmd)}")
    subprocess.run(cmd, cwd=cwd, check=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--variant", default="s", choices=["nano", "tiny", "s", "m"])
    parser.add_argument("--dest", default=str(DEST_DIR), help="Carpeta destino del ONNX (por defecto, la de abandoned-object-detector)")
    args = parser.parse_args()

    WORKDIR.mkdir(parents=True, exist_ok=True)

    if not YOLOX_DIR.exists():
        run(["git", "clone", "--depth", "1", YOLOX_REPO_URL, str(YOLOX_DIR)])
    run([sys.executable, "-m", "pip", "install", "-v", "-e", "."], cwd=YOLOX_DIR)
    run([sys.executable, "-m", "pip", "install", "pycocotools", "loguru", "thop", "tabulate", "ninja"])

    ckpt_path = WORKDIR / f"yolox_{args.variant}.pth"
    if not ckpt_path.exists():
        url = CKPT_URL_TEMPLATE.format(variant=args.variant)
        print(f"Descargando checkpoint pre-entrenado {url} ...")
        urllib.request.urlretrieve(url, ckpt_path)  # noqa: S310

    output_name = WORKDIR / "coco-yolox.onnx"
    run(
        [
            sys.executable,
            "tools/export_onnx.py",
            "-n",
            f"yolox-{args.variant}",
            "-c",
            str(ckpt_path),
            "--output-name",
            str(output_name),
            "--input",
            "images",
            "--output",
            "output",
        ],
        cwd=YOLOX_DIR,
    )

    dest_dir = Path(args.dest)
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / "coco-yolox.onnx"
    shutil.copy(output_name, dest)
    print(f"\nModelo copiado a {dest}")
    print("Arranca el servicio que lo usa (abandoned-object-detector o behavior-detector) con su profile de docker compose.")


if __name__ == "__main__":
    main()
