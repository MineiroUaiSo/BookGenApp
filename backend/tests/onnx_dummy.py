"""ONNX minusculo (sem torch) para testar app/rx/seg_onnx.py: cada canal k e um detector de FAIXA de intensidade
(|x - nivel_k| < tol) -> 0/1 float; mais um model card com sha256. Entrada (1,1,S,S) ja normalizada por percentis."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np


def make_dummy(dirpath: Path, task: str, channels: list[str], levels: list[float], size: int = 128,
               tol: float = 0.06, name: str = "medlens_rx_frontal.onnx", sha_override: str | None = None,
               write_card: bool = True) -> Path:
    import onnx
    from onnx import TensorProto, helper, numpy_helper

    C = len(channels)
    centers = numpy_helper.from_array(np.array(levels, np.float32).reshape(1, C, 1, 1), "centers")
    tol_t = numpy_helper.from_array(np.array(tol, np.float32), "tol")
    nodes = [helper.make_node("Sub", ["image", "centers"], ["d"]),
             helper.make_node("Abs", ["d"], ["ad"]),
             helper.make_node("Less", ["ad", "tol"], ["b"]),
             helper.make_node("Cast", ["b"], ["prob"], to=TensorProto.FLOAT)]
    g = helper.make_graph(nodes, "dummy", [helper.make_tensor_value_info("image", TensorProto.FLOAT, [1, 1, size, size])],
                          [helper.make_tensor_value_info("prob", TensorProto.FLOAT, [1, C, size, size])],
                          initializer=[centers, tol_t])
    m = helper.make_model(g, opset_imports=[helper.make_opsetid("", 17)])
    m.ir_version = 9
    onnx.checker.check_model(m)
    dirpath.mkdir(parents=True, exist_ok=True)
    p = dirpath / name
    onnx.save(m, str(p))
    if write_card:
        sha = sha_override or hashlib.sha256(p.read_bytes()).hexdigest()
        card = {"name": name, "task": task, "version": "dummy", "channels": channels, "img_size": size,
                "onnx": {"sha256": sha}, "adult_only": True, "pediatric_validated": False}
        (dirpath / (p.stem + ".model_card.json")).write_text(json.dumps(card))
    return p


def frontal_image(size: int = 128) -> np.ndarray:
    """Imagem com niveis 0.2/0.4/0.6/0.8/1.0 = right_lung(image-left)/left_lung/heart/right_clav/left_clav; fundo 0."""
    x = np.zeros((size, size), np.float32)
    s = size / 128.0
    sl = lambda a, b: slice(int(a * s), int(b * s))  # noqa: E731
    x[sl(20, 100), sl(15, 55)] = 0.2
    x[sl(20, 100), sl(75, 115)] = 0.4
    x[sl(60, 105), sl(50, 80)] = 0.6
    x[sl(8, 13), sl(15, 50)] = 0.8
    x[sl(8, 13), sl(78, 113)] = 1.0
    return x


def perfil_image(size: int = 128, spine_right: bool = True) -> np.ndarray:
    """Niveis 0.15 heart, 0.3 spine, 0.45 sternum, 0.6 trachea, 0.75 aorta, 0.9 lung_field... diaphragm=1.0 (canto)."""
    x = np.zeros((size, size), np.float32)
    s = size / 128.0
    sl = lambda a, b: slice(int(a * s), int(b * s))  # noqa: E731
    x[sl(60, 100), sl(30, 60)] = 0.15
    x[sl(10, 120), sl(100, 112)] = 0.3
    x[sl(20, 70), sl(12, 20)] = 0.45
    x[sl(10, 45), sl(62, 70)] = 0.6
    x[sl(30, 60), sl(72, 80)] = 0.75
    x[sl(30, 58), sl(36, 60)] = 0.9
    x[sl(108, 116), sl(20, 90)] = 1.0
    return x if spine_right else x[:, ::-1].copy()
