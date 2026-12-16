"""Agrega data/bench/recon3d_gt/results.jsonl em tabelas markdown (pt-BR) com IC 95% por bootstrap sobre casos.

    python -m bench.recon3d_gt.report > /tmp/tabelas.md

`template_ef` = comportamento real da flag MEDLENS_RECON3D_TEMPLATE=1: template quando ele roda, senão o casco visual
(o reconstruct cai em silêncio no hull em qualquer erro que não seja Recon3DUnavailable).
"""
from __future__ import annotations

import argparse
import json
import math
from collections import defaultdict
from pathlib import Path

import numpy as np

from bench.recon3d_gt.drr import EVAL_KEYS
from bench.recon3d_gt.metrics import bootstrap_ci
from bench.recon3d_gt.run import CONDITIONS, DATA

NAMES = {"right_lung": "pulmão D", "left_lung": "pulmão E", "heart": "coração", "aorta": "aorta",
         "trachea": "traqueia", "spine": "coluna", "sternum": "esterno", "ribs_left": "costelas E",
         "ribs_right": "costelas D"}
COND_PT = {"ideal": "ideal (oráculo)", "ideal_real": "ideal realista", "pipeline_pa": "PA real + perfil ideal",
           "pipeline": "pipeline real"}
METHODS = ("hull", "template", "template_ef")
PIPE = DATA / "pipeline"   # cache do pipeline 2D (run_cxas usa pipeline_cxas)


def load(path: Path):
    R = defaultdict(dict)       # (cond, method) -> case -> rec
    for line in path.read_text().splitlines():
        r = json.loads(line)
        R[(r["condition"], r["method"])][r["case"]] = r
    for cond in CONDITIONS:
        h, t = R.get((cond, "hull"), {}), R.get((cond, "template"), {})
        R[(cond, "template_ef")] = {c: (t[c] if c in t and t[c]["ok"] else h[c]) for c in h}
    return R


def _fmt(m, lo, hi, d=2):
    if m is None or (isinstance(m, float) and math.isnan(m)):
        return "—"
    if isinstance(lo, float) and math.isnan(lo):
        return f"{m:.{d}f}"
    return f"{m:.{d}f} [{lo:.{d}f}–{hi:.{d}f}]"


def vals(recs: dict, key: str, metric: str):
    out = []
    for r in recs.values():
        m = (r.get("metrics") or {}).get(key) or {}
        if m.get("present"):
            v = m.get(metric)
            if v is not None and not (isinstance(v, float) and math.isnan(v)):
                out.append(abs(v) if metric == "vol_err_pct_abs" else v)
    return out


def table(R, cond: str) -> str:
    rows = ["| estrutura | método | n/N | Dice | IoU | Dice só forma | HD95 (mm) | MSD (mm) | erro vol. abs. (%) | erro vol. mediano (%) |",
            "|---|---|---|---|---|---|---|---|---|---|"]
    for k in EVAL_KEYS:
        for meth in ("hull", "template", "template_ef"):
            recs = R.get((cond, meth), {})
            if not recs:
                continue
            N = len(recs)
            n = sum(1 for r in recs.values() if ((r.get("metrics") or {}).get(k) or {}).get("present"))
            ve = vals(recs, k, "vol_err_pct")
            cells = [NAMES[k], meth, f"{n}/{N}"]
            for met, d in (("dice", 2), ("iou", 2), ("dice_shape", 2), ("hd95", 1), ("msd", 1)):
                cells.append(_fmt(*bootstrap_ci(vals(recs, k, met)), d=d))
            cells.append(_fmt(*bootstrap_ci([abs(v) for v in ve]), d=0))
            cells.append(f"{np.median(ve):+.0f}" if ve else "—")
            rows.append("| " + " | ".join(cells) + " |")
    return "\n".join(rows)


def paired(R, cond: str, metric: str = "dice", missing_zero: bool = True) -> str:
    """Diferença pareada template_ef − hull por estrutura (ausente = 0 de Dice se missing_zero)."""
    rows = [f"| estrutura | Δ{metric} médio (template_ef − hull) [IC 95%] | casos em que template_ef > hull |",
            "|---|---|---|"]
    h, t = R.get((cond, "hull"), {}), R.get((cond, "template_ef"), {})
    for k in EVAL_KEYS:
        d = []
        for c in h:
            if c not in t:
                continue
            a = ((h[c].get("metrics") or {}).get(k) or {})
            b = ((t[c].get("metrics") or {}).get(k) or {})
            va = a.get(metric) if a.get("present") else (0.0 if missing_zero else None)
            vb = b.get(metric) if b.get("present") else (0.0 if missing_zero else None)
            if va is None or vb is None:
                continue
            d.append(vb - va)
        m, lo, hi = bootstrap_ci(d)
        rows.append(f"| {NAMES[k]} | {_fmt(m, lo, hi, 3)} | {sum(x > 0 for x in d)}/{len(d)} |")
    return "\n".join(rows)


def summary(R) -> str:
    rows = ["| condição | método | casos | falhas do método | Dice médio (5 estruturas moles*) | erro vol. abs. pulmões (%) | tempo recon (s) |",
            "|---|---|---|---|---|---|---|"]
    soft = ("right_lung", "left_lung", "heart", "aorta", "trachea")
    for cond in CONDITIONS:
        for meth in METHODS:
            recs = R.get((cond, meth), {})
            if not recs:
                continue
            fails = sum(1 for r in recs.values() if not r["ok"])
            per_case = []
            for r in recs.values():
                m = r.get("metrics") or {}
                per_case.append(np.mean([(m.get(k) or {}).get("dice", 0.0) if (m.get(k) or {}).get("present") else 0.0
                                         for k in soft]))
            lv = [abs(v) for k in ("right_lung", "left_lung") for v in vals(recs, k, "vol_err_pct")]
            ts = [r.get("recon_s") for r in recs.values() if r.get("recon_s")]
            rows.append(f"| {COND_PT[cond]} | {meth} | {len(recs)} | {fails} | {_fmt(*bootstrap_ci(per_case))} | "
                        f"{_fmt(*bootstrap_ci(lv), d=0)} | {np.median(ts):.1f} |" if ts else "")
    return "\n".join(rows)


def inputs_summary(R) -> str:
    from collections import Counter
    out = []
    for view in ("pa", "lat"):
        c = Counter()
        recs = R.get(("pipeline", "hull"), {})
        for r in recs.values():
            c.update(r["inputs"][view])
        out.append(f"{view.upper()}: " + ", ".join(f"{k} {v}/{len(recs)}" for k, v in c.most_common()))
    views = Counter((r["view_pa"], r["view_lat"]) for r in R.get(("pipeline", "hull"), {}).values())
    out.append("incidências detectadas (PA, perfil): " + ", ".join(f"{a}/{b}: {n}" for (a, b), n in views.items()))
    return "\n".join(out)


def masks2d_table(R) -> str:
    """Dice 2D entre a máscara do pipeline real (cache) e a projeção ideal, por incidência; perfil: pulmões
    comparados como `lung_field` (união D+E). Ausente conta 0."""
    import base64
    import io

    from PIL import Image

    from app.schemas import RXImageAnalysis
    from bench.recon3d_gt.drr import load_case
    acc = defaultdict(list)
    for cid in sorted(R.get(("pipeline", "hull"), {})):
        case = load_case(str(DATA / f"{cid}_ct.nii.gz"), str(DATA / f"{cid}_mask.nii.gz"), cid)
        ideal = {k: case.masks2d(k) for k in EVAL_KEYS}
        for vi, view in ((0, "pa"), (1, "lat")):
            a = RXImageAnalysis.model_validate_json((PIPE / f"{cid}_{view}.json").read_text())
            pm = {s.key: np.asarray(Image.open(io.BytesIO(base64.b64decode(s.mask_png_b64))).convert("L")
                                    .resize((case.drr_pa.shape[1] if vi == 0 else case.drr_lat.shape[1],
                                             case.drr_pa.shape[0]), Image.NEAREST)) > 127
                  for s in a.structures if s.mask_png_b64}
            keys = [k for k in EVAL_KEYS if not k.startswith("ribs")]
            if view == "lat":
                pm.setdefault("lung_field_", pm.get("lung_field"))
            for k in keys:
                g = ideal[k][vi]
                if view == "lat" and k in ("right_lung", "left_lung"):
                    if k == "left_lung":
                        continue
                    g = ideal["right_lung"][1] | ideal["left_lung"][1]
                    p, kk = pm.get("lung_field"), "pulmões (campo)"
                else:
                    p, kk = pm.get(k), NAMES[k]
                d = 0.0 if p is None or not p.any() else 2 * (p & g).sum() / (p.sum() + g.sum())
                acc[(view, kk)].append(float(d))
        del case
    rows = ["| incidência | estrutura | Dice 2D médio [IC 95%] | presente |", "|---|---|---|---|"]
    for (view, kk), v in acc.items():
        rows.append(f"| {view.upper()} | {kk} | {_fmt(*bootstrap_ci(v))} | {sum(x > 0 for x in v)}/{len(v)} |")
    return "\n".join(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", default=str(DATA / "results.jsonl"))
    ap.add_argument("--masks2d", action="store_true", help="Dice 2D pipeline x projeção ideal (recarrega as TCs)")
    args = ap.parse_args()
    R = load(Path(args.results))
    print("## Resumo\n")
    print(summary(R))
    print("\n*Dice médio por caso de pulmão D/E, coração, aorta e traqueia; estrutura ausente conta 0.\n")
    print("## Entradas do pipeline real\n")
    print(inputs_summary(R))
    for cond in CONDITIONS:
        print(f"\n## Condição: {COND_PT[cond]}\n")
        print(table(R, cond))
        print(f"\n### Pareado template_ef − hull ({COND_PT[cond]}), Dice, ausente = 0\n")
        print(paired(R, cond))
        print(f"\n### Pareado template_ef − hull ({COND_PT[cond]}), HD95 (mm; negativo = template melhor), só presentes\n")
        print(paired(R, cond, "hd95", missing_zero=False).replace("Δhd95", "ΔHD95")
              .replace("casos em que template_ef > hull", "casos em que template_ef > hull (pior)"))
    if args.masks2d:
        print("\n## Qualidade 2D do pipeline real contra a projeção ideal (Dice 2D por incidência)\n")
        print(masks2d_table(R))


if __name__ == "__main__":
    main()
