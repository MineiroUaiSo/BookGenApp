"""Export ONNX (opset 17, eixos fixos, so operadores padrao), checagem, paridade torch x onnxruntime, latencia e model card."""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import platform
import subprocess
import time
from pathlib import Path
from typing import Callable, Optional

import numpy as np

from .config import DISCLAIMER, ONNX_NAMES, PREPROCESS, RELIABLE_MIN_DICE, UNAVAILABLE, RunConfig
from .preprocess import normalize_percentile, resize_f32

PARITY_MAX_ABS = 1e-3      # FP32: max|dprob| <= 1e-3
PARITY_MIN_DICE = 0.999    # Dice entre mascaras torch x onnx >= 0,999
SIZE_LIMIT_MB = 25.0
LATENCY_LIMIT_S = 1.0      # 1 thread @512 (medido nesta maquina e anotado; aviso, nao bloqueia)


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def export_onnx(model, path: Path, size: int, n_ch: int, opset: int = 17) -> Path:
    import torch
    from torch import nn

    class Wrap(nn.Module):
        def __init__(self, m):
            super().__init__()
            self.m = m

        def forward(self, x):
            return torch.sigmoid(self.m(x))

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    w = Wrap(model.eval()).cpu()
    x = torch.rand(1, 1, size, size)
    kw = dict(input_names=["image"], output_names=["prob"], opset_version=opset, do_constant_folding=True)
    try:
        torch.onnx.export(w, x, str(path), dynamo=False, **kw)
    except TypeError:                      # torch antigo sem o argumento dynamo
        torch.onnx.export(w, x, str(path), **kw)
    import onnx
    onnx.checker.check_model(onnx.load(str(path)))
    return path


def ort_session(path: Path, threads: Optional[int] = None):
    import onnxruntime as ort
    so = ort.SessionOptions()
    if threads:
        so.intra_op_num_threads = int(threads)
        so.inter_op_num_threads = 1
    return ort.InferenceSession(str(path), so, providers=["CPUExecutionProvider"])


def _dice(a: np.ndarray, b: np.ndarray) -> float:
    s = a.sum() + b.sum()
    return 1.0 if s == 0 else float(2.0 * (a & b).sum() / s)


def parity(model, onnx_path: Path, xs: np.ndarray, channels: list[str]) -> dict:
    """xs (N,S,S) float32 ja normalizadas. Compara probabilidades e mascaras (>0,5) torch x ONNX."""
    import torch
    sess = ort_session(onnx_path)
    max_abs, min_dice = 0.0, 1.0
    model.eval().cpu()
    for x in xs:
        xin = np.ascontiguousarray(x[None, None], dtype=np.float32)
        with torch.no_grad():
            pt = torch.sigmoid(model(torch.from_numpy(xin))).numpy()
        po = sess.run(None, {"image": xin})[0]
        max_abs = max(max_abs, float(np.abs(pt - po).max()))
        for c in range(len(channels)):
            min_dice = min(min_dice, _dice(pt[0, c] > 0.5, po[0, c] > 0.5))
    return {"n_images": int(len(xs)), "max_abs_diff": max_abs, "min_mask_dice": min_dice,
            "ok": bool(max_abs <= PARITY_MAX_ABS and min_dice >= PARITY_MIN_DICE)}


def latency(onnx_path: Path, size: int, n: int = 20, threads: int = 1) -> dict:
    sess = ort_session(onnx_path, threads)
    x = np.random.default_rng(0).random((1, 1, size, size), dtype=np.float32)
    sess.run(None, {"image": x})            # aquecimento
    ts = []
    for _ in range(n):
        t = time.perf_counter()
        sess.run(None, {"image": x})
        ts.append(time.perf_counter() - t)
    return {"threads": threads, "n": n, "mean_s": float(np.mean(ts)), "p95_s": float(np.percentile(ts, 95)),
            "size": size, "cpu": platform.processor() or platform.machine()}


def _git_commit() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], stderr=subprocess.DEVNULL,
                                       cwd=Path(__file__).resolve().parent).decode().strip()
    except Exception:
        return "desconhecido"


def val_inputs(cache, cfg: RunConfig, n: int = 20) -> np.ndarray:
    idx = cache.select("val")[:n]
    out = []
    for i in idx:
        x = cache.images[i].astype(np.float32) / 255.0
        if x.shape[0] != cfg.img_size:
            x = resize_f32(x, cfg.img_size)
        out.append(normalize_percentile(x))
    return np.stack(out)


def reliability(channels: list[str], val_dice: dict) -> dict:
    """Por estrutura: Dice de validacao, n e status. Dice < RELIABLE_MIN_DICE (ou sem validacao) = 'nao_confiavel'
    -> entra em `default_hidden`: o backend (seg_onnx) nao mostra por padrao."""
    out, hidden = {}, []
    for c in channels:
        v = val_dice.get(c)
        d, n = (v[0], v[1]) if isinstance(v, (list, tuple)) and len(v) == 2 else (v, None)
        ok = d is not None and d == d and d >= RELIABLE_MIN_DICE
        out[c] = {"val_dice": None if d is None or d != d else round(float(d), 4), "n_val": n,
                  "status": "confiavel" if ok else "nao_confiavel"}
        if not ok:
            hidden.append(c)
    return {"structure_reliability": out, "default_hidden": hidden, "reliable_min_dice": RELIABLE_MIN_DICE}


def model_card(cfg: RunConfig, onnx_path: Path, parity_res: dict, lat: dict, n_params: int, data_sources: list[dict],
               val_dice: dict, extra: Optional[dict] = None) -> dict:
    from . import __version__
    nc = any(s.get("noncommercial") or "NC" in str(s.get("license", "")) for s in data_sources)
    splits_path = Path(__file__).resolve().parents[1] / "bench" / "splits.json"
    card = {
        "name": onnx_path.name, "task": cfg.task, "version": "v1", "train_rx_version": __version__,
        "created_utc": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
        "git_commit": _git_commit(), "arch": cfg.arch, "n_params": n_params,
        "onnx": {"opset": 17, "sha256": sha256_of(onnx_path), "size_mb": round(onnx_path.stat().st_size / 1e6, 2),
                 "input": {"name": "image", "shape": [1, 1, cfg.img_size, cfg.img_size], "dtype": "float32"},
                 "output": {"name": "prob", "shape": [1, len(cfg.channels), cfg.img_size, cfg.img_size],
                            "semantics": "sigmoid por canal (estruturas se sobrepoem); limiar 0,5"}},
        "preset": cfg.preset, "channels": cfg.channels, "img_size": cfg.img_size,
        "unavailable_structures": UNAVAILABLE, "preprocess": PREPROCESS,
        "side_convention": "esquerda da imagem = direita do paciente (right_* = direita do paciente)",
        "data_sources": data_sources,
        "splits": {"policy": "bench/splits.json (congelado); treino/val so do DEV; teste 1 vez no fim; PAX-Ray++ teste e IU nunca no treino",
                   "splits_json_sha256": sha256_of(splits_path) if splits_path.exists() else None,
                   "val_fraction_pct_of_dev": cfg.val_fraction_pct, "seed": cfg.seed},
        "metrics": {"val_dice_per_channel": val_dice, "split": "validacao (dev); NAO e desempenho em teste"},
        "parity": parity_res, "latency_cpu": lat,
        "limits_check": {"size_ok": onnx_path.stat().st_size / 1e6 <= SIZE_LIMIT_MB,
                         "latency_1thread_ok": lat["mean_s"] <= LATENCY_LIMIT_S or cfg.img_size < 512,
                         "parity_ok": parity_res["ok"]},
        "license_notes": ("Pesos treinados com dados CC BY-NC (PAX-Ray++/Shenzhen masks): USO NAO COMERCIAL." if nc else
                          "Conferir termos de cada fonte antes de uso fora de pesquisa."),
        "noncommercial": bool(nc),
        "adult_only": True, "pediatric_validated": False,
        "disclaimer": DISCLAIMER,
        "smoke": bool(cfg.smoke),
    }
    card.update(reliability(cfg.channels, val_dice))
    if cfg.smoke:
        card["disclaimer"] += " MODELO DE FUMACA (dados sinteticos, 2 epocas): so teste de pipeline, sem valor."
    if extra:
        card.update(extra)
    return card


def export_all(cfg: RunConfig, model, cache, run_dir: Path, log: Callable = print, data_sources: Optional[list] = None,
               val_dice: Optional[dict] = None, n_parity: int = 20) -> dict:
    """ONNX + checagem + paridade + latencia + model card em <run_dir>/export/. Falhou paridade -> lanca (nao publicar)."""
    from .models import n_params
    run_dir = Path(run_dir)
    out = run_dir / "export"
    path = out / ONNX_NAMES[cfg.task]
    export_onnx(model, path, cfg.img_size, len(cfg.channels))
    xs = val_inputs(cache, cfg, n_parity)
    par = parity(model, path, xs, cfg.channels)
    lat = latency(path, cfg.img_size)
    log(f"ONNX {path.name}: {path.stat().st_size / 1e6:.1f} MB | paridade max|dp|={par['max_abs_diff']:.2e}, "
        f"Dice min={par['min_mask_dice']:.4f}, ok={par['ok']} | latencia 1 thread {lat['mean_s'] * 1000:.0f} ms (p95 {lat['p95_s'] * 1000:.0f})")
    if val_dice is None:
        h = run_dir / "history.json"
        val_dice = json.loads(h.read_text()).get("last", {}).get("dice", {}) if h.exists() else {}
    card = model_card(cfg, path, par, lat, n_params(model), data_sources or [], val_dice)
    card_path = out / "model_card.json"
    card_path.write_text(json.dumps(card, indent=1, ensure_ascii=False))
    (out / (path.stem + ".model_card.json")).write_text(json.dumps(card, indent=1, ensure_ascii=False))   # lido por app/rx/seg_onnx.py
    (out / (path.name + ".sha256")).write_text(f"{card['onnx']['sha256']}  {path.name}\n")
    if not par["ok"]:
        raise RuntimeError(f"paridade ONNX falhou ({par}); nao publique este artefato")
    return {"onnx": str(path), "model_card": str(card_path), "parity": par, "latency": lat,
            "size_mb": card["onnx"]["size_mb"], "sha256": card["onnx"]["sha256"]}
