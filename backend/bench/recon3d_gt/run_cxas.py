"""C4b: mesma bancada do `run.py`, com MEDLENS_RX_CXAS=1 (perfil/frontal com CXAS), condições `pipeline_pa` e `pipeline`,
métodos hull, template e HÍBRIDO (template_ef para aorta e coluna; hull para o resto), combinados na mesma
translação rígida (centróide dos pulmões da malha de cada método -> centróide dos pulmões da TC; ver evaluate_parts).

    MEDLENS_RX_CXAS=1 MEDLENS_RX_THREADS=2 OMP_NUM_THREADS=2 python -m bench.recon3d_gt.run_cxas

Saída: data/bench/recon3d_gt/results_cxas.jsonl; cache do pipeline em data/bench/recon3d_gt/pipeline_cxas/.
Sem mudança de código do app: o híbrido é feito aqui, combinando as duas malhas.
"""
from __future__ import annotations

import gc
import json
import math
import os
import time
from pathlib import Path

import numpy as np

from bench.recon3d_gt import run as R
from bench.recon3d_gt.drr import EVAL_KEYS, load_case
from bench.recon3d_gt.metrics import all_metrics, overlap, shift_to_centroid

DATA = R.DATA
CONDS = ("pipeline_pa", "pipeline")
TEMPLATE_KEYS = ("aorta", "spine")


def _shift_pred(case, pts, pad):
    vox = case.vox
    shape = tuple(np.array(case.labels.shape) + 2 * pad)
    ref = [k for k in R.LUNGS if k in pts] or [k for k in EVAL_KEYS if k in pts]
    if not ref:
        return None, shape
    gt = [np.pad(case.gt(k), pad) for k in ref]
    pc = np.concatenate([pts[k] for k in ref]).mean(0)
    g = np.argwhere(np.any(gt, axis=0))
    gc_mm = (g.mean(0) - pad + 0.5) * vox
    return R.rasterize(pts, gc_mm - pc, shape, vox, pad), shape


def evaluate_parts(case, parts: dict) -> dict:
    """parts: {key: (pred_mask_3d, vol_ml)} já alinhados ao referencial da TC."""
    vox, pad = case.vox, 30
    res = {}
    for k in EVAL_KEYS:
        gt = np.pad(case.gt(k), pad)
        gv = float(gt.sum() * vox ** 3 / 1000)
        pm, vol = parts.get(k, (None, None))
        if pm is None or not pm.any():
            res[k] = {"present": False, "vol_gt_ml": round(gv, 1)}
            continue
        r = all_metrics(pm, gt, vox)
        r["dice_shape"] = overlap(shift_to_centroid(pm, gt), gt)["dice"]
        r["present"] = True
        r["vol_gt_ml"] = round(gv, 1)
        r["vol_pred_ml"] = vol
        r["vol_err_pct"] = (100.0 * (vol - gv) / gv) if vol is not None and gv > 0 else math.nan
        res[k] = {a: (round(b, 4) if isinstance(b, float) else b) for a, b in r.items()}
    return res


def run_case(cid, out_f, done):
    case = load_case(str(DATA / f"{cid}_ct.nii.gz"), str(DATA / f"{cid}_mask.nii.gz"), cid)
    cache = DATA / "pipeline_cxas"
    cache.mkdir(exist_ok=True)
    pad = 30
    for cond in CONDS:
        if all((cid, cond, m) in done for m in ("hull", "template", "hybrid")):
            continue
        timing = {}
        if cond == "pipeline":
            F, L, timing = R.pipeline_inputs(case, cache)
        else:
            F, _, timing = R.pipeline_inputs(case, cache)
            _, L = R.ideal_inputs(case, realistic=True)
        inputs = {"pa": sorted(s.key for s in F.structures if s.mask_png_b64),
                  "lat": sorted(s.key for s in L.structures if s.mask_png_b64),
                  "lat_origin": {s.key: s.origin for s in L.structures if s.mask_png_b64}}
        base = {"case": cid, "condition": cond, "inputs": inputs, "pipeline_s": timing,
                "view_pa": getattr(F.view, "value", str(F.view)), "view_lat": getattr(L.view, "value", str(L.view))}
        preds, recs = {}, {}
        for meth in ("hull", "template"):
            rec = dict(base, method=meth)
            try:
                glb, vols, dt = R.run_method(meth, F, L)
                pr, _ = _shift_pred(case, R.glb_voxels(glb, case.vox), pad)
                preds[meth] = (pr, vols) if pr is not None else None
                rec["ok"], rec["recon_s"] = True, round(dt, 2)
                parts = {k: (pr[k], vols.get(k)) for k in (pr or {})}
                rec["metrics"] = evaluate_parts(case, parts)
            except Exception as e:
                rec["ok"], rec["error"] = False, f"{type(e).__name__}: {str(e)[:200]}"
            recs[meth] = rec
        # híbrido: template_ef (template se rodou, senão hull) em aorta/coluna; hull no resto
        hull = preds.get("hull")
        tmpl = preds.get("template") or hull
        hyb = dict(base, method="hybrid", ok=hull is not None)
        if hull is not None:
            parts = {}
            for k in EVAL_KEYS:
                src = tmpl if k in TEMPLATE_KEYS else hull
                if k in src[0]:
                    parts[k] = (src[0][k], src[1].get(k))
                elif k in hull[0]:
                    parts[k] = (hull[0][k], hull[1].get(k))
            hyb["metrics"] = evaluate_parts(case, parts)
        else:
            hyb["error"] = "hull falhou"
        recs["hybrid"] = hyb
        for meth, rec in recs.items():
            out_f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            out_f.flush()
            print(cid, cond, meth, "ok" if rec["ok"] else rec.get("error"),
                  {k: v.get("dice") for k, v in rec.get("metrics", {}).items()}, flush=True)
        del preds, recs
        gc.collect()
    del case
    gc.collect()


def main():
    assert os.environ.get("MEDLENS_RX_CXAS") == "1", "defina MEDLENS_RX_CXAS=1"
    sel = json.loads((DATA / "selection.json").read_text())
    cases = sorted(k for k, v in sel.items() if v["status"] == "ok")
    out = DATA / "results_cxas.jsonl"
    done = set()
    if out.exists():
        for line in out.read_text().splitlines():
            r = json.loads(line)
            done.add((r["case"], r["condition"], r["method"]))
    with out.open("a") as f:
        for cid in cases:
            run_case(cid, f, done)


if __name__ == "__main__":
    main()
