"""Figuras da bancada C4 para 1–2 casos (precisa de `run --save-vol`).

    python -m bench.recon3d_gt.figures s0029 s0499 --out ../docs/benchmarks/recon3d_gt_fig

Por caso: <cid>_entradas.png (DRR PA/perfil com máscaras ideais e do pipeline), <cid>_3d.png (TC-verdade × casco
visual × template, condições "ideal realista" e "pipeline real") e <cid>_cortes.png (cortes coronal/axial/sagital pelo
coração: verdade preenchida, contornos dos métodos). Derivado de TC do TotalSegmentator (CC BY 4.0).
"""
from __future__ import annotations

import argparse
import base64
import io
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402
from scipy import ndimage as ndi  # noqa: E402

from bench.recon3d_gt.drr import EVAL_KEYS, UPSAMPLE  # noqa: E402
from bench.recon3d_gt.run import DATA  # noqa: E402

COL = {"right_lung": "#3b82f6", "left_lung": "#06b6d4", "heart": "#ef4444", "aorta": "#f97316", "trachea": "#22c55e",
       "spine": "#eab308", "sternum": "#a8a29e", "ribs_left": "#d6d3d1", "ribs_right": "#d6d3d1"}
ALPHA = {"right_lung": 0.18, "left_lung": 0.18, "ribs_left": 0.25, "ribs_right": 0.25}
ATTR = "TC: TotalSegmentator v2 (Wasserthal et al., CC BY 4.0). DRR sintético; aproximação, não TC nem RX clínico."


def _contours(ax, m, color, lw=1.0, ls="-"):
    if m is not None and m.any():
        ax.contour(m.astype(float), levels=[0.5], colors=[color], linewidths=lw, linestyles=ls)


def fig_inputs(cid: str, out: Path):
    gt = np.load(DATA / "vol" / f"{cid}_gt.npz")
    pa = np.asarray(Image.open(DATA / "drr" / f"{cid}_pa.png"))
    lat = np.asarray(Image.open(DATA / "drr" / f"{cid}_lat.png"))
    from app.schemas import RXImageAnalysis
    pipe = {}
    for v in ("pa", "lat"):
        p = DATA / "pipeline" / f"{cid}_{v}.json"
        if p.exists():
            a = RXImageAnalysis.model_validate_json(p.read_text())
            pipe[v] = {s.key: np.asarray(Image.open(io.BytesIO(base64.b64decode(s.mask_png_b64))).convert("L")) > 127
                       for s in a.structures if s.mask_png_b64}
    fig, axs = plt.subplots(1, 4, figsize=(16, 4.6))
    up = lambda m: np.repeat(np.repeat(m, UPSAMPLE, 0), UPSAMPLE, 1)
    for ax, img, title in zip(axs, (pa, lat, pa, lat), ("PA: máscaras ideais", "Perfil: máscaras ideais",
                                                         "PA: pipeline real", "Perfil: pipeline real")):
        ax.imshow(img, cmap="gray")
        ax.set_title(title, fontsize=10)
        ax.axis("off")
    for k in EVAL_KEYS:
        _contours(axs[0], up(gt[k].any(2)), COL[k])
        _contours(axs[1], up(gt[k].any(1)), COL[k])
    pc = {"lung_field": "#60a5fa", "mediastinum": "#a855f7", "diaphragm": "#14b8a6"}
    for i, v in ((2, "pa"), (3, "lat")):
        for k, m in pipe.get(v, {}).items():
            _contours(axs[i], m, COL.get(k, pc.get(k, "#ffffff")))
    fig.suptitle(f"{cid}: entradas 2D (DRR paralelo, {UPSAMPLE}x)\n{ATTR}", fontsize=9)
    fig.tight_layout()
    fig.savefig(out / f"{cid}_entradas.png", dpi=80)
    plt.close(fig)


def _render(ax, vols: dict, title: str):
    from mpl_toolkits.mplot3d.art3d import Poly3DCollection
    from skimage import measure
    for k in EVAL_KEYS:
        m = vols.get(k)
        if m is None or not m.any():
            continue
        v = ndi.zoom(m.astype(np.float32), 0.5, order=1)
        v = np.pad(ndi.gaussian_filter(v, 0.6), 1)
        if v.max() < 0.5:
            continue
        verts, faces, _, _ = measure.marching_cubes(v, 0.5, step_size=1)
        # V[s,l,p] -> X = l (direita do paciente à esquerda do observador), Y = p (profundidade), Z = -s
        xyz = np.column_stack([verts[:, 1], verts[:, 2], -verts[:, 0]])
        pc = Poly3DCollection(xyz[faces], alpha=ALPHA.get(k, 0.85), facecolor=COL[k], edgecolor="none")
        ax.add_collection3d(pc)
    ax.set_title(title, fontsize=9)
    ax.view_init(elev=12, azim=-62)
    ax.set_axis_off()


def fig_3d(cid: str, out: Path):
    gt = dict(np.load(DATA / "vol" / f"{cid}_gt.npz"))
    shp = np.array(next(iter(gt.values())).shape) / 2
    fig = plt.figure(figsize=(13, 8.5))
    conds = (("ideal_real", "ideal realista"), ("pipeline", "pipeline real"))
    for r, (cond, cname) in enumerate(conds):
        panels = [("TC (verdade)", gt)]
        for meth, mname in (("hull", "casco visual (padrão)"), ("template", "template BodyParts3D")):
            p = DATA / "vol" / f"{cid}_{cond}_{meth}.npz"
            panels.append((f"{mname}\n[{cname}]", dict(np.load(p)) if p.exists() else {}))
        for c, (title, vols) in enumerate(panels):
            ax = fig.add_subplot(2, 3, r * 3 + c + 1, projection="3d")
            _render(ax, vols, title)
            ax.set_xlim(0, shp[1]); ax.set_ylim(0, shp[2]); ax.set_zlim(-shp[0], 0)
            ax.set_box_aspect((shp[1], shp[2], shp[0]))
    fig.suptitle(f"{cid}: TC-verdade × reconstruções (alinhamento rígido pelos pulmões)\n{ATTR}", fontsize=9)
    fig.tight_layout()
    fig.savefig(out / f"{cid}_3d.png", dpi=80)
    plt.close(fig)


def fig_slices(cid: str, out: Path, cond: str = "ideal_real"):
    gt = dict(np.load(DATA / "vol" / f"{cid}_gt.npz"))
    preds = {m: dict(np.load(DATA / "vol" / f"{cid}_{cond}_{m}.npz")) for m in ("hull", "template")
             if (DATA / "vol" / f"{cid}_{cond}_{m}.npz").exists()}
    s, l, p = (int(round(x)) for x in ndi.center_of_mass(gt["heart"]))
    cuts = (("coronal", lambda a: a[:, :, p]), ("axial", lambda a: a[s]), ("sagital (coração)", lambda a: a[:, l, :]))
    fig, axs = plt.subplots(1, 3, figsize=(15, 5.2))
    for ax, (name, cut) in zip(axs, cuts):
        base = np.zeros(cut(gt["heart"]).shape + (3,))
        for k in EVAL_KEYS:
            m = cut(gt[k])
            rgb = np.array(matplotlib.colors.to_rgb(COL[k]))
            base[m] = 0.45 * rgb + 0.1
        ax.imshow(base, aspect="equal")
        for meth, ls in (("hull", "-"), ("template", "--")):
            for k in EVAL_KEYS:
                if meth in preds and k in preds[meth]:
                    _contours(ax, cut(preds[meth][k]), COL[k], lw=1.3, ls=ls)
        ax.set_title(name, fontsize=10)
        ax.axis("off")
    fig.suptitle(f"{cid} [{cond}]: verdade preenchida; casco visual = linha cheia; template = tracejada\n{ATTR}",
                 fontsize=9)
    fig.tight_layout()
    fig.savefig(out / f"{cid}_cortes.png", dpi=80)
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cases", nargs="+")
    ap.add_argument("--out", default=str(DATA / "fig"))
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for cid in args.cases:
        fig_inputs(cid, out)
        fig_slices(cid, out)
        fig_3d(cid, out)
        print("ok", cid)


if __name__ == "__main__":
    main()
