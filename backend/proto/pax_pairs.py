"""Carrega pares PA+perfil do PAX-Ray++ local (data/datasets/rx_masks_other), em grid reduzido por f."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2] / "data" / "datasets" / "rx_masks_other"


def pairs() -> list[tuple[str, dict, dict]]:
    g: dict = {}
    for line in open(ROOT / "manifest.jsonl"):
        r = json.loads(line)
        g.setdefault(r["group"], {})[r["view"]] = r
    return [(k, v["PA"], v["LATERAL"]) for k, v in sorted(g.items()) if "PA" in v and "LATERAL" in v]


def load_masks(rec: dict, f: int = 1) -> dict[str, np.ndarray]:
    out = {}
    for k in rec["extra"]["masks"]:
        m = np.asarray(Image.open(ROOT / "masks" / rec["id"] / f"{k}.png")) > 127
        if f > 1:
            h, w = m.shape
            m = m.reshape(h // f, f, w // f, f).mean((1, 3)) >= 0.5
        out[k] = m
    return out


def orient_lateral(L: dict[str, np.ndarray]):
    """Devolve (L_orientado com frente = colunas crescentes, flipped). Usa coluna vs esterno/coração."""
    ref = L.get("sternum") if L.get("sternum") is not None and L["sternum"].any() else L.get("spine")
    cs = np.where(L["spine"].any(0))[0].mean()
    cst = np.where(L["sternum"].any(0))[0].mean()
    flip = cs > cst
    if flip:
        L = {k: m[:, ::-1] for k, m in L.items()}
    return L, flip


def dice(a: np.ndarray, b: np.ndarray) -> float:
    s = a.sum() + b.sum()
    return float(2 * (a & b).sum() / s) if s else float("nan")
