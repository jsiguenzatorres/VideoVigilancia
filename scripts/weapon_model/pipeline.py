"""Pipeline de entrenamiento de un modelo propio de detección de armas,
usando YOLOX (Megvii-BaseDetection/YOLOX, Apache-2.0) en vez de Ultralytics
YOLOv8 — ver services/weapon-detector/README.md para la explicación completa
de por qué (Ultralytics YOLOv8 es AGPL-3.0 y, según su propia licencia,
requiere pagar una "Enterprise License" incluso para uso puramente interno
si no quieres abrir todo el código de este proyecto bajo AGPL-3.0).

Este script NO reimplementa el entrenamiento de YOLOX: clona su repo oficial
y ejecuta sus propias herramientas (`tools/train.py`, `tools/export_onnx.py`),
igual que el resto de este proyecto orquesta a Frigate sin modificarlo. Lo
único propio aquí es: descargar tu dataset de Roboflow, generar el archivo
de experimento (Exp) apuntando a él, y encadenar los pasos.

Requisitos que TÚ debes aportar (no se pueden automatizar desde aquí):
  - Una cuenta gratuita de Roboflow (universe.roboflow.com) y tu API key
    (Settings -> API Keys). El plan gratuito es suficiente para exportar
    datasets públicos de Roboflow Universe.
  - Python 3.9-3.11 con PyTorch instalado (`pip install torch torchvision`;
    usa la variante CUDA si tienes GPU NVIDIA — entrenar en CPU es posible
    pero mucho más lento).
  - Tiempo/cómputo: entrenar YOLOX-nano en CPU sobre un dataset de varios
    miles de imágenes puede tardar muchas horas. Si no tienes GPU propia,
    Google Colab (nivel gratuito, con GPU T4) es una opción sin costo para
    correr `train` — sube esta carpeta y corre los mismos comandos ahí.

PERFILES: el mismo pipeline entrena el detector de armas (perfil "weapons", por defecto)
el de fuego/humo (perfil "fire", scripts/fire_model/) y el de rostro cubierto (perfil
"facecover", scripts/face_cover_model/): usa el wrapper de cada carpeta o `--profile`. Cada perfil tiene su propio dataset,
experimento y ONNX; comparten el clon de YOLOX y el checkpoint nano.

Subcomandos:
    python pipeline.py download  --workspace W --project P --version N --api-key KEY
    python pipeline.py import-yolo --src DIR --classes smoke,fire   # dataset YOLO local (ej. D-Fire)
    python pipeline.py make-exp  [--num-classes N] [--exp-name weapons_nano]
    python pipeline.py setup     # clona YOLOX + descarga el checkpoint pre-entrenado
    python pipeline.py train     [--epochs 50] [--batch-size 8] [--device cpu|0]
    python pipeline.py export    [--exp-name weapons_nano]
    python pipeline.py validate  [--image PATH]
    python pipeline.py all ...   # encadena download -> make-exp -> setup -> train -> export -> validate

Todo se descarga/genera dentro de esta misma carpeta (scripts/weapon_model/),
que ya está listada en .gitignore salvo los propios scripts .py, para no
versionar datasets ni checkpoints pesados.
"""

from __future__ import annotations

import argparse
import json
import random
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent
YOLOX_DIR = HERE / "YOLOX"  # compartido por todos los perfiles


@dataclass(frozen=True)
class Profile:
    name: str
    work_dir: Path  # dataset/ y exps/ de este perfil
    exp_name: str
    onnx_name: str
    models_dir: Path  # donde se copia el ONNX exportado
    service_dir: Path  # servicio cuyo detector usa `validate`
    detector_class: str
    detector_kwargs: dict
    env_hint: str  # texto final con las variables del .env


PROFILES = {
    "weapons": Profile(
        name="weapons",
        work_dir=HERE,
        exp_name="weapons_nano",
        onnx_name="weapons-yolox.onnx",
        models_dir=REPO_ROOT / "services" / "weapon-detector" / "models",
        service_dir=REPO_ROOT / "services" / "weapon-detector",
        detector_class="WeaponDetector",
        detector_kwargs={"model_format": "yolox"},
        env_hint=(
            "WEAPON_DETECTOR_MODEL_FORMAT=yolox, WEAPON_DETECTOR_MODEL_PATH=/app/models/weapons-yolox.onnx, "
            "y WEAPON_DETECTOR_LABELS=<las clases impresas al preparar el dataset, en ese orden>"
        ),
    ),
    "facecover": Profile(
        name="facecover",
        work_dir=HERE.parent / "face_cover_model",
        exp_name="facecover_nano",
        onnx_name="face-cover-yolox.onnx",
        models_dir=REPO_ROOT / "services" / "face-cover-detector" / "models",
        service_dir=REPO_ROOT / "services" / "face-cover-detector",
        detector_class="FaceCoverDetector",
        detector_kwargs={},
        env_hint=(
            "FACE_COVER_MODEL_PATH=/app/models/face-cover-yolox.onnx, FACE_COVER_LABELS=<las clases impresas al preparar "
            "el dataset, en ese orden> y FACE_COVER_ALERT_LABELS=<las que deben alertar según la política del sitio>"
        ),
    ),
    "fire": Profile(
        name="fire",
        work_dir=HERE.parent / "fire_model",
        exp_name="fire_nano",
        onnx_name="fire-smoke-yolox.onnx",
        models_dir=REPO_ROOT / "services" / "fire-smoke-detector" / "models",
        service_dir=REPO_ROOT / "services" / "fire-smoke-detector",
        detector_class="FireSmokeDetector",
        detector_kwargs={},
        env_hint=(
            "FIRE_SMOKE_MODEL_PATH=/app/models/fire-smoke-yolox.onnx y "
            "FIRE_SMOKE_LABELS=<las clases impresas al preparar el dataset, en ese orden>"
        ),
    ),
}

# Se reasignan en use_profile(); las funciones de abajo leen estos nombres.
DATASET_DIR = EXP_DIR = MODELS_DIR = None
DEFAULT_EXP = ONNX_NAME = ""
_PROFILE: Profile = PROFILES["weapons"]


def use_profile(name: str) -> None:
    global DATASET_DIR, EXP_DIR, MODELS_DIR, DEFAULT_EXP, ONNX_NAME, _PROFILE
    _PROFILE = PROFILES[name]
    DATASET_DIR = _PROFILE.work_dir / "dataset"
    EXP_DIR = _PROFILE.work_dir / "exps"
    MODELS_DIR = _PROFILE.models_dir
    DEFAULT_EXP = _PROFILE.exp_name
    ONNX_NAME = _PROFILE.onnx_name


use_profile("weapons")

YOLOX_REPO_URL = "https://github.com/Megvii-BaseDetection/YOLOX.git"
YOLOX_NANO_CKPT_URL = "https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_nano.pth"


def _run(cmd: list[str], cwd: Path | None = None) -> None:
    print(f"$ {' '.join(cmd)}" + (f"   (cwd={cwd})" if cwd else ""))
    subprocess.run(cmd, cwd=cwd, check=True)


# ---------------------------------------------------------------------------
# download: baja un dataset de Roboflow Universe en formato COCO y lo
# reorganiza al layout que espera YOLOX (data_dir/{train2017,val2017}/ +
# data_dir/annotations/instances_{train,val}2017.json).
# ---------------------------------------------------------------------------


def cmd_download(args: argparse.Namespace) -> None:
    url = (
        f"https://api.roboflow.com/{args.workspace}/{args.project}/{args.version}/coco"
        f"?api_key={args.api_key}"
    )
    print(f"Consultando export de Roboflow: {args.workspace}/{args.project}/v{args.version} (formato coco)")
    with urllib.request.urlopen(url) as resp:  # noqa: S310 - URL fija de la API pública de Roboflow
        meta = json.loads(resp.read().decode("utf-8"))

    link = (meta.get("export") or {}).get("link")
    if not link:
        raise SystemExit(f"La respuesta de Roboflow no trae export.link: {meta}")

    DATASET_DIR.mkdir(parents=True, exist_ok=True)
    zip_path = DATASET_DIR / "roboflow_export.zip"
    print(f"Descargando dataset a {zip_path} ...")
    urllib.request.urlretrieve(link, zip_path)  # noqa: S310

    extract_dir = DATASET_DIR / "_raw"
    if extract_dir.exists():
        shutil.rmtree(extract_dir)
    with zipfile.ZipFile(zip_path) as zf:
        zf.extractall(extract_dir)

    # Roboflow exporta típicamente train/valid/test con _annotations.coco.json
    # en cada subcarpeta. YOLOX espera data_dir/{train2017,val2017}/ +
    # data_dir/annotations/instances_{train,val}2017.json.
    mapping = {"train": "train2017", "valid": "val2017"}
    ann_dir = DATASET_DIR / "annotations"
    ann_dir.mkdir(parents=True, exist_ok=True)

    for src_name, dst_name in mapping.items():
        src = extract_dir / src_name
        if not src.is_dir():
            print(f"AVISO: no se encontró la carpeta '{src_name}' en el export — ¿el dataset no tiene split de validación?")
            continue

        dst = DATASET_DIR / dst_name
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(src, dst)

        coco_json = dst / "_annotations.coco.json"
        target_json = ann_dir / f"instances_{dst_name}.json"
        if coco_json.exists():
            shutil.move(str(coco_json), target_json)
        else:
            print(f"AVISO: no se encontró _annotations.coco.json en {src}")

    if not (ann_dir / "instances_val2017.json").exists() and (ann_dir / "instances_train2017.json").exists():
        print(
            "AVISO: no hay split de validación en este dataset — se copia el de "
            "entrenamiento como validación (solo para poder correr el pipeline; "
            "las métricas de eval no serán representativas)."
        )
        shutil.copytree(DATASET_DIR / "train2017", DATASET_DIR / "val2017", dirs_exist_ok=True)
        shutil.copy(ann_dir / "instances_train2017.json", ann_dir / "instances_val2017.json")

    with open(ann_dir / "instances_train2017.json", encoding="utf-8") as f:
        categories = json.load(f)["categories"]
    labels = [c["name"] for c in sorted(categories, key=lambda c: c["id"])]
    print(f"\nDataset listo en {DATASET_DIR}")
    print(f"Clases detectadas (en este orden — guárdalo, lo necesitas para las etiquetas del .env): {labels}")


# ---------------------------------------------------------------------------
# import-yolo: convierte un dataset YOLO (txt) ya descargado a mano — ej. D-Fire,
# que se distribuye por OneDrive/Kaggle y no se puede bajar por script — al mismo
# layout COCO que espera YOLOX. Las clases se indican EXPLÍCITAMENTE porque un
# .txt de YOLO solo trae el índice, no el nombre (compruébalo en la doc del dataset).
# ---------------------------------------------------------------------------

_IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp"}


def _find_splits(src: Path) -> dict[str, Path]:
    """Devuelve {'train': dir, 'val': dir|None...}; cada dir contiene images/ y labels/."""
    names = {"train": ("train",), "val": ("val", "valid", "validation"), "test": ("test",)}
    found = {}
    for key, candidates in names.items():
        for c in candidates:
            if (src / c / "images").is_dir() and (src / c / "labels").is_dir():
                found[key] = src / c
                break
    if not found and (src / "images").is_dir() and (src / "labels").is_dir():
        found["train"] = src
    return found


def _read_yolo_labels(label_file: Path, num_classes: int, width: int, height: int) -> list[tuple[int, list[float]]]:
    boxes = []
    if not label_file.exists():  # imagen sin archivo de etiquetas = negativo
        return boxes
    for lineno, line in enumerate(label_file.read_text(encoding="utf-8").splitlines(), 1):
        parts = line.split()
        if not parts:
            continue
        if len(parts) != 5:
            raise SystemExit(f"{label_file}:{lineno}: se esperaban 5 columnas (clase cx cy w h), hay {len(parts)}")
        cls, cx, cy, w, h = int(parts[0]), *map(float, parts[1:])
        if not 0 <= cls < num_classes:
            raise SystemExit(
                f"{label_file}:{lineno}: clase {cls} fuera de rango — --classes tiene {num_classes} nombres (0..{num_classes - 1})"
            )
        x1, y1 = max(0.0, (cx - w / 2) * width), max(0.0, (cy - h / 2) * height)
        x2, y2 = min(float(width), (cx + w / 2) * width), min(float(height), (cy + h / 2) * height)
        if x2 - x1 < 1 or y2 - y1 < 1:
            continue  # caja degenerada
        boxes.append((cls, [round(x1, 2), round(y1, 2), round(x2 - x1, 2), round(y2 - y1, 2)]))
    return boxes


def _convert_split(images: list[Path], labels_dir: Path, dst_dir: Path, classes: list[str]) -> dict:
    import cv2

    dst_dir.mkdir(parents=True, exist_ok=True)
    coco = {
        "images": [],
        "annotations": [],
        "categories": [{"id": i + 1, "name": name} for i, name in enumerate(classes)],
    }
    ann_id = 1
    for image_id, img_path in enumerate(images, 1):
        frame = cv2.imread(str(img_path))
        if frame is None:
            print(f"AVISO: no se pudo leer {img_path}, se omite")
            continue
        height, width = frame.shape[:2]
        shutil.copy2(img_path, dst_dir / img_path.name)
        coco["images"].append({"id": image_id, "file_name": img_path.name, "width": width, "height": height})
        for cls, bbox in _read_yolo_labels(labels_dir / f"{img_path.stem}.txt", len(classes), width, height):
            coco["annotations"].append(
                {"id": ann_id, "image_id": image_id, "category_id": cls + 1, "bbox": bbox,
                 "area": round(bbox[2] * bbox[3], 2), "iscrowd": 0}
            )
            ann_id += 1
    return coco


def cmd_import_yolo(args: argparse.Namespace) -> None:
    classes = [c.strip() for c in args.classes.split(",") if c.strip()]
    if not classes:
        raise SystemExit("--classes es obligatorio, en el orden de los índices del dataset (ej. D-Fire: smoke,fire)")
    src = Path(args.src)
    splits = _find_splits(src)
    if "train" not in splits:
        raise SystemExit(
            f"No encontré {src}/train/{{images,labels}} (ni images/ y labels/ directamente). "
            "Revisa la estructura del dataset descargado."
        )

    def list_images(split_dir: Path) -> list[Path]:
        return sorted(p for p in (split_dir / "images").iterdir() if p.suffix.lower() in _IMAGE_SUFFIXES)

    train_images = list_images(splits["train"])
    train_labels = splits["train"] / "labels"
    if "val" in splits:
        val_images, val_labels = list_images(splits["val"]), splits["val"] / "labels"
    else:
        rng = random.Random(args.seed)
        shuffled = train_images[:]
        rng.shuffle(shuffled)
        n_val = max(1, int(len(shuffled) * args.val_fraction))
        val_images, val_labels = sorted(shuffled[:n_val]), train_labels
        train_images = sorted(shuffled[n_val:])
        print(f"El dataset no trae split de validación: se separa {args.val_fraction:.0%} del entrenamiento ({n_val} imágenes).")

    for name in ("train2017", "val2017"):
        if (DATASET_DIR / name).exists():
            shutil.rmtree(DATASET_DIR / name)
    ann_dir = DATASET_DIR / "annotations"
    ann_dir.mkdir(parents=True, exist_ok=True)

    summary = {}
    for name, images, labels_dir in (("train2017", train_images, train_labels), ("val2017", val_images, val_labels)):
        coco = _convert_split(images, labels_dir, DATASET_DIR / name, classes)
        (ann_dir / f"instances_{name}.json").write_text(json.dumps(coco), encoding="utf-8")
        per_class = {c: sum(1 for a in coco["annotations"] if a["category_id"] == i + 1) for i, c in enumerate(classes)}
        negatives = len(coco["images"]) - len({a["image_id"] for a in coco["annotations"]})
        summary[name] = (len(coco["images"]), per_class, negatives)

    print(f"\nDataset listo en {DATASET_DIR}")
    for name, (n_img, per_class, negatives) in summary.items():
        print(f"  {name}: {n_img} imágenes ({negatives} sin objetos = negativos), cajas por clase: {per_class}")
    print(f"Clases (en este orden — guárdalo, lo necesitas para las etiquetas del .env): {classes}")


# ---------------------------------------------------------------------------
# make-exp: genera un archivo de experimento YOLOX (nano) apuntando a
# DATASET_DIR, con el número de clases leído del propio dataset descargado.
# ---------------------------------------------------------------------------

EXP_TEMPLATE = '''#!/usr/bin/env python3
# Generado por scripts/weapon_model/pipeline.py make-exp (perfil {profile}) — no editar a mano,
# volver a generar si cambias de dataset. Basado en el exp de ejemplo oficial
# de YOLOX (exps/example/custom/yolox_s.py, Apache-2.0) combinado con los
# hiperparámetros de exps/default/yolox_nano.py para una variante nano
# (liviana, apta para CPU/edge, consistente con los 3 FPS con los que este
# proyecto ya lee el stream en app/stream_reader.py).
import os

import torch.nn as nn

from yolox.exp import Exp as MyExp


class Exp(MyExp):
    def __init__(self):
        super().__init__()
        self.depth = 0.33
        self.width = 0.25
        self.input_size = (640, 640)
        self.test_size = (640, 640)
        self.mosaic_scale = (0.5, 1.5)
        self.random_size = (10, 20)
        self.mosaic_prob = 0.5
        self.enable_mixup = False
        self.exp_name = os.path.split(os.path.realpath(__file__))[1].split(".")[0]

        self.data_dir = r"{data_dir}"
        self.train_ann = "instances_train2017.json"
        self.val_ann = "instances_val2017.json"
        self.num_classes = {num_classes}

        self.max_epoch = {max_epoch}
        self.data_num_workers = 2
        self.eval_interval = 5

    def get_model(self, sublinear=False):
        def init_yolo(M):
            for m in M.modules():
                if isinstance(m, nn.BatchNorm2d):
                    m.eps = 1e-3
                    m.momentum = 0.03

        if "model" not in self.__dict__:
            from yolox.models import YOLOPAFPN, YOLOX, YOLOXHead

            in_channels = [256, 512, 1024]
            # depthwise=True: lo que distingue a la variante "nano" (más liviana)
            backbone = YOLOPAFPN(self.depth, self.width, in_channels=in_channels, act=self.act, depthwise=True)
            head = YOLOXHead(self.num_classes, self.width, in_channels=in_channels, act=self.act, depthwise=True)
            self.model = YOLOX(backbone, head)

        self.model.apply(init_yolo)
        self.model.head.initialize_biases(1e-2)
        return self.model
'''


def cmd_make_exp(args: argparse.Namespace) -> None:
    ann_file = DATASET_DIR / "annotations" / "instances_train2017.json"
    if not ann_file.exists():
        raise SystemExit(f"No existe {ann_file} — corre primero 'pipeline.py download'.")

    with open(ann_file, encoding="utf-8") as f:
        num_classes = args.num_classes or len(json.load(f)["categories"])

    EXP_DIR.mkdir(parents=True, exist_ok=True)
    exp_path = EXP_DIR / f"{args.exp_name or DEFAULT_EXP}.py"
    exp_path.write_text(
        EXP_TEMPLATE.format(
            data_dir=str(DATASET_DIR), num_classes=num_classes, max_epoch=args.epochs, profile=_PROFILE.name
        ),
        encoding="utf-8",
    )
    print(f"Experimento generado en {exp_path} (num_classes={num_classes}, max_epoch={args.epochs})")


# ---------------------------------------------------------------------------
# setup: clona YOLOX (Apache-2.0) e instala su checkpoint nano pre-entrenado
# (transfer learning) — ambos oficiales de Megvii-BaseDetection, sin ninguna
# cuenta ni licencia de pago.
# ---------------------------------------------------------------------------


def cmd_setup(args: argparse.Namespace) -> None:
    if not YOLOX_DIR.exists():
        _run(["git", "clone", "--depth", "1", YOLOX_REPO_URL, str(YOLOX_DIR)])
    else:
        print(f"{YOLOX_DIR} ya existe, se omite el clone.")

    _run([sys.executable, "-m", "pip", "install", "-v", "-e", "."], cwd=YOLOX_DIR)
    _run([sys.executable, "-m", "pip", "install", "pycocotools", "loguru", "thop", "tabulate", "ninja"])

    ckpt_path = HERE / "yolox_nano.pth"
    if not ckpt_path.exists():
        print(f"Descargando checkpoint pre-entrenado de YOLOX-nano a {ckpt_path} ...")
        urllib.request.urlretrieve(YOLOX_NANO_CKPT_URL, ckpt_path)  # noqa: S310
    else:
        print(f"{ckpt_path} ya existe, se omite la descarga.")

    print("\nListo. Siguiente paso: python pipeline.py train")


# ---------------------------------------------------------------------------
# train / export / validate
# ---------------------------------------------------------------------------


def cmd_train(args: argparse.Namespace) -> None:
    exp_path = EXP_DIR / f"{args.exp_name or DEFAULT_EXP}.py"
    ckpt_path = HERE / "yolox_nano.pth"
    if not exp_path.exists():
        raise SystemExit(f"No existe {exp_path} — corre primero 'pipeline.py make-exp'.")
    if not (YOLOX_DIR / "tools" / "train.py").exists():
        raise SystemExit(f"No existe {YOLOX_DIR} — corre primero 'pipeline.py setup'.")

    cmd = [
        sys.executable,
        "tools/train.py",
        "-f",
        str(exp_path),
        "-d",
        "0" if args.device != "cpu" else "0",
        "-b",
        str(args.batch_size),
        "--fp16" if args.device != "cpu" else "",
        "-o",
    ]
    cmd = [c for c in cmd if c]  # quita "--fp16" vacío si es CPU
    if ckpt_path.exists():
        cmd += ["-c", str(ckpt_path)]
    if args.device == "cpu":
        # YOLOX usa `-d` como cantidad de GPUs; en CPU no aplica -d/-o (occupy) ni fp16.
        cmd = [c for c in cmd if c not in {"-d", "0", "-o"}]

    print(
        "\nAVISO: entrenar en CPU puede tardar muchas horas incluso con YOLOX-nano. "
        "Si no tienes GPU local, considera correr este mismo comando en Google Colab "
        "(nivel gratuito con GPU T4) subiendo esta carpeta.\n"
    )
    _run(cmd, cwd=YOLOX_DIR)


def cmd_export(args: argparse.Namespace) -> None:
    exp_name = args.exp_name or DEFAULT_EXP
    ckpt = args.checkpoint or (YOLOX_DIR / "YOLOX_outputs" / exp_name / "best_ckpt.pth")
    exp_path = EXP_DIR / f"{exp_name}.py"
    if not Path(ckpt).exists():
        raise SystemExit(f"No existe el checkpoint {ckpt} — ¿ya corriste 'pipeline.py train'?")

    output_name = _PROFILE.work_dir / ONNX_NAME
    _run(
        [
            sys.executable,
            "tools/export_onnx.py",
            "-f",
            str(exp_path),
            "-c",
            str(ckpt),
            "--output-name",
            str(output_name),
            "--input",
            "images",
            "--output",
            "output",
        ],
        cwd=YOLOX_DIR,
    )

    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    dest = MODELS_DIR / ONNX_NAME
    shutil.copy(output_name, dest)
    print(f"\nModelo copiado a {dest}")
    print(f"Configura en tu .env: {_PROFILE.env_hint}.")


def cmd_validate(args: argparse.Namespace) -> None:
    """Carga el ONNX exportado con la MISMA clase de detector que usa el servicio
    en producción (services/<servicio>/app/inference.py, según el perfil) y
    corre una inferencia de prueba — sobre una imagen real si se pasa
    --image, o sobre ruido aleatorio si no (solo para confirmar que el grafo
    ONNX carga y las formas de tensor encajan; no valida precisión)."""
    sys.path.insert(0, str(_PROFILE.service_dir))
    import importlib

    import numpy as np

    detector_cls = getattr(importlib.import_module("app.inference"), _PROFILE.detector_class)

    model_path = args.model or (MODELS_DIR / ONNX_NAME)
    if not Path(model_path).exists():
        raise SystemExit(f"No existe {model_path} — corre primero 'pipeline.py export'.")

    detector = detector_cls(model_path=str(model_path), confidence_threshold=0.25, **_PROFILE.detector_kwargs)

    if args.image:
        import cv2

        frame = cv2.imread(args.image)
        if frame is None:
            raise SystemExit(f"No se pudo leer la imagen {args.image}")
    else:
        rng = np.random.default_rng(0)
        frame = rng.integers(0, 255, size=(720, 1280, 3), dtype=np.uint8)
        print("Sin --image: usando ruido aleatorio solo para validar que el grafo ONNX carga y corre.")

    detections = detector.detect(frame)
    print(f"OK: inferencia ejecutada sin errores. {len(detections)} detección(es) sobre el umbral 0.25:")
    for d in detections:
        print(f"  {d}")


def cmd_all(args: argparse.Namespace) -> None:
    cmd_download(args)
    cmd_make_exp(args)
    cmd_setup(args)
    cmd_train(args)
    cmd_export(args)
    cmd_validate(args)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--profile", choices=sorted(PROFILES), default=None, help="weapons (por defecto) | fire | facecover")
    sub = parser.add_subparsers(dest="command", required=True)

    p_download = sub.add_parser("download", help="Descarga un dataset de Roboflow Universe en formato COCO")
    p_download.add_argument("--workspace", required=True, help="ej. 'zakira' en universe.roboflow.com/zakira/...")
    p_download.add_argument("--project", required=True, help="ej. 'weapon-detection-using-yolov8-tcxzx'")
    p_download.add_argument("--version", required=True, type=int)
    p_download.add_argument("--api-key", required=True, help="Tu API key gratuita de Roboflow (Settings -> API Keys)")
    p_download.set_defaults(func=cmd_download)

    p_yolo = sub.add_parser("import-yolo", help="Convierte un dataset YOLO (txt) descargado a mano al layout COCO de YOLOX")
    p_yolo.add_argument("--src", required=True, help="Carpeta del dataset (con train/images, train/labels, ...)")
    p_yolo.add_argument("--classes", required=True, help="Nombres en el orden de los índices, ej. 'smoke,fire' (D-Fire)")
    p_yolo.add_argument("--val-fraction", type=float, default=0.1, help="Si no hay split de validación, fracción del train")
    p_yolo.add_argument("--seed", type=int, default=0)
    p_yolo.set_defaults(func=cmd_import_yolo)

    p_exp = sub.add_parser("make-exp", help="Genera el archivo de experimento YOLOX-nano")
    p_exp.add_argument("--exp-name", default=None, help="Por defecto, el del perfil (weapons_nano / fire_nano)")
    p_exp.add_argument("--num-classes", type=int, default=None, help="Por defecto, se detecta del dataset descargado")
    p_exp.add_argument("--epochs", type=int, default=50)
    p_exp.set_defaults(func=cmd_make_exp)

    p_setup = sub.add_parser("setup", help="Clona YOLOX e instala el checkpoint nano pre-entrenado")
    p_setup.set_defaults(func=cmd_setup)

    p_train = sub.add_parser("train", help="Entrena (fine-tuning sobre el checkpoint nano)")
    p_train.add_argument("--exp-name", default=None)
    p_train.add_argument("--batch-size", type=int, default=8)
    p_train.add_argument("--device", default="cpu", help="'cpu' o el índice de GPU, ej. '0'")
    p_train.set_defaults(func=cmd_train)

    p_export = sub.add_parser("export", help="Exporta el mejor checkpoint a ONNX")
    p_export.add_argument("--exp-name", default=None)
    p_export.add_argument("--checkpoint", default=None, help="Por defecto usa YOLOX_outputs/<exp-name>/best_ckpt.pth")
    p_export.set_defaults(func=cmd_export)

    p_validate = sub.add_parser("validate", help="Prueba que el ONNX exportado carga y corre inferencia")
    p_validate.add_argument("--model", default=None)
    p_validate.add_argument("--image", default=None, help="Imagen de prueba; si se omite, usa ruido aleatorio")
    p_validate.set_defaults(func=cmd_validate)

    p_all = sub.add_parser("all", help="Encadena download -> make-exp -> setup -> train -> export -> validate")
    p_all.add_argument("--workspace", required=True)
    p_all.add_argument("--project", required=True)
    p_all.add_argument("--version", required=True, type=int)
    p_all.add_argument("--api-key", required=True)
    p_all.add_argument("--exp-name", default=None)
    p_all.add_argument("--num-classes", type=int, default=None)
    p_all.add_argument("--epochs", type=int, default=50)
    p_all.add_argument("--batch-size", type=int, default=8)
    p_all.add_argument("--device", default="cpu")
    p_all.add_argument("--checkpoint", default=None)
    p_all.add_argument("--model", default=None)
    p_all.add_argument("--image", default=None)
    p_all.set_defaults(func=cmd_all)

    return parser


def main(default_profile: str = "weapons") -> None:
    args = build_parser().parse_args()
    use_profile(args.profile or default_profile)
    args.func(args)


if __name__ == "__main__":
    main()
