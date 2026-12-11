"""Self-test del importador YOLO -> COCO (`pipeline.py import-yolo`) y de los perfiles del
pipeline, con un dataset YOLO sintético (sin descargar nada ni entrenar). Corre con:
    python scripts/weapon_model/selftest_import_yolo.py
Requiere opencv-python y numpy."""

from __future__ import annotations

import argparse
import json
import py_compile
import subprocess
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import pipeline  # noqa: E402

W, H = 100, 50
RNG = np.random.default_rng(0)


def make_image(path: Path) -> None:
    cv2.imwrite(str(path), RNG.integers(0, 255, (H, W, 3), dtype=np.uint8))


def make_split(root: Path, name: str, n: int, labels: dict[int, str | None]) -> None:
    (root / name / "images").mkdir(parents=True)
    (root / name / "labels").mkdir(parents=True)
    for i in range(n):
        make_image(root / name / "images" / f"{name}_{i}.jpg")
        text = labels.get(i)
        if text is not None:  # None = ni siquiera hay archivo de etiquetas
            (root / name / "labels" / f"{name}_{i}.txt").write_text(text, encoding="utf-8")


def run_import(src: Path, dst: Path, **kw) -> tuple[dict, dict]:
    pipeline.DATASET_DIR = dst
    args = argparse.Namespace(src=str(src), classes=kw.get("classes", "smoke,fire"),
                              val_fraction=kw.get("val_fraction", 0.1), seed=0)
    pipeline.cmd_import_yolo(args)
    load = lambda n: json.loads((dst / "annotations" / f"instances_{n}.json").read_text(encoding="utf-8"))
    return load("train2017"), load("val2017")


def test_profiles() -> None:
    pipeline.use_profile("fire")
    assert pipeline.DEFAULT_EXP == "fire_nano" and pipeline.ONNX_NAME == "fire-smoke-yolox.onnx"
    assert pipeline.MODELS_DIR.parts[-2:] == ("fire-smoke-detector", "models")
    assert pipeline.DATASET_DIR.parts[-2:] == ("fire_model", "dataset")
    pipeline.use_profile("facecover")
    assert pipeline.DEFAULT_EXP == "facecover_nano" and pipeline.ONNX_NAME == "face-cover-yolox.onnx"
    assert pipeline.MODELS_DIR.parts[-2:] == ("face-cover-detector", "models")
    assert pipeline.DATASET_DIR.parts[-2:] == ("face_cover_model", "dataset")
    pipeline.use_profile("weapons")
    assert pipeline.DEFAULT_EXP == "weapons_nano" and pipeline.ONNX_NAME == "weapons-yolox.onnx"
    assert pipeline.MODELS_DIR.parts[-2:] == ("weapon-detector", "models"), "el perfil por defecto no cambió"
    print("OK: perfiles weapons (por defecto, intacto), fire y facecover")


def test_import_with_validation_split() -> None:
    pipeline.use_profile("fire")
    with tempfile.TemporaryDirectory() as tmp:
        src, dst = Path(tmp) / "dfire", Path(tmp) / "out"
        make_split(src, "train", 6, {
            0: "0 0.5 0.5 0.4 0.4\n",                       # humo centrado
            1: "1 0.95 0.5 0.2 0.5\n0 0.2 0.5 0.2 0.2\n",   # fuego que se sale del borde + humo
            2: "",                                           # negativo (archivo vacío)
            3: None,                                         # negativo (sin archivo)
            4: "1 0.5 0.5 0.0 0.0\n",                        # caja degenerada: se descarta
            5: "0 0.5 0.5 0.2 0.2\n\n",                      # línea en blanco tolerada
        })
        make_split(src, "valid", 2, {0: "1 0.5 0.5 0.5 0.5\n", 1: ""})
        make_split(src, "test", 2, {0: "0 0.5 0.5 0.5 0.5\n"})  # se ignora

        train, val = run_import(src, dst)
        assert [c["name"] for c in train["categories"]] == ["smoke", "fire"]
        assert [c["id"] for c in train["categories"]] == [1, 2], "ids 1-based: smoke=1, fire=2"
        assert len(train["images"]) == 6 and len(val["images"]) == 2
        assert (dst / "train2017" / "train_0.jpg").exists() and (dst / "val2017" / "valid_0.jpg").exists()
        assert not any((dst / d).exists() for d in ("test2017",)), "el split test no se importa"

        by_image = {}
        for a in train["annotations"]:
            by_image.setdefault(a["image_id"], []).append(a)
        assert by_image[1][0]["bbox"] == [30.0, 15.0, 40.0, 20.0] and by_image[1][0]["category_id"] == 1
        assert by_image[1][0]["area"] == 800.0
        fire, smoke = sorted(by_image[2], key=lambda a: a["category_id"], reverse=True)
        assert fire["category_id"] == 2 and fire["bbox"] == [85.0, 12.5, 15.0, 25.0], "la caja se recorta al borde derecho"
        assert 5 not in by_image, "la caja degenerada no genera anotación"
        assert {i["id"] for i in train["images"]} - set(by_image) == {3, 4, 5}, "los negativos siguen como imágenes"
        assert all(i["width"] == W and i["height"] == H for i in train["images"])
        assert len(val["annotations"]) == 1 and val["annotations"][0]["category_id"] == 2

        exp = Path(tmp) / "exps"
        pipeline.EXP_DIR = exp
        pipeline.cmd_make_exp(argparse.Namespace(exp_name=None, num_classes=None, epochs=7))
        exp_file = exp / "fire_nano.py"
        py_compile.compile(str(exp_file), doraise=True)
        text = exp_file.read_text(encoding="utf-8")
        assert "self.num_classes = 2" in text and "self.max_epoch = 7" in text and "perfil fire" in text
    print("OK: importa D-Fire-like -> COCO (bbox en px, recorte, negativos, ids, split test ignorado) y make-exp compila")


def test_import_without_validation_split() -> None:
    pipeline.use_profile("fire")
    with tempfile.TemporaryDirectory() as tmp:
        src, dst = Path(tmp) / "solo_train", Path(tmp) / "out"
        make_split(src, "train", 10, {i: "0 0.5 0.5 0.3 0.3\n" for i in range(10)})
        train, val = run_import(src, dst, val_fraction=0.2)
        assert len(val["images"]) == 2 and len(train["images"]) == 8
        assert not {i["file_name"] for i in train["images"]} & {i["file_name"] for i in val["images"]}, "sin solapamiento"
        train2, val2 = run_import(src, dst, val_fraction=0.2)
        assert [i["file_name"] for i in val2["images"]] == [i["file_name"] for i in val["images"]], "reproducible"

        flat = Path(tmp) / "plano"  # images/ y labels/ directamente
        (flat / "images").mkdir(parents=True), (flat / "labels").mkdir()
        for i in range(4):
            make_image(flat / "images" / f"f{i}.jpg")
        train3, val3 = run_import(flat, Path(tmp) / "out2", val_fraction=0.25)
        assert len(train3["images"]) + len(val3["images"]) == 4 and len(val3["images"]) == 1
    print("OK: sin split de validación se separa una fracción reproducible; acepta images/labels sin subcarpetas")


def test_bad_datasets_fail_loudly() -> None:
    pipeline.use_profile("fire")

    def expect_exit(src: Path, fragment: str, classes: str = "smoke,fire") -> None:
        try:
            run_import(src, Path(tempfile.mkdtemp()), classes=classes)
        except SystemExit as exc:
            assert fragment in str(exc), (fragment, str(exc))
            return
        raise AssertionError(f"debía fallar: {fragment}")

    with tempfile.TemporaryDirectory() as tmp:
        bad_class = Path(tmp) / "a"
        make_split(bad_class, "train", 2, {0: "2 0.5 0.5 0.2 0.2\n"})
        expect_exit(bad_class, "clase 2 fuera de rango")
        expect_exit(bad_class, "obligatorio", classes="")

        six_cols = Path(tmp) / "b"
        make_split(six_cols, "train", 2, {0: "0 0.5 0.5 0.2 0.2 0.1 0.1\n"})
        expect_exit(six_cols, "5 columnas")

        empty = Path(tmp) / "c"
        empty.mkdir()
        expect_exit(empty, "No encontré")
    print("OK: clase fuera de rango, formato distinto de 5 columnas, sin --classes o sin carpetas: falla con mensaje claro")


def test_fire_wrapper_cli() -> None:
    out = subprocess.run([sys.executable, str(HERE.parent / "fire_model" / "pipeline.py"), "import-yolo", "--help"],
                         capture_output=True, text=True)
    assert out.returncode == 0 and "--classes" in out.stdout, out.stderr
    print("OK: scripts/fire_model/pipeline.py (wrapper del perfil fire) arranca")


if __name__ == "__main__":
    test_profiles()
    test_import_with_validation_split()
    test_import_without_validation_split()
    test_bad_datasets_fail_loudly()
    test_fire_wrapper_cli()
    print("\nTodos los self-tests pasaron.")
