"""Métricas volumétricas e de superfície entre máscaras 3D booleanas na mesma grade isotrópica (mm)."""
from __future__ import annotations

import math

import numpy as np
from scipy import ndimage as ndi


def _crop(a: np.ndarray, b: np.ndarray, pad: int = 2):
    u = a | b
    if not u.any():
        return a, b
    sl = []
    for ax in range(3):
        idx = np.where(u.any(tuple(i for i in range(3) if i != ax)))[0]
        sl.append(slice(max(0, idx.min() - pad), idx.max() + 1 + pad))
    return np.pad(a[tuple(sl)], pad), np.pad(b[tuple(sl)], pad)


def _surface(m: np.ndarray) -> np.ndarray:
    return m & ~ndi.binary_erosion(m, structure=ndi.generate_binary_structure(3, 1))


def overlap(pred: np.ndarray, gt: np.ndarray) -> dict:
    inter = float(np.logical_and(pred, gt).sum())
    sp, sg = float(pred.sum()), float(gt.sum())
    union = sp + sg - inter
    return {"dice": 2 * inter / (sp + sg) if sp + sg else math.nan, "iou": inter / union if union else math.nan}


def surface_distances(pred: np.ndarray, gt: np.ndarray, vox: float) -> dict:
    """HD95 = máx(p95(pred->gt), p95(gt->pred)); MSD = média simétrica das distâncias de superfície (mm)."""
    if not pred.any() or not gt.any():
        return {"hd95": math.nan, "msd": math.nan}
    p, g = _crop(pred, gt)
    sp, sg = _surface(p), _surface(g)
    dg = ndi.distance_transform_edt(~sg, sampling=vox)
    dp = ndi.distance_transform_edt(~sp, sampling=vox)
    a, b = dg[sp], dp[sg]
    return {"hd95": float(max(np.percentile(a, 95), np.percentile(b, 95))),
            "msd": float((a.sum() + b.sum()) / (a.size + b.size))}


def all_metrics(pred: np.ndarray, gt: np.ndarray, vox: float) -> dict:
    out = overlap(pred, gt)
    out.update(surface_distances(pred, gt, vox))
    return out


def shift_to_centroid(pred: np.ndarray, gt: np.ndarray) -> np.ndarray:
    """Translada `pred` (inteiro, em voxels) para que seu centróide coincida com o de `gt` (avaliação só de forma)."""
    if not pred.any() or not gt.any():
        return pred
    d = np.round(np.array(ndi.center_of_mass(gt)) - np.array(ndi.center_of_mass(pred))).astype(int)
    out = np.zeros_like(pred)
    src = [slice(max(0, -k), pred.shape[i] - max(0, k)) for i, k in enumerate(d)]
    dst = [slice(max(0, k), pred.shape[i] - max(0, -k)) for i, k in enumerate(d)]
    out[tuple(dst)] = pred[tuple(src)]
    return out


def bootstrap_ci(x, n: int = 2000, seed: int = 0, stat=np.mean) -> tuple[float, float, float]:
    x = np.asarray([v for v in x if v is not None and not (isinstance(v, float) and math.isnan(v))], float)
    if x.size == 0:
        return math.nan, math.nan, math.nan
    if x.size == 1:
        return float(stat(x)), math.nan, math.nan
    rng = np.random.default_rng(seed)
    bs = [stat(x[rng.integers(0, x.size, x.size)]) for _ in range(n)]
    return float(stat(x)), float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5))
