"""Loop de treino retomavel (torch): perda Dice+BCE mascarada por canal, AdamW + cosseno, AMP, checkpoint a cada epoca,
metricas CSV, Dice de validacao por estrutura. Chamado pelos notebooks; `python -m train_rx.train --smoke` roda a fumaca."""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import sys
import time
from pathlib import Path
from typing import Callable, Optional

import numpy as np

from .config import RunConfig, smoke_config
from .datasets import Cache, assert_no_leak, synthetic_cache
from .preprocess import normalize_percentile, resize_f32, resize_mask


# --------------------------------------------------------------------------- dataset
def _make_dataset(cache: Cache, idx: np.ndarray, cfg: RunConfig, train: bool, ref_pool=None):
    import torch
    from .augment import augment

    class SegDataset(torch.utils.data.Dataset):
        def __init__(self):
            self.epoch = 0

        def __len__(self):
            return len(idx)

        def __getitem__(self, k):
            i = int(idx[k])
            img = cache.images[i].astype(np.float32) / 255.0
            masks = cache.masks(i)
            lab = cache.labeled[i].astype(np.float32)
            if train:
                rng = np.random.default_rng([cfg.seed, self.epoch, i])
                view = "lateral" if cfg.task == "perfil" else "frontal"
                img, masks = augment(img, masks, cfg.channels, rng, view=view,
                                     strength=cfg.aug_strength, p_invert=cfg.p_invert, ref_pool=ref_pool)
            S = cfg.img_size
            if img.shape[0] != S:
                img = resize_f32(img, S)
                masks = np.stack([resize_mask(m, (S, S)).astype(np.uint8) for m in masks])
            x = normalize_percentile(img)
            w = lab * (cfg.real_weight if cache.real[i] else 1.0)
            return (torch.from_numpy(x[None]), torch.from_numpy(masks.astype(np.float32)), torch.from_numpy(w))

    return SegDataset()


# --------------------------------------------------------------------------- perda e metricas
def masked_loss(logits, target, w, eps: float = 1.0):
    """logits/target (B,C,H,W); w (B,C) peso por canal/amostra (0 = canal sem rotulo -> mascarado)."""
    import torch
    import torch.nn.functional as F
    bce = F.binary_cross_entropy_with_logits(logits, target, reduction="none").mean((2, 3))
    p = torch.sigmoid(logits)
    inter = (p * target).sum((2, 3))
    dice = 1 - (2 * inter + eps) / (p.sum((2, 3)) + target.sum((2, 3)) + eps)
    per = bce + dice
    return (per * w).sum() / w.sum().clamp(min=1e-6)


def dice_np(pred: np.ndarray, gt: np.ndarray) -> float:
    s = pred.sum() + gt.sum()
    return 1.0 if s == 0 else float(2.0 * (pred & gt).sum() / s)


def evaluate(model, loader, channels: list[str], device, thr: float = 0.5) -> dict:
    """Dice medio por canal (so onde ha rotulo e a mascara GT nao e vazia) + perda."""
    import torch
    model.eval()
    sums = {c: [] for c in channels}
    tot, n = 0.0, 0
    with torch.no_grad():
        for x, y, w in loader:
            x, y, w = x.to(device), y.to(device), w.to(device)
            lg = model(x)
            tot += float(masked_loss(lg, y, w)) * len(x)
            n += len(x)
            pr = (torch.sigmoid(lg) > thr).cpu().numpy()
            yn, wn = y.cpu().numpy() > 0.5, w.cpu().numpy()
            for b in range(len(x)):
                for ci, c in enumerate(channels):
                    if wn[b, ci] > 0 and yn[b, ci].any():
                        sums[c].append(dice_np(pr[b, ci], yn[b, ci]))
    out = {c: (float(np.mean(v)) if v else float("nan"), len(v)) for c, v in sums.items()}
    ok = [d for d, k in out.values() if k and not math.isnan(d)]
    return {"loss": tot / max(n, 1), "dice": out, "dice_mean": float(np.mean(ok)) if ok else float("nan")}


# --------------------------------------------------------------------------- treino
def _lr_at(epoch: int, cfg: RunConfig) -> float:
    if epoch < cfg.warmup_epochs:
        return cfg.lr * (epoch + 1) / (cfg.warmup_epochs + 1)
    t = (epoch - cfg.warmup_epochs) / max(1, cfg.epochs - cfg.warmup_epochs)
    return 0.5 * cfg.lr * (1 + math.cos(math.pi * min(1.0, t))) + 1e-6


def train(cfg: RunConfig, cache: Cache, run_dir: Path, log: Callable = print, resume: bool = True,
          ref_pool=None, stop_after: Optional[int] = None) -> dict:
    """Treina em cache.select('train'), valida em 'val' a cada epoca. Retomavel: `ckpt_last.pt` na run_dir.
    stop_after: para depois de N epocas totais (usado nos testes de retomada)."""
    import torch
    from .models import build_model, n_params

    run_dir = Path(run_dir)
    (run_dir / "checkpoints").mkdir(parents=True, exist_ok=True)
    torch.manual_seed(cfg.seed)
    np.random.seed(cfg.seed)
    tr, va = cache.select("train"), cache.select("val")
    if len(tr) == 0 or len(va) == 0:
        raise ValueError(f"treino={len(tr)} val={len(va)}: preciso de ambos")
    assert_no_leak({"train": [(str(cache.source[i]), str(cache.ids[i]), str(cache.group[i])) for i in tr],
                    "val": [(str(cache.source[i]), str(cache.ids[i]), str(cache.group[i])) for i in va]})
    dev = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    use_amp = bool(cfg.amp and dev.type == "cuda")
    model = build_model(cfg.arch, len(cfg.channels), cfg.encoder_weights).to(dev)
    opt = torch.optim.AdamW(model.parameters(), lr=cfg.lr, weight_decay=cfg.weight_decay)
    scaler = torch.amp.GradScaler("cuda", enabled=use_amp)
    ds_tr = _make_dataset(cache, tr, cfg, True, ref_pool)
    ds_va = _make_dataset(cache, va, cfg, False)
    dl_tr = torch.utils.data.DataLoader(ds_tr, batch_size=cfg.batch_size, shuffle=True, drop_last=len(tr) > cfg.batch_size,
                                        num_workers=cfg.num_workers, pin_memory=dev.type == "cuda",
                                        generator=torch.Generator().manual_seed(cfg.seed))
    dl_va = torch.utils.data.DataLoader(ds_va, batch_size=cfg.batch_size, shuffle=False, num_workers=cfg.num_workers)
    ck_last, ck_best, csv_path = run_dir / "checkpoints" / "ckpt_last.pt", run_dir / "checkpoints" / "ckpt_best.pt", run_dir / "metrics.csv"
    start, best = 0, -1.0
    if resume and ck_last.exists():
        ck = torch.load(ck_last, map_location=dev, weights_only=False)
        model.load_state_dict(ck["model"])
        opt.load_state_dict(ck["opt"])
        scaler.load_state_dict(ck["scaler"])
        start, best = int(ck["epoch"]) + 1, float(ck["best"])
        log(f"retomando da epoca {start} (melhor Dice val ate agora: {best:.4f})")
    cols = ["epoch", "lr", "train_loss", "val_loss", "val_dice_mean"] + [f"dice_{c}" for c in cfg.channels] + ["seconds"]
    if not csv_path.exists() or start == 0:
        with open(csv_path, "w", newline="") as f:
            csv.writer(f).writerow(cols)
    log(f"{cfg.task}: {len(tr)} treino / {len(va)} val | {n_params(model) / 1e6:.2f} M params | device={dev} amp={use_amp}")
    last = {}
    for ep in range(start, cfg.epochs):
        if stop_after is not None and ep >= stop_after:
            break
        t0 = time.time()
        ds_tr.epoch = ep
        for g in opt.param_groups:
            g["lr"] = _lr_at(ep, cfg)
        model.train()
        tl, nb = 0.0, 0
        for x, y, w in dl_tr:
            x, y, w = x.to(dev), y.to(dev), w.to(dev)
            opt.zero_grad(set_to_none=True)
            with torch.autocast(device_type=dev.type, enabled=use_amp):
                lg = model(x)
            loss = masked_loss(lg.float(), y, w)
            scaler.scale(loss).backward()
            scaler.step(opt)
            scaler.update()
            tl += float(loss.detach())
            nb += 1
        ev = evaluate(model, dl_va, cfg.channels, dev)
        dm = ev["dice_mean"]
        row = [ep, f"{_lr_at(ep, cfg):.2e}", f"{tl / max(nb, 1):.4f}", f"{ev['loss']:.4f}", f"{dm:.4f}"] + \
              [f"{ev['dice'][c][0]:.4f}" for c in cfg.channels] + [f"{time.time() - t0:.1f}"]
        with open(csv_path, "a", newline="") as f:
            csv.writer(f).writerow(row)
        log(f"ep {ep + 1}/{cfg.epochs} loss {tl / max(nb, 1):.4f} val_dice {dm:.4f} | " +
            " ".join(f"{c}={ev['dice'][c][0]:.3f}" for c in cfg.channels) + f" | {time.time() - t0:.0f}s")
        is_best = (not math.isnan(dm)) and dm > best
        if is_best:
            best = dm
            torch.save({"model": model.state_dict(), "epoch": ep, "dice": ev["dice"], "cfg": cfg.to_dict()}, ck_best)
        torch.save({"model": model.state_dict(), "opt": opt.state_dict(), "scaler": scaler.state_dict(), "epoch": ep,
                    "best": best, "cfg": cfg.to_dict()}, ck_last)   # a cada epoca (retomavel)
        last = {"epoch": ep, "val": ev}
    if not ck_best.exists():                 # sem melhoria numerica (NaN): guarda o ultimo
        torch.save({"model": model.state_dict(), "epoch": cfg.epochs - 1, "dice": {}, "cfg": cfg.to_dict()}, ck_best)
    (run_dir / "history.json").write_text(json.dumps({"config": cfg.to_dict(), "best_dice_mean": best, "last": {
        "epoch": last.get("epoch"), "dice": {k: list(v) for k, v in last.get("val", {}).get("dice", {}).items()}}}, indent=1))
    return {"best_dice_mean": best, "start_epoch": start, "ckpt_best": str(ck_best), "ckpt_last": str(ck_last),
            "n_train": int(len(tr)), "n_val": int(len(va)), "n_params": n_params(model)}


def load_best(cfg: RunConfig, run_dir: Path):
    import torch
    from .models import build_model
    ck = torch.load(Path(run_dir) / "checkpoints" / "ckpt_best.pt", map_location="cpu", weights_only=False)
    m = build_model(cfg.arch, len(cfg.channels), None)
    m.load_state_dict(ck["model"])
    return m.eval(), ck


# --------------------------------------------------------------------------- fumaca ponta a ponta
def smoke_run(task: str, out_dir: str, log: Callable = print, epochs: int = 2, n_train: int = 8,
              preset: str = "basico") -> dict:
    """Sintetico, CPU: treino -> export ONNX -> paridade -> model card. Meta: < 3 min."""
    from . import export
    t0 = time.time()
    cfg = smoke_config(task, str(out_dir), notebook=f"smoke_{task}", preset=preset)
    cfg.epochs = epochs
    import importlib.util
    if importlib.util.find_spec("segmentation_models_pytorch") is None:      # sem smp: U-Net minima propria
        cfg.arch = "tiny"
    run_dir = Path(out_dir)
    run_dir.mkdir(parents=True, exist_ok=True)
    cache = synthetic_cache(task, cfg.img_size, n_train=n_train, n_val=4, n_test=2, seed=cfg.seed, preset=preset)
    res = train(cfg, cache, run_dir, log=log)
    model, _ = load_best(cfg, run_dir)
    ex = export.export_all(cfg, model, cache, run_dir, log=log, data_sources=[{
        "source": "synthetic", "license": "fantomas sinteticos (fumaca)", "n_train": res["n_train"], "n_val": res["n_val"]}])
    res.update({"export": ex, "seconds": round(time.time() - t0, 1)})
    return res


if __name__ == "__main__":  # pragma: no cover
    ap = argparse.ArgumentParser()
    ap.add_argument("--smoke", action="store_true")
    ap.add_argument("--task", default="frontal-nc", choices=["frontal-open", "frontal-nc", "perfil"])
    ap.add_argument("--out", default="medlens_smoke_run")
    ap.add_argument("--preset", default="basico", choices=["basico", "estendido"])
    a = ap.parse_args()
    if not a.smoke:
        sys.exit("so --smoke e suportado via CLI; o treino real roda pelos notebooks (notebooks/README.md)")
    r = smoke_run(a.task, a.out, preset=a.preset)
    print(json.dumps({k: v for k, v in r.items() if k != "export"}, indent=1), json.dumps(r["export"].get("parity", {})))
