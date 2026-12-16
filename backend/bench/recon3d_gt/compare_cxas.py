"""Antes (results.jsonl, CXAS desligado) x depois (results_cxas.jsonl, MEDLENS_RX_CXAS=1) + híbrido.

    python -m bench.recon3d_gt.compare_cxas [--masks2d]
"""
from __future__ import annotations

import argparse
import json
import math
from collections import defaultdict

import numpy as np

from bench.recon3d_gt import report as rp
from bench.recon3d_gt.drr import EVAL_KEYS
from bench.recon3d_gt.metrics import bootstrap_ci
from bench.recon3d_gt.run import DATA

SERIES = [("hull", "antes"), ("template_ef", "antes"), ("hull", "depois"), ("template_ef", "depois"),
          ("hybrid", "depois")]


def load_all():
    old = rp.load(DATA / "results.jsonl")
    new = defaultdict(dict)
    for line in (DATA / "results_cxas.jsonl").read_text().splitlines():
        r = json.loads(line)
        new[(r["condition"], r["method"])][r["case"]] = r
    for cond in ("pipeline", "pipeline_pa"):
        h, t = new.get((cond, "hull"), {}), new.get((cond, "template"), {})
        new[(cond, "template_ef")] = {c: (t[c] if c in t and t[c]["ok"] else h[c]) for c in h}
    return old, new


def get(old, new, cond, meth, when):
    return (old if when == "antes" else new).get((cond, meth), {})


def val(rec, k, metric, zero):
    m = ((rec.get("metrics") or {}).get(k) or {})
    if m.get("present"):
        v = m.get(metric)
        return None if v is None or (isinstance(v, float) and math.isnan(v)) else v
    return 0.0 if zero else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--masks2d", action="store_true")
    a = ap.parse_args()
    old, new = load_all()
    for cond, title in (("pipeline", "Pipeline real completo"), ("pipeline_pa", "PA real + perfil ideal")):
        print(f"\n### {title}: Dice (ausente = 0) / HD95 mm (só presentes) / erro de volume % (média abs., só presentes)\n")
        print("| estrutura | " + " | ".join(f"{m} {w}" for m, w in SERIES) + " |")
        print("|---|" + "---|" * len(SERIES))
        for k in EVAL_KEYS:
            if k.startswith("ribs"):
                continue
            cells = []
            for m, w in SERIES:
                recs = get(old, new, cond, m, w)
                if not recs:
                    cells.append("—")
                    continue
                n = sum(1 for r in recs.values() if ((r.get("metrics") or {}).get(k) or {}).get("present"))
                d = np.mean([val(r, k, "dice", True) for r in recs.values()])
                h = [v for r in recs.values() if (v := val(r, k, "hd95", False)) is not None]
                e = [abs(v) for r in recs.values() if (v := val(r, k, "vol_err_pct", False)) is not None]
                cells.append(f"{d:.2f} / {np.mean(h):.0f} / {np.mean(e):.0f}% ({n}/{len(recs)})" if h else f"{d:.2f} / — ({n}/{len(recs)})")
            print(f"| {rp.NAMES[k]} | " + " | ".join(cells) + " |")
        print(f"\n#### Pareados ({title}); Δ = B − A, Dice ausente = 0, [IC95 bootstrap]; HD95 só onde ambos presentes; Δ erro de volume = |erro| B − |erro| A\n")
        print("| comparação | estrutura | ΔDice | ΔHD95 (mm) | Δ|erro vol| (pp) | B>A em Dice |")
        print("|---|---|---|---|---|---|")
        pairs = [("hull depois − hull antes", ("hull", "antes"), ("hull", "depois")),
                 ("template_ef depois − template_ef antes", ("template_ef", "antes"), ("template_ef", "depois")),
                 ("template_ef − hull (depois)", ("hull", "depois"), ("template_ef", "depois")),
                 ("híbrido − hull (depois)", ("hull", "depois"), ("hybrid", "depois")),
                 ("híbrido − template_ef (depois)", ("template_ef", "depois"), ("hybrid", "depois")),
                 ("híbrido depois − hull antes", ("hull", "antes"), ("hybrid", "depois"))]
        for name, (ma, wa), (mb, wb) in pairs:
            A, B = get(old, new, cond, ma, wa), get(old, new, cond, mb, wb)
            for k in EVAL_KEYS:
                if k.startswith("ribs"):
                    continue
                dd, dh, dv = [], [], []
                for c in A:
                    if c not in B:
                        continue
                    dd.append(val(B[c], k, "dice", True) - val(A[c], k, "dice", True))
                    ha, hb = val(A[c], k, "hd95", False), val(B[c], k, "hd95", False)
                    if ha is not None and hb is not None:
                        dh.append(hb - ha)
                    va, vb = val(A[c], k, "vol_err_pct", False), val(B[c], k, "vol_err_pct", False)
                    if va is not None and vb is not None:
                        dv.append(abs(vb) - abs(va))
                f = lambda x, d: rp._fmt(*bootstrap_ci(x), d=d)
                print(f"| {name} | {rp.NAMES[k]} | {f(dd, 3)} | {f(dh, 1)} | {f(dv, 0)} | {sum(x > 0 for x in dd)}/{len(dd)} |")
    # perfil encontrou nada
    print("\n### Perfil: nada encontrado (nenhuma estrutura) e entradas\n")
    for when, R_ in (("antes", old), ("depois", new)):
        recs = R_.get(("pipeline", "hull"), {})
        nothing = sum(1 for r in recs.values() if not r["inputs"]["lat"])
        nof = sum(1 for r in recs.values() if not any(k not in ("lung_field", "diaphragm") for k in r["inputs"]["lat"]))
        fails = {m: sum(1 for r in R_.get(("pipeline", m), {}).values() if not r["ok"]) for m in ("hull", "template")}
        print(f"- {when}: lista vazia {nothing}/{len(recs)}; sem nenhuma estrutura além de pulmão/diafragma {nof}/{len(recs)}; falhas do método {fails}")
        from collections import Counter
        c = Counter()
        for r in recs.values():
            c.update(r["inputs"]["lat"])
        print("  - LAT: " + ", ".join(f"{k} {v}/{len(recs)}" for k, v in c.most_common()))
    if a.masks2d:
        import os
        rp.PIPE = DATA / "pipeline_cxas"
        print("\n### Dice 2D do pipeline com CXAS contra a projeção ideal\n")
        rp.R_ = None
        print(rp.masks2d_table({("pipeline", "hull"): new[("pipeline", "hull")]}))


if __name__ == "__main__":
    main()
