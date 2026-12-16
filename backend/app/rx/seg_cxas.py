"""Optional CXAS (Chest X-ray Anatomy Segmentation, Seibold et al.; code + weights MIT, research tool) via SUBPROCESS.

OFF by default: set MEDLENS_RX_CXAS=1. CXAS lives in its own venv (MEDLENS_CXAS_PYTHON, default
~/medlens-venvs/cxas/bin/python) and is called through app/rx/cxas_runner.py (JSON on stdout + PNG masks in a temp dir).
Any problem (flag off, venv/weights missing, timeout, bad JSON) returns None -> the caller keeps the current behaviour.
Roles (R6, MEDLENS_RX_CXAS=1):
  * PERFIL: heart, aorta, trachea, spine, sternum come from CXAS (origin "cxas"), REPLACING the geometric priors of the
    heuristic; MedLens keeps lung_field + diaphragm (image signal). Spine/aorta are clipped at the posterior
    costophrenic recess (thoracic segments only). CXAS spine-vs-sternum also SETS the image side of the spine.
    Evidence: docs/benchmarks/trilha_r6_G0_log.md (20 real IU laterals: heart 20/20, spine 20/20, sternum 20/20,
    trachea 19/20, aorta ~18/20) + PAX-Ray++ Dice in trilha_r6_cxas_perfil_log.md.
  * FRONTAL: aorta and trachea from CXAS replace PSPNet/heuristic (PAX-Ray++ Dice aorta 0.90 x 0.18, trachea 0.86 x
    0.59; trilha_r2_cxas_log.md). Lungs/heart stay PSPNet (CTR calibrated on them), except the paediatric gate.
  * Anything else: only FILLS structures the base pipeline does not produce (sternum, ribs, clavicles...).
"""
from __future__ import annotations

import json
import logging
import os
import subprocess
import tempfile
from pathlib import Path
from typing import Optional

import numpy as np

log = logging.getLogger(__name__)

RUNNER = Path(__file__).with_name("cxas_runner.py")
DEFAULT_PY = Path.home() / "medlens-venvs" / "cxas" / "bin" / "python"
# keys CXAS may add (only when the base pipeline did not produce them). Runner key -> MedLens structure key.
KEY_OUT = {"sternum": "sternum", "aorta": "aorta", "spine": "spine", "trachea": "trachea",
           "left_clavicle": "left_clavicle", "right_clavicle": "right_clavicle",
           "left_scapula": "left_scapula", "right_scapula": "right_scapula",
           "left_hemidiaphragm": "left_diaphragm", "right_hemidiaphragm": "right_diaphragm"}
CXAS_KEYS = set(KEY_OUT.values()) | {"ribs"}
# lateral: hemidiaphragm masks follow the CT label convention (extend behind the dome) and duplicate MedLens' diaphragm
LATERAL_NO_FILL = {"left_diaphragm", "right_diaphragm"}
LATERAL_REPLACE = ("heart", "aorta", "trachea", "spine", "sternum")
LATERAL_CLIP = ("spine", "aorta")       # thoracic segments only (below the recess = lumbar spine / abdominal aorta)
FRONTAL_PREFER = ("aorta", "trachea")
LAT_MIN_SEP = 0.10                     # spine vs sternum/heart centroid separation (fraction of width) to trust the side
MAX_SIDE = 1024   # runner input cap (docs/research/rx_pediatria_modelos_eval.md §6.5)


def python_path() -> Path:
    return Path(os.environ.get("MEDLENS_CXAS_PYTHON", str(DEFAULT_PY)))


def enabled() -> bool:
    """Flag on AND venv python + runner present."""
    if os.environ.get("MEDLENS_RX_CXAS", "0").lower() not in ("1", "true", "on", "yes"):
        return False
    return python_path().exists() and RUNNER.exists()


def _timeout() -> float:
    try:
        return float(os.environ.get("MEDLENS_RX_CXAS_TIMEOUT", "180"))
    except ValueError:
        return 180.0


def _run(cmd: list[str], timeout: float) -> subprocess.CompletedProcess:
    """Isolated so tests can stub the subprocess."""
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)  # noqa: S603


def segment(img_u8: np.ndarray, view_class: str) -> Optional[dict[str, np.ndarray]]:
    """Run CXAS on a grayscale uint8 image. Returns {medlens_key: bool mask (same shape as img)} or None."""
    if not enabled():
        return None
    from PIL import Image
    try:
        with tempfile.TemporaryDirectory(prefix="medlens_cxas_") as td:
            src = Path(td) / "in.png"
            im_in = Image.fromarray(np.asarray(img_u8, np.uint8))
            if max(im_in.size) > MAX_SIDE:   # CXAS was OOM-killed on a 4020x4892 film; masks are resized back below
                im_in.thumbnail((MAX_SIDE, MAX_SIDE), Image.BILINEAR)
            im_in.save(src)
            cmd = [str(python_path()), "-I", str(RUNNER), "--out", str(Path(td) / "out"), "--view",
                   "lateral" if view_class == "lateral" else "frontal", str(src)]
            proc = _run(cmd, _timeout())
            lines = [ln for ln in (proc.stdout or "").strip().splitlines() if ln.strip()]
            res = json.loads(lines[-1]) if lines else {}
            if not res.get("ok") or not res.get("results"):
                log.warning("CXAS failed: %s", res.get("error") or (proc.stderr or "")[-200:])
                return None
            masks = {}
            for key, p in res["results"][0]["masks"].items():
                im = Image.open(p).convert("L")
                if im.size != (img_u8.shape[1], img_u8.shape[0]):
                    im = im.resize((img_u8.shape[1], img_u8.shape[0]), Image.NEAREST)
                masks[key] = np.asarray(im) > 127
            return masks
    except Exception as e:  # timeout, missing weights, bad JSON, ...
        log.warning("CXAS unavailable: %s", e)
        return None


def resize_mask(m: np.ndarray, shape: tuple[int, int]) -> np.ndarray:
    if m.shape == tuple(shape):
        return m.astype(bool)
    from PIL import Image
    return np.asarray(Image.fromarray(m.astype(np.uint8) * 255).resize((shape[1], shape[0]), Image.NEAREST)) > 127


def _cx(m: Optional[np.ndarray]) -> Optional[float]:
    if m is None or not m.any():
        return None
    return float(np.nonzero(m)[1].mean())


def lateral_posterior(cx: Optional[dict[str, np.ndarray]]) -> Optional[str]:
    """Image side of the spine ('left'|'right') from CXAS: spine centroid vs sternum (or heart) centroid.
    None when CXAS has no spine, no anterior reference, the two disagree, or they are too close to call."""
    if not cx:
        return None
    sx = _cx(cx.get("spine"))
    if sx is None:
        return None
    W = cx["spine"].shape[1]
    sides = []
    for ref in ("sternum", "heart"):
        rx = _cx(cx.get(ref))
        if rx is not None and abs(sx - rx) >= LAT_MIN_SEP * W:
            sides.append("left" if sx < rx else "right")
    if not sides or len(set(sides)) > 1:
        return None
    return sides[0]


def thoracic_floor(cx: Optional[dict[str, np.ndarray]], lung_field: Optional[np.ndarray],
                   shape: tuple[int, int]) -> Optional[int]:
    """Row of the posterior costophrenic recess (~ T12/L1, where the aorta crosses the diaphragm) in `shape`
    coordinates: lowest lung row on the SPINE side of the lung field (the MedLens field can leak down the anterior
    abdominal wall, which must not lower the floor). Lung = CXAS lungs when present (the lateral model usually
    returns them empty), else MedLens lung_field. None when there is no lung."""
    lungs = [cx[k] for k in ("left_lung", "right_lung") if cx and k in cx and cx[k].any()]
    if lungs:
        m = resize_mask(np.logical_or.reduce(lungs), shape)
    elif lung_field is not None and lung_field.any():
        m = resize_mask(lung_field, shape)
    else:
        return None
    cols = np.nonzero(m.any(axis=0))[0]
    sp = cx.get("spine") if cx else None
    if sp is not None and sp.any() and len(cols):
        sx = float(np.nonzero(resize_mask(sp, shape))[1].mean())
        mid = 0.5 * (cols.min() + cols.max())
        keep = cols[cols <= mid] if sx <= mid else cols[cols >= mid]
        if len(keep):
            sub = np.zeros_like(m)
            sub[:, keep] = m[:, keep]
            m = sub
    rows = np.nonzero(m.any(axis=1))[0]
    return int(rows.max()) if len(rows) else None


def lateral_masks(cx: Optional[dict[str, np.ndarray]], shape: tuple[int, int],
                  lung_field: Optional[np.ndarray] = None) -> dict[str, np.ndarray]:
    """CXAS masks that REPLACE the lateral priors (resized to `shape`). Needs heart AND spine (else {} -> caller
    keeps the heuristic). Spine/aorta are cut below the posterior recess (+2% of height): thoracic spine and
    thoracic aorta only, which is what a chest lateral reports (clearer than separate 'coluna lombar'/'aorta
    abdominal' labels on a film that only partly shows them). Without a lung to locate the recess nothing is cut and
    `_thoracic_floor` is absent."""
    if not cx or not all(k in cx and cx[k].any() for k in ("heart", "spine")):
        return {}
    floor = thoracic_floor(cx, lung_field, shape)
    out: dict[str, np.ndarray] = {}
    for k in LATERAL_REPLACE:
        m = cx.get(k)
        if m is None or not m.any():
            continue
        m = resize_mask(m, shape).copy()
        if floor is not None and k in LATERAL_CLIP:
            m[min(shape[0], floor + int(0.02 * shape[0]) + 1):] = False
        if m.any():
            out[k] = m
    if floor is not None:
        out["_thoracic_floor"] = np.array([floor])
    return out


def fill_masks(cx: dict[str, np.ndarray], have: set[str], view_class: str = "frontal") -> dict[str, np.ndarray]:
    """Masks CXAS adds: only keys not already produced by the base pipeline."""
    out: dict[str, np.ndarray] = {}
    for src, dst in KEY_OUT.items():
        if view_class == "lateral" and dst in LATERAL_NO_FILL:
            continue
        if dst not in have and src in cx and cx[src].any():
            out[dst] = cx[src]
    if "ribs" not in have:
        ribs = [cx[k] for k in ("ribs_left", "ribs_right") if k in cx]
        if ribs:
            out["ribs"] = np.logical_or.reduce(ribs)
    return out
