"""Avaliação dos protótipos pediátricos em data/datasets/pediatria_rx (N=35). Só leitura; não treina nada.

Uso (da raiz do repo): python -I backend/proto/ped_eval.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
from app.rx.pediatria import age_bands as AB, thymus as T   # noqa: E402
from bench.rx_bench import dice_iou, load_gray, load_mask   # noqa: E402

D = ROOT / "data" / "datasets" / "pediatria_rx"


def load(id_, man):
    img = load_gray(D / man[id_]["path"], 1024)
    sh = img.shape
    gt = {k: load_mask(D / p, sh) for k, p in man[id_]["extra"]["masks"].items()}
    if "lungs" not in gt:
        gt["lungs"] = gt["left_lung"] | gt["right_lung"]
    pr = {k: np.array(Image.open(D / "candidates" / id_ / f"{k}.png")) > 0 for k in ("lungs", "heart")}
    return gt, pr


def main():
    res = json.load(open(D / "results.json"))
    man = {json.loads(l)["id"]: json.loads(l) for l in open(D / "manifest.jsonl")}
    data = {i: load(i, man) for i in res}
    age = {i: res[i]["age_months"] for i in res}
    split = {i: res[i]["split"] for i in res}
    young = [i for i in res if age[i] < 60]
    old = [i for i in res if age[i] >= 60]
    out = {"n_total": len(res), "n_young_lt60m": len(young), "n_old": len(old)}

    def dice(i, m):
        return dice_iou(m, data[i][0]["lungs"])[0]

    base = {i: dice(i, data[i][1]["lungs"]) for i in res}
    out["baseline_dice_young"] = float(np.mean([base[i] for i in young]))
    out["baseline_dice_old"] = float(np.mean([base[i] for i in old]))

    loo = {}
    for i in young:
        tr = [(data[j][1]["lungs"], data[j][0]["lungs"]) for j in young if j != i]
        sh = T.fit_shifts(tr)
        loo[i] = dice(i, T.trim_upper_mediastinum(data[i][1]["lungs"], age[i], sh).mask)
    out["loo_young"] = {"mean_before": out["baseline_dice_young"], "mean_after": float(np.mean(list(loo.values()))),
                        "per_image": {i: [round(base[i], 3), round(loo[i], 3)] for i in young},
                        "n_improved": int(sum(loo[i] > base[i] for i in young)), "n": len(young),
                        "worst_delta": float(min(loo[i] - base[i] for i in young))}
    dev_y = [i for i in young if split[i] == "dev"]
    test_y = [i for i in young if split[i] == "test"]
    sh_dev = T.fit_shifts([(data[j][1]["lungs"], data[j][0]["lungs"]) for j in dev_y])
    out["shifts_dev"] = [round(x, 3) for x in sh_dev]
    out["dev_to_test"] = {"n_dev": len(dev_y), "n_test": len(test_y), "test_ids": test_y,
                          "test_before": [round(base[i], 3) for i in test_y],
                          "test_after": [round(dice(i, T.trim_upper_mediastinum(data[i][1]["lungs"], age[i], sh_dev).mask), 3) for i in test_y]}
    sh_all = T.fit_shifts([(data[j][1]["lungs"], data[j][0]["lungs"]) for j in young])
    out["shifts_all_young"] = [round(x, 3) for x in sh_all]
    forced = []
    for i in old:
        m = T.trim_upper_mediastinum(data[i][1]["lungs"], 0, sh_all).mask
        forced.append(dice(i, m) - base[i])
    out["control_forced_on_old"] = {"n": len(old), "mean_delta": float(np.mean(forced)), "n_worse": int(sum(x < 0 for x in forced))}
    out["control_gated_on_old_unchanged"] = all(
        (T.trim_upper_mediastinum(data[i][1]["lungs"], age[i], sh_all).mask == data[i][1]["lungs"]).all() for i in old)

    mont = [i for i in res if res[i].get("ctr_gt")]
    rows, agree = [], 0
    nm = lambda v: {"aumento_possivel": "aumentado", "dentro_do_esperado": "normal"}.get(v.category, v.category)
    for i in mont:
        vm = AB.classify_ctr(res[i]["ctr_from_pred_masks"], age[i], "PA")
        vg = AB.classify_ctr(res[i]["ctr_gt"], age[i], "PA")
        rows.append((i, age[i], round(res[i]["ctr_gt"], 3), round(res[i]["ctr_from_pred_masks"], 3), nm(vg), nm(vm)))
        agree += nm(vg) == nm(vm)
    out["ctr_classification_montgomery"] = {"n": len(mont), "n_agree_model_vs_gt": agree, "rows": rows}
    emit = {i: AB.classify_ctr(res[i]["ctr_from_pred_masks"], age[i], None) for i in res}
    out["gate_emit_counts"] = {"emit": sum(v.emit for v in emit.values()), "blocked": sum(not v.emit for v in emit.values())}
    wl = json.load(open(ROOT / "backend" / "proto" / "ped_view_weak_labels.json"))
    truth = {i: "AP" for i in wl["AP"]}
    truth.update({i: "PA" for i in wl["PA_shenzhen"]})
    truth.update({i: "PA" for i in res if i.startswith("MCUCXR")})
    pred = {i: AB.ap_prior(age[i], None)[0] for i in truth}
    tp = sum(pred[i] == "AP" and truth[i] == "AP" for i in truth)
    out["ap_prior_vs_weak_labels"] = {"n_labeled": len(truth), "accuracy": sum(pred[i] == truth[i] for i in truth) / len(truth),
                                      "AP_recall": f"{tp}/{sum(v == 'AP' for v in truth.values())}",
                                      "PA_specificity": f"{sum(pred[i] == 'PA' and truth[i] == 'PA' for i in truth)}/{sum(v == 'PA' for v in truth.values())}",
                                      "wrong": [i for i in truth if pred[i] != truth[i]], "in_sample_threshold": True}
    s = json.dumps(out, indent=1, ensure_ascii=False)
    print(s)
    (ROOT / "backend" / "proto" / "ped_eval_result.json").write_text(s)


if __name__ == "__main__":
    main()
