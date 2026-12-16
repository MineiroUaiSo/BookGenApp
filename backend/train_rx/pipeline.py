"""Montagem de dados e avaliacao final de teste (1 vez) usadas pelos notebooks."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Callable, Optional

import numpy as np

from .config import RunConfig
from .datasets import (Cache, LICENSES, assert_no_leak, check_side_convention, fetch_public, manifest_cache,
                       paxray_cache, synthetic_cache)


def _cfg_hash(cfg: RunConfig) -> str:
    keys = {k: getattr(cfg, k) for k in ("task", "preset", "img_size", "use_jsrt", "use_montgomery", "use_shenzhen", "use_paxray",
                                         "paxray_max_volumes", "val_fraction_pct", "seed")}
    return hashlib.md5(json.dumps(keys, sort_keys=True).encode()).hexdigest()[:10]


def prepare_data(cfg: RunConfig, work: Path, log: Callable = print) -> tuple[Cache, list[dict], Optional[list]]:
    """Devolve (cache, fontes[{source, licenca, n_train, n_val, ...}], ref_pool para histogram matching).
    Cache (.npz) e reaproveitado entre execucoes (pasta `work/cache`)."""
    work = Path(work)
    if cfg.smoke:
        c = synthetic_cache(cfg.task, cfg.img_size, seed=cfg.seed, preset=cfg.preset)
        return c, _sources(c, {"synthetic": {"license": LICENSES["synthetic"]}}), None
    cpath = work / "cache" / f"{cfg.task}_{_cfg_hash(cfg)}.npz"
    infos: dict[str, dict] = {}
    if cpath.exists():
        log(f"cache encontrado: {cpath.name}")
        cache = Cache.load(cpath)
        meta = cpath.with_suffix(".json")
        infos = json.loads(meta.read_text()) if meta.exists() else {}
    else:
        manual = [s for s, on in (("jsrt", cfg.use_jsrt), ("montgomery", cfg.use_montgomery), ("shenzhen", cfg.use_shenzhen)) if on]
        pax = cfg.use_paxray and cfg.task in ("frontal-nc", "perfil")
        if cfg.task == "perfil":
            manual = []                          # nao ha perfis reais com rotulo e licenca de treino
        fetch_public(work / "datasets", manual + (["paxray"] if pax else []), log=log)
        parts = []
        root = work / "datasets"
        names = {"jsrt": "jsrt_masks", "montgomery": "montgomery", "shenzhen": "shenzhen"}
        for s in manual:
            c, info = manifest_cache(root, names[s], cfg.channels, 512, cfg.val_fraction_pct)
            parts.append(c)
            infos[names[s]] = info
            log(f"  {names[s]}: {len(c)} imagens ({info['minors_excluded']} menores de 18 excluidos)")
        if pax:
            raw = root / "rx_masks_other" / "paxrayplusplus_raw"
            c, info = paxray_cache(raw, cfg.task, 512, cfg.paxray_max_volumes, cfg.seed, cfg.val_fraction_pct, log=log, preset=cfg.preset)
            parts.append(c)
            infos["paxray_trainval"] = info
        cache = Cache.concat(parts)
        cache.save(cpath)
        cpath.with_suffix(".json").write_text(json.dumps(infos, indent=1))
    side = check_side_convention(cache)
    log(f"convencao de lado (fracao direita-paciente na esquerda da imagem): {side}")
    bad = {k: v for k, v in side.items() if v < 0.9}
    if bad:
        raise RuntimeError(f"convencao de lado invertida em {bad}: corrija antes de treinar")
    tr, va = cache.select("train"), cache.select("val")
    assert_no_leak({"train": [(str(cache.source[i]), str(cache.ids[i]), str(cache.group[i])) for i in tr],
                    "val": [(str(cache.source[i]), str(cache.ids[i]), str(cache.group[i])) for i in va]})
    log("OK: nenhum id de teste/paciente compartilhado entre treino e validacao")
    ref = None
    if cfg.task != "perfil":
        real = [i for i in tr if cache.real[i]][:100]
        ref = [cache.images[i].astype(np.float32) / 255.0 for i in real] or None
    return cache, _sources(cache, infos), ref


def _sources(cache: Cache, infos: dict) -> list[dict]:
    out = []
    for s in sorted(set(cache.source.tolist())):
        sel = cache.source == s
        row = {"source": s, "n_train": int(((cache.split == "train") & sel).sum()),
               "n_val": int(((cache.split == "val") & sel).sum()), "n_test_heldout": int(((cache.split == "test") & sel).sum()),
               "license": (infos.get(s) or {}).get("license", LICENSES.get(s, "?")),
               "label_origin": "manual" if s in ("jsrt_masks", "montgomery", "shenzhen") else
                               ("pseudo-rotulo de TC (sintetico)" if s == "paxray_trainval" else "sintetico"),
               "noncommercial": s in ("paxray_trainval", "shenzhen")}
        row.update({k: v for k, v in (infos.get(s) or {}).items() if k in ("minors_excluded", "official_split", "n_volumes_selected")})
        out.append(row)
    return out


# --------------------------------------------------------------------------- teste final (1 vez)
def ict(heart: np.ndarray, lungs: np.ndarray) -> Optional[float]:
    if not heart.any() or not lungs.any():
        return None
    hc, lc = np.nonzero(heart.any(0))[0], np.nonzero(lungs.any(0))[0]
    return float((hc.max() - hc.min() + 1) / (lc.max() - lc.min() + 1))


def final_test(cfg: RunConfig, model, cache: Cache, run_dir: Path, work: Path, log: Callable = print,
               include_paxray: bool = True, force: bool = False) -> dict:
    """Dice no TESTE congelado (hash JSRT/Montgomery/Shenzhen; PAX-Ray++ teste oficial). UMA vez por notebook: o marcador
    TEST_RUN.json fica ao lado das pastas de data e recusa a segunda execucao (force=True so com decisao explicita)."""
    import torch
    from .preprocess import normalize_percentile, resize_f32, resize_mask
    marker = Path(run_dir).parent / "TEST_RUN.json"
    if marker.exists() and not force:
        raise RuntimeError(f"O teste final ja foi executado ({marker}). Plano R6: 1 execucao. Nao repita.")
    model.eval().cpu()
    parts = [("heldout_hash", cache, cache.select("test"))]
    if include_paxray and not cfg.smoke and cfg.task in ("frontal-nc", "perfil"):
        raw = Path(work) / "datasets" / "rx_masks_other" / "paxrayplusplus_raw"
        pc, info = paxray_cache(raw, cfg.task, 512, 400, cfg.seed, split_name="test", fixed_split="test", log=log, preset=cfg.preset)
        parts.append(("paxray_test_oficial", pc, pc.select("test")))
    report: dict = {}
    for name, c, idx in parts:
        per: dict[str, list] = {ch: [] for ch in cfg.channels}
        icts = []
        for i in idx:
            x = normalize_percentile(resize_f32(c.images[i].astype(np.float32) / 255.0, cfg.img_size)
                                     if c.images.shape[1] != cfg.img_size else c.images[i].astype(np.float32) / 255.0)
            with torch.no_grad():
                p = torch.sigmoid(model(torch.from_numpy(x[None, None]))).numpy()[0] > 0.5
            gt = c.masks(i) > 0
            for ci, ch in enumerate(cfg.channels):
                if c.labeled[i, ci] and gt[ci].any():
                    g = gt[ci] if gt[ci].shape == p[ci].shape else resize_mask(gt[ci], p[ci].shape)
                    s = p[ci].sum() + g.sum()
                    per[ch].append(2.0 * (p[ci] & g).sum() / s if s else 1.0)
            if {"heart", "right_lung", "left_lung"} <= set(cfg.channels):
                hi, rl, ll = (cfg.channels.index(k) for k in ("heart", "right_lung", "left_lung"))
                if c.labeled[i, hi] and c.labeled[i, rl]:
                    g_ict = ict(gt[hi], gt[rl] | gt[ll])
                    p_ict = ict(p[hi], p[rl] | p[ll])
                    if g_ict and p_ict:
                        icts.append(p_ict - g_ict)
        rep = {ch: {"dice_mean": float(np.mean(v)) if v else None, "n": len(v)} for ch, v in per.items()}
        if icts:
            rep["ict_vs_gt"] = {"mae": float(np.mean(np.abs(icts))), "bias": float(np.mean(icts)), "n": len(icts)}
        report[name] = rep
        log(f"teste {name}: " + ", ".join(f"{k}={v['dice_mean']:.3f}(n={v['n']})" for k, v in rep.items()
                                          if isinstance(v, dict) and v.get("dice_mean") is not None))
    out = {"note": "TESTE congelado, execucao unica; Dice medio por imagem; PAX-Ray++ = pseudo-rotulo de TC (nao e GT de radiologista).",
           "results": report}
    marker.write_text(json.dumps({"run_dir": str(run_dir)}))
    (Path(run_dir) / "test_report.json").write_text(json.dumps(out, indent=1))
    return out
