"""Entrena el detector de fuego/humo: el mismo pipeline YOLOX (Apache-2.0) que el de
armas, con el perfil "fire". Ver scripts/fire_model/README.md.

    python scripts/fire_model/pipeline.py import-yolo --src RUTA/D-Fire --classes smoke,fire
    python scripts/fire_model/pipeline.py make-exp --epochs 50
    python scripts/fire_model/pipeline.py setup
    python scripts/fire_model/pipeline.py train --device 0
    python scripts/fire_model/pipeline.py export
    python scripts/fire_model/pipeline.py validate --image RUTA/foto_con_fuego.jpg
"""

import importlib.util
import sys
from pathlib import Path

_BASE = Path(__file__).resolve().parent.parent / "weapon_model" / "pipeline.py"
_spec = importlib.util.spec_from_file_location("weapon_model_pipeline", _BASE)
_pipeline = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = _pipeline
_spec.loader.exec_module(_pipeline)

if __name__ == "__main__":
    _pipeline.main(default_profile="fire")
