"""Graficos dos notebooks (matplotlib opcional): curvas de treino e sobreposicoes de validacao."""
from __future__ import annotations

import csv
from pathlib import Path

import numpy as np

PALETTE = [(0.23, 0.51, 0.96), (0.02, 0.71, 0.83), (0.94, 0.27, 0.27), (0.98, 0.45, 0.52), (0.96, 0.45, 0.71),
           (0.13, 0.77, 0.37), (0.98, 0.45, 0.09), (0.92, 0.70, 0.03), (0.08, 0.72, 0.65)]


def plot_curves(run_dir: Path, out: Path | None = None):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    rows = list(csv.DictReader(open(Path(run_dir) / "metrics.csv")))
    ep = [int(r["epoch"]) + 1 for r in rows]
    fig, ax = plt.subplots(1, 2, figsize=(11, 3.6))
    ax[0].plot(ep, [float(r["train_loss"]) for r in rows], label="treino")
    ax[0].plot(ep, [float(r["val_loss"]) for r in rows], label="validacao")
    ax[0].set_xlabel("epoca"); ax[0].set_ylabel("perda"); ax[0].legend(); ax[0].grid(alpha=.3)
    for c in [k for k in rows[0] if k.startswith("dice_")]:
        ax[1].plot(ep, [float(r[c]) if r[c] != "nan" else np.nan for r in rows], label=c[5:])
    ax[1].plot(ep, [float(r["val_dice_mean"]) for r in rows], "k--", label="media")
    ax[1].set_xlabel("epoca"); ax[1].set_ylabel("Dice (validacao)"); ax[1].set_ylim(0, 1); ax[1].grid(alpha=.3)
    ax[1].legend(fontsize=7, ncol=2)
    fig.tight_layout()
    out = Path(out or Path(run_dir) / "curvas.png")
    fig.savefig(out, dpi=110)
    return fig, out


def overlay_val(model, cache, cfg, n: int = 6, out: Path | None = None):
    """n imagens de validacao com contornos previstos (cores por canal) ao lado da imagem."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import torch
    from scipy import ndimage as ndi
    from .preprocess import normalize_percentile, resize_f32
    idx = cache.select("val")[:n]
    fig, ax = plt.subplots(1, len(idx), figsize=(3 * len(idx), 3.2), squeeze=False)
    model.eval().cpu()
    for a, i in zip(ax[0], idx):
        x = cache.images[i].astype(np.float32) / 255.0
        xs = normalize_percentile(resize_f32(x, cfg.img_size) if x.shape[0] != cfg.img_size else x)
        with torch.no_grad():
            p = torch.sigmoid(model(torch.from_numpy(xs[None, None]))).numpy()[0] > 0.5
        rgb = np.stack([xs] * 3, -1)
        for ci in range(len(cfg.channels)):
            m = p[ci]
            e = m & ~ndi.binary_erosion(m)
            rgb[e] = PALETTE[ci % len(PALETTE)]
        a.imshow(rgb); a.axis("off"); a.set_title(str(cache.ids[i])[-16:], fontsize=7)
    fig.tight_layout()
    out = Path(out or "overlay_val.png")
    fig.savefig(out, dpi=100)
    return fig, out
