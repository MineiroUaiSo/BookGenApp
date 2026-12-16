"""Verifica o híbrido NO APP (MEDLENS_RECON3D_HYBRID=aorta) contra o híbrido montado na bancada (run_cxas).

    MEDLENS_RX_THREADS=2 OMP_NUM_THREADS=2 python -m bench.recon3d_gt.verify_hybrid_app

Usa o cache 2D `pipeline_cxas/` (sem rodar o CXAS). Saída: tabela hull x híbrido-app x híbrido-bancada (aorta)."""
from __future__ import annotations

import json
import sys
from collections import defaultdict

import numpy as np

from bench.recon3d_gt import run as R
from bench.recon3d_gt.drr import load_case
from bench.recon3d_gt.run_cxas import _shift_pred, evaluate_parts

DATA = R.DATA
KEYS = ("aorta", "right_lung", "heart")


def main():
    from app.schemas import RXImageAnalysis
    ref = defaultdict(dict)
    for line in (DATA / "results_cxas.jsonl").read_text().splitlines():
        r = json.loads(line)
        if r["condition"] == "pipeline" and r["method"] in ("hull", "hybrid") and r.get("ok"):
            ref[r["method"]][r["case"]] = r["metrics"]
    sel = json.loads((DATA / "selection.json").read_text())
    rows = defaultdict(lambda: defaultdict(list))
    for cid in sorted(k for k, v in sel.items() if v["status"] == "ok"):
        case = load_case(str(DATA / f"{cid}_ct.nii.gz"), str(DATA / f"{cid}_mask.nii.gz"), cid)
        F = RXImageAnalysis.model_validate_json((DATA / "pipeline_cxas" / f"{cid}_pa.json").read_text())
        L = RXImageAnalysis.model_validate_json((DATA / "pipeline_cxas" / f"{cid}_lat.json").read_text())
        for meth in ("hull", "hybrid_app"):
            try:
                glb, vols, _ = R.run_method(meth, F, L)
                pr, _s = _shift_pred(case, R.glb_voxels(glb, case.vox), 30)
                m = evaluate_parts(case, {k: (pr[k], vols.get(k)) for k in pr})
            except Exception as e:
                print(cid, meth, "falhou", e, file=sys.stderr)
                continue
            for k in KEYS:
                x = m[k]
                if x.get("present"):
                    rows[(meth, k)]["dice"].append(x["dice"]); rows[(meth, k)]["err"].append(abs(x["vol_err_pct"]))
                else:
                    rows[(meth, k)]["dice"].append(0.0)
        for meth in ("hull", "hybrid"):
            for k in KEYS:
                x = ref[meth].get(cid, {}).get(k, {})
                if x.get("present"):
                    rows[("bancada_" + meth, k)]["dice"].append(x["dice"]); rows[("bancada_" + meth, k)]["err"].append(abs(x["vol_err_pct"]))
                else:
                    rows[("bancada_" + meth, k)]["dice"].append(0.0)
        print(cid, "ok", flush=True)
    print("\n| método | estrutura | Dice (ausente=0) | erro vol. abs. % | n |\n|---|---|---|---|---|")
    for (meth, k), d in rows.items():
        print(f"| {meth} | {k} | {np.mean(d['dice']):.3f} | {np.mean(d['err']) if d['err'] else float('nan'):.1f} | {len(d['dice'])} |")


if __name__ == "__main__":
    main()
