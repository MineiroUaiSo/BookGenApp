"""R6 lote B: alert/rule evaluation on the B0 cache (IU dev, validação cruzada por estudo) + weak external check.

    python -m bench.rx_rules_eval calib   [--write] [--spec-possible 0.85]   # B1: recalibration (scores table)
    python -m bench.rx_rules_eval normals [--config current|DIR] [--cv]                 # B3
    python -m bench.rx_rules_eval effusion                                   # B2: geometric effusion features + gate
    python -m bench.rx_rules_eval geom                                       # B3(2): geometric rules vs normals
    python -m bench.rx_rules_eval ctr                                        # B4: ICT ROC table, PA x AP
    python -m bench.rx_rules_eval epmc    [--config ...]                     # weak external (Europe PMC captions)
    python -m bench.rx_rules_eval all --json OUT

Data discipline: IU is DEV ONLY (TorchXRayVision 'all' trained on OpenI = IU -> optimistic). Every IU number here is
"IU dev, validação cruzada por estudo" (sha1(study) % 5 folds): thresholds fitted on 4 folds, applied to the 5th,
pooled. Negatives in two columns: rx.normal studies and "other abnormal without the target". Studies are aggregated
with OUR views (region chest + PA/AP detected, in scope); a study without such a frontal is "sem predição" and counted
apart. Findings are recomputed with the PRODUCTION code (app.rx.findings.study_findings) from the cached measurements
and scores — no rule is duplicated here. CIs: Wilson for proportions, bootstrap by study for AUC.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import types
from collections import Counter, defaultdict
from contextlib import contextmanager
from pathlib import Path
from typing import Optional

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from bench import rx_round2 as R2  # noqa: E402
from bench.rx_bench import auc_ci, auc_score, text_labels, wilson  # noqa: E402

TUNING = HERE / "tuning"
K = 5
# pathologies whose curve is SHIPPED (R6 decision, see trilha_r6_B_log.md): the IU targets of the plan. The proxy-label
# pathologies (Lung Opacity, Edema, Emphysema, Fracture, Hernia, ...) are evaluated (--all-pathologies) but not shipped:
# each extra curve at spec 0.90 adds its own false alerts on rx.normal (alert budget) and their IU labels are proxies.
# Pneumothorax: 26 dev positives (>= 20, plan B1 i) and a curve fits (AUC 0.87 CV), but its cuts sit on the TXRV 0.50
# plateau (0.501/0.502) and the weak external check fired it on 52% of Europe PMC chest figures WITHOUT the caption
# label (0.3% before): not shipped; stays "sem curva, nunca afastado" (raw 0.65 + evidência insuficiente).
SHIP = ["Atelectasis", "Consolidation", "Pneumonia", "Effusion", "Cardiomegaly"]

# IU raw-label families evaluated in B3 (target -> raw labels) and the finding codes that "cover" each target
TARGETS = {
    "derrame": ({"rx.pleural_effusion", "rx.costophrenic_blunting"}, ("rx.model.effusion", "rx.costophrenic_blunting", "rx.pleural_effusion")),
    "cardiomegalia": ({"rx.cardiomegaly"}, ("rx.cardiomegaly", "rx.cardiothoracic_ratio_borderline", "rx.model.cardiomegaly", "rx.model.enlarged_cardiomediastinum")),
    "consolidacao": ({"rx.consolidation"}, ("rx.model.consolidation", "rx.model.pneumonia", "rx.model.lung_opacity", "rx.model.infiltration")),
    "atelectasia": ({"rx.atelectasis"}, ("rx.model.atelectasis", "rx.model.lung_opacity", "rx.model.infiltration")),
    "pneumotorax": ({"rx.pneumothorax"}, ("rx.model.pneumothorax",)),
    "hemicupula": ({"rx.hemidiaphragm_elevation"}, ("rx.hemidiaphragm_elevation",)),
    "congestao": ({"rx.pulmonary_congestion"}, ("rx.model.edema",)),
}
NON_ALERT_PREFIX = ("rx.model_indeterminate.", "rx.technique_limitations", "rx.cardiothoracic_ratio_normal")


# ------------------------------------------------------------------------------------------------ helpers
def wl(k: int, n: int) -> dict:
    lo, hi = wilson(k, n)
    return {"k": int(k), "n": int(n), "p": (k / n if n else float("nan")), "ci": [lo, hi]}


def fmt(d: dict) -> str:
    if not d or not d.get("n"):
        return "-"
    return f"{d['p']:.3f} [{d['ci'][0]:.3f}, {d['ci'][1]:.3f}] ({d['k']}/{d['n']})"


def is_alert(f: dict) -> bool:
    """Production definition (app.rx.findings.is_alert, R6 owner decision): ICT 'limítrofe' and model 'possível' are
    observations, not alerts. NON_ALERT_PREFIX above is the pre-decision definition (kept for the 'antes' column)."""
    from app.rx.findings import is_alert as prod_is_alert
    return prod_is_alert(f)


def is_alert_legacy(f: dict) -> bool:
    return f["severity"] != "normal" and not f["code"].startswith(NON_ALERT_PREFIX)


def is_alert_plan(f: dict) -> bool:
    """Plan B3 definition: severity 'abnormal' or a model finding 'sugestivo' (rx.model.* not graded 'Possível')."""
    return f["severity"] in ("abnormal", "critical") or (f["code"].startswith("rx.model.")
                                                        and not str(f.get("label", "")).startswith("Possível"))


@contextmanager
def config(calib: Optional[Path] = None, thr: Optional[Path] = None, ctr: Optional[str] = None):
    """Point the production modules at a calibration/threshold file pair (None = shipped files)."""
    from app.rx import calibration as CAL
    from app.rx import findings as F
    old = (CAL._PATH, CAL._CALIB, F._THRESHOLDS_PATH, F._TUNING, os.environ.get("MEDLENS_RX_CTR_BANDS"))
    try:
        if calib is not None:
            CAL._PATH = Path(calib)
        if thr is not None:
            F._THRESHOLDS_PATH = Path(thr)
        CAL._CALIB, F._TUNING = None, None
        if ctr:
            os.environ["MEDLENS_RX_CTR_BANDS"] = ctr
        yield
    finally:
        CAL._PATH, CAL._CALIB, F._THRESHOLDS_PATH, F._TUNING = old[0], None, old[2], None
        if old[4] is None:
            os.environ.pop("MEDLENS_RX_CTR_BANDS", None)
        else:
            os.environ["MEDLENS_RX_CTR_BANDS"] = old[4]


def config_paths(name: str) -> tuple[Optional[Path], Optional[Path]]:
    if name == "current":
        return None, None
    d = Path(name)
    return d / "rx_calibration.json", d / "rx_thresholds.json"


# ------------------------------------------------------------------------------------------------ cache -> studies
def _unit(key: str) -> str:
    if key.endswith("_pct"):
        return "%"
    if key.startswith("costophrenic_angle"):
        return "°"
    if key in ("cardiothoracic_ratio", "lung_area_ratio_L_R"):
        return ""
    return "px"


def image_ns(row: dict):
    """Minimal RXImageAnalysis stand-in (the attributes app.rx.findings reads) rebuilt from a cache row."""
    from app.schemas import BodyRegion, RXMeasurement, RXView
    ms = [RXMeasurement(key=k, label=k, value=v, unit=_unit(k)) for k, v in (row.get("meas") or {}).items() if v is not None]
    st = [types.SimpleNamespace(key=k, origin=o) for k, o in (row.get("structs") or {}).items()]
    return types.SimpleNamespace(view=RXView(row["view"]), region=BodyRegion(row["region"]),
                                 region_uncertain=bool(row.get("region_uncertain")), out_of_scope=bool(row.get("out_of_scope")),
                                 measurements=ms, structures=st, quality=row.get("quality") or {},
                                 model_scores=row.get("scores") or {})


def is_frontal(row: dict) -> bool:
    return (row.get("region") == "chest" and row.get("view") in ("PA", "AP") and not row.get("out_of_scope")
            and not row.get("region_uncertain"))


def studies(rows: list[dict]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for r in rows:
        s = out.setdefault(r["group"], {"group": r["group"], "raw": set(r["raw_labels"]), "images": [], "fold": R2.cv_fold(r["group"])})
        s["images"].append(r)
    for s in out.values():
        s["images"].sort(key=lambda r: r["id"])
        s["frontals"] = [r for r in s["images"] if is_frontal(r)]
        s["normal"] = "rx.normal" in s["raw"]
    return out


def complete_studies(st: dict[str, dict], tasks_by_group: dict[str, int]) -> dict[str, dict]:
    """Only studies whose non-lateral (manifest) images are all cached, so a partial cache never hides an image."""
    return {g: s for g, s in st.items() if len([r for r in s["images"] if (r["gt_view"] or "").upper() != "LATERAL"]) >= tasks_by_group.get(g, 0)}


def iu_task_counts() -> dict[str, int]:
    c: Counter = Counter()
    for t in R2.build_extract_tasks("iu", None):
        if (t["gt_view"] or "").upper() != "LATERAL":
            c[t["group"]] += 1
    return dict(c)


def study_findings_now(s: dict) -> list[dict]:
    from app.rx.findings import study_findings
    return [{"code": f.code, "severity": f.severity, "label": f.label} for f in study_findings([image_ns(r) for r in s["images"]])]


def bench_rows(st: dict[str, dict], frontal_only: bool = True) -> list[dict]:
    """rx_bench-format study rows for bench.calibrate_rx / bench.tune_rx_thresholds (scores of OUR frontals)."""
    out = []
    for g, s in st.items():
        imgs = s["frontals"] if frontal_only else s["images"]
        rec = types.SimpleNamespace(labels=sorted(s["raw"]))
        out.append({"ok": True, "mode": "model", "id": g, "gt_labels": sorted(text_labels(rec)), "gt_raw": sorted(s["raw"]),
                    "images": [{"scores": r.get("scores") or {}} for r in imgs if r.get("scores")],
                    "findings": s.get("findings", [])})
    return out


def scores_rows() -> list[dict]:
    """Full-N score table (fast pass, manifest non-lateral views) as rx_bench-format study rows."""
    by: dict[str, dict] = {}
    for r in R2.load_rows("iu", kind="scores"):
        s = by.setdefault(r["group"], {"ok": True, "mode": "model", "id": r["group"], "gt_raw": r["raw_labels"],
                                       "gt_labels": sorted(text_labels(types.SimpleNamespace(labels=r["raw_labels"]))),
                                       "images": [], "findings": []})
        s["images"].append({"scores": r["scores"]})
    return list(by.values())


# ------------------------------------------------------------------------------------------------ B1 calibration
def cmd_calib(a) -> dict:
    from bench import calibrate_rx as C
    from bench import tune_rx_thresholds as T
    rows = scores_rows()
    pathos = list(T.IU_RAW_TARGET) if a.all_pathologies else SHIP + ["Pneumothorax"]
    doc, summ = C.calibrate(rows, k=K, seed=None, spec=0.90, sens=0.95, n_boot=a.n_boot,
                            spec_possible=a.spec_possible, pathologies=pathos)
    doc["pathologies"] = {p: e for p, e in doc["pathologies"].items() if p in SHIP}   # evaluated != shipped
    # legacy operating points of the SHIPPED file on the same studies (before), out-of-sample only for studies that
    # were not in the old 800-study tuning cache (unknown here -> reported as "config atual", partially in-sample)
    with config():
        from app.rx import calibration as CAL
        shipped = {p: dict(e) for p, e in CAL._load().items()}
    before = {}
    for p in pathos:
        y, s, g = C.samples(rows, p)
        if p not in shipped or not y:
            continue
        e = shipped[p]
        y, s = np.asarray(y, bool), np.asarray(s, float)
        sel = s >= e["raw_high"]
        before[p] = {"sugestivo_sens": wl(int((y & sel).sum()), int(y.sum())),
                     "sugestivo_spec": wl(int((~y & ~sel).sum()), int((~y).sum())),
                     "pos_em_nao_sugerido": wl(int((y & (s < e["raw_low"])).sum()), int(y.sum()))}
    thr = T.tune(rows, 0.90)
    for p in [p for p in thr["thresholds"] if p not in SHIP]:      # e.g. Pneumothorax: see SHIP (fallback stays 0.65)
        thr["thresholds"].pop(p)
        thr["metrics"][p]["nao_enviado"] = "limiar não enviado (R6): corte no platô 0,50 do TXRV; dispara em ~50% das figuras EPMC sem a legenda"
    res = {"n_studies": len(rows), "summary": summ, "before_shipped": before,
           "orcamento_alertas": alert_budget(rows, SHIP, a.spec_possible)}
    print(f"[B1] scores table: {len(rows)} studies (IU dev, manifest non-lateral views)")
    for p, i in summ.items():
        if "skipped" in i:
            print(f"  {p}: n={i['n']} pos={i['pos']} SKIP {i['skipped']}")
            continue
        z, e = i["cv_zones"], i["cv"]["ece"]
        print(f"  {p}: n={i['n']} pos={i['pos']} AUC={i['auc']:.3f} [{i['auc_ci'][0]:.3f},{i['auc_ci'][1]:.3f}] "
              f"ECE cal(CV)={e['cal']:.3f} [{e['cal_ci'][0]:.3f},{e['cal_ci'][1]:.3f}] | "
              f"possível+ sens={z['possivel_ou_mais']['sens']:.3f} spec={z['possivel_ou_mais']['spec']:.3f} | "
              f"sugestivo sens={z['sugestivo']['sens']:.3f} [{z['sugestivo']['sens_ci'][0]:.2f},{z['sugestivo']['sens_ci'][1]:.2f}] "
              f"spec={z['sugestivo']['spec']:.3f} | pos em não sugerido={z['pos_em_nao_sugerido']['frac']:.3f} | "
              f"cuts L/P/H={i['raw_low']}/{i.get('raw_possible')}/{i['raw_high']}")
        if p in before:
            b = before[p]
            print(f"      antes (arquivo atual): sugestivo sens={fmt(b['sugestivo_sens'])} spec={fmt(b['sugestivo_spec'])} "
                  f"pos não sugerido={fmt(b['pos_em_nao_sugerido'])}")
    for k, v in res["orcamento_alertas"].items():
        print(f"  rx.normal sem NENHUM alerta do modelo ({len(SHIP)} patologias enviadas, CV) com corte {k}: {fmt(v)}")
    if a.write:
        out = Path(a.out_dir)
        out.mkdir(parents=True, exist_ok=True)
        (out / "rx_calibration.json").write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        shipped_thr = json.loads((TUNING / "rx_thresholds.json").read_text(encoding="utf-8"))
        thr["costophrenic_rule"] = shipped_thr.get("costophrenic_rule", thr.get("costophrenic_rule"))   # B2 decides it
        for k in ("ctr_bands", "geometric_rules"):
            if k in shipped_thr:
                thr[k] = shipped_thr[k]
        (out / "rx_thresholds.json").write_text(json.dumps(thr, indent=2, ensure_ascii=False, default=float) + "\n", encoding="utf-8")
        print("escrito", out)
    return res


def alert_budget(rows: list[dict], pathos: list[str], spec_possible: float) -> dict:
    """Model-only 'alert budget' on rx.normal studies, out of fold: cuts per pathology fitted on 4 folds; a normal study
    is 'clean' when no pathology reaches the cut on the held-out fold. Also the legacy shipped cuts (raw_high)."""
    from bench import calibrate_rx as C
    from bench.tune_rx_thresholds import _study_scores, is_normal
    nor = [r for r in rows if is_normal(r)]
    folds = np.array([R2.cv_fold(r["id"]) for r in nor])
    out = {}
    for label, use in (("sugestivo (espec 0,90 por patologia)", "high"), (f"possível (espec {spec_possible:.2f} por patologia)", "pos")):
        hit = np.zeros(len(nor), bool)
        for p in pathos:
            y, s, g = C.samples(rows, p)
            if sum(y) < 10:
                continue
            y, s, g = np.asarray(y, bool), np.asarray(s, float), np.asarray(g)
            sf = np.array([R2.cv_fold(x) for x in g])
            sn = np.array([np.nan if v is None else v for v in _study_scores(nor, p)], float)
            for f in range(K):
                tr = sf != f
                lo, po, hi = C.cuts(y[tr], s[tr], 0.90, 0.95, spec_possible)
                cut = hi if use == "high" else po
                te = folds == f
                hit[te] |= np.nan_to_num(sn[te], nan=-1) >= cut
        out[label] = wl(int((~hit).sum()), len(nor))
    return out



# ------------------------------------------------------------------------------------------------ B3 normals/targets
def eval_alerts(st: dict[str, dict], precomputed: bool = False) -> dict:
    pred = {g: s for g, s in st.items() if s["frontals"]}
    nopred = [g for g, s in st.items() if not s["frontals"]]
    if not precomputed:
        for s in pred.values():
            s["findings"] = study_findings_now(s)
    normals = [s for s in pred.values() if s["normal"]]
    res: dict = {"n_studies": len(st), "sem_predicao": wl(len(nopred), len(st)),
                 "sem_predicao_normais": wl(sum(1 for g in nopred if st[g]["normal"]), sum(1 for s in st.values() if s["normal"]))}
    res["normais_sem_alerta"] = wl(sum(1 for s in normals if not any(is_alert(f) for f in s["findings"])), len(normals))
    res["normais_sem_alerta_plano"] = wl(sum(1 for s in normals if not any(is_alert_plan(f) for f in s["findings"])), len(normals))
    cnt = Counter()
    for s in normals:
        for c in {f["code"] for f in s["findings"] if is_alert(f)}:
            cnt[c] += 1
    res["disparos_em_normais"] = {c: wl(k, len(normals)) for c, k in cnt.most_common()}
    tg = {}
    for name, (labs, codes) in TARGETS.items():
        ss = [s for s in pred.values() if s["raw"] & labs]
        silent = sum(1 for s in ss if not any(is_alert(f) for f in s["findings"]))
        cover = sum(1 for s in ss if any(f["code"].startswith(codes) for f in s["findings"] if is_alert(f)))
        tg[name] = {"silencioso": wl(silent, len(ss)), "coberto": wl(cover, len(ss)),
                    "sem_predicao": sum(1 for g in nopred if st[g]["raw"] & labs)}
    res["alvos"] = tg
    others = [s for s in pred.values() if not s["normal"] and not any(s["raw"] & l for l, _ in TARGETS.values())]
    res["outros_anormais_sem_alerta"] = wl(sum(1 for s in others if not any(is_alert(f) for f in s["findings"])), len(others))
    return res


def print_alerts(tag: str, r: dict) -> None:
    print(f"[B3 {tag}] estudos={r['n_studies']} sem predição={fmt(r['sem_predicao'])}")
    print(f"  rx.normal sem alerta (qualquer achado exceto técnica/indeterminado): {fmt(r['normais_sem_alerta'])}")
    print(f"  rx.normal sem achado abnormal / rx.model.* (definição do plano): {fmt(r['normais_sem_alerta_plano'])}")
    print("  disparos em normais: " + ", ".join(f"{c} {d['k']}" for c, d in list(r["disparos_em_normais"].items())[:14]))
    for k, v in r["alvos"].items():
        print(f"  alvo {k}: silencioso={fmt(v['silencioso'])} coberto={fmt(v['coberto'])} sem predição={v['sem_predicao']}")
    print(f"  outros anormais sem alerta: {fmt(r['outros_anormais_sem_alerta'])}")


def load_iu_complete() -> dict[str, dict]:
    st = studies(R2.load_rows("iu"))
    return complete_studies(st, iu_task_counts())


def cv_calibration_files(spec_possible: Optional[float], out: Path) -> list[Path]:
    """Per held-out fold f: rx_calibration.json fitted (bench.calibrate_rx) on the score table WITHOUT fold f."""
    from bench import calibrate_rx as C
    rows = scores_rows()
    paths = []
    for f in range(K):
        tr = [r for r in rows if R2.cv_fold(r["id"]) != f]
        doc, _ = C.calibrate(tr, k=K, seed=None, n_boot=20, spec_possible=spec_possible, pathologies=SHIP)
        p = out / f"cv_calib_fold{f}.json"
        p.write_text(json.dumps(doc), encoding="utf-8")
        paths.append(p)
    return paths


def eval_alerts_cv(st: dict[str, dict], spec_possible: Optional[float], thr: Optional[Path], ctr: Optional[str], out: Path) -> dict:
    files = cv_calibration_files(spec_possible, out)
    for f in range(K):
        sub = {g: s for g, s in st.items() if s["fold"] == f and s["frontals"]}
        with config(files[f], thr, ctr):
            for s in sub.values():
                s["findings"] = study_findings_now(s)
    for s in st.values():
        s["_cv_done"] = True
    return eval_alerts(st, precomputed=True)


def cmd_normals(a) -> dict:
    st = load_iu_complete()
    c, t = config_paths(a.config)
    if a.cv:
        out = Path(a.out_dir)
        out.mkdir(parents=True, exist_ok=True)
        r = eval_alerts_cv(st, a.spec_possible if a.spec_possible > 0 else None, t, a.ctr, out)
        print_alerts(f"CV refit spec_possible={a.spec_possible}/{a.ctr or 'default'}", r)
        return r
    with config(c, t, a.ctr):
        r = eval_alerts(st)
    print_alerts(f"{a.config}/{a.ctr or 'default'}", r)
    return r


# ------------------------------------------------------------------------------------------------ B2 geometry
def _bottom(m: np.ndarray) -> np.ndarray:
    return np.where(m.any(axis=0), m.shape[0] - 1 - m[::-1].argmax(axis=0), -1)


def side_features(m: np.ndarray, img: np.ndarray, lateral_sign: int, other_h: float) -> Optional[dict]:
    """Geometric features of one lung mask (B2 list). lateral_sign -1: lateral side is image-left."""
    from skimage.morphology import convex_hull_image
    ys, xs = np.nonzero(m)
    if len(ys) < 150:
        return None
    y0, y1, x0, x1 = ys.min(), ys.max(), xs.min(), xs.max()
    H, W = y1 - y0 + 1, x1 - x0 + 1
    bot = _bottom(m)
    cols = np.arange(m.shape[1])
    valid = bot >= 0
    rel = (cols - x0) / max(1, W - 1)                       # 0 = image-left edge of this lung
    lat_rel = rel if lateral_sign < 0 else 1 - rel          # 0 = lateral edge
    lat3 = valid & (lat_rel <= 1 / 3)
    mid = valid & (lat_rel > 0.25) & (lat_rel <= 0.75)
    if lat3.sum() < 4 or mid.sum() < 4:
        return None
    y_lat_low = bot[lat3].max()
    top = np.sort(bot[mid])[: max(1, int(0.2 * mid.sum()))]
    y_apex = float(np.median(top))
    f = {"depth": (y_lat_low - y_apex) / H}
    # (2a) truncated corner: fill of the infero-lateral 20% x 15% box
    bx = (lat_rel <= 0.20) & (cols >= x0) & (cols <= x1)
    by0 = int(y1 - 0.15 * H)
    box = np.zeros_like(m)
    box[by0:y1 + 1, :] = bx[None, :]
    f["corner_fill"] = float(m[box].mean()) if box.any() else float("nan")
    # (2b) slope of the lower contour over the lateral third, + = contour goes DOWN towards the lateral wall
    cc = np.nonzero(lat3)[0]
    xl = lat_rel[cc]
    f["lat_slope"] = float(-np.polyfit(xl * W / H, bot[cc] / 1.0 / H, 1)[0]) if len(cc) >= 4 else float("nan")
    # (3) height asymmetry (this lung / other lung)
    f["height_ratio"] = H / other_h if other_h else float("nan")
    # (4)+(5) convex-hull deficit in the lower half and its brightness vs mid-third parenchyma
    hull = convex_hull_image(m)
    low = np.zeros_like(m)
    low[int(y0 + 0.5 * H):y1 + 1, :] = True
    deficit = hull & ~m & low
    f["hull_deficit"] = float(deficit.sum() / max(1, m.sum()))
    midband = m.copy()
    midband[: int(y0 + H / 3)] = False
    midband[int(y0 + 2 * H / 3):] = False
    band = np.zeros_like(m)
    band[int(y1 - 0.06 * H):y1 + 1, :] = lat3[None, :] | (lat_rel <= 0.33)[None, :]
    band &= hull & ~m
    ref = float(img[midband].mean()) if midband.any() else float("nan")
    f["corner_bright"] = (float(img[band].mean()) - ref) / 255.0 if band.sum() >= 5 else 0.0
    return f


# direction: True = larger value is more abnormal
FEAT_DIR = {"depth": False, "corner_fill": False, "lat_slope": False, "height_ratio": False,
            "hull_deficit": True, "corner_bright": True}


def image_features(row: dict) -> Optional[dict]:
    try:
        z = R2.load_npz(row)
    except FileNotFoundError:
        return None
    R, L = z.get("right_lung"), z.get("left_lung")
    if R is None or L is None or R.sum() < 150 or L.sum() < 150:
        return None
    img = z["img"].astype(np.float32)
    rl = float(np.nonzero(R)[1].mean()) < float(np.nonzero(L)[1].mean())   # patient right lung on image-left
    hR = np.ptp(np.nonzero(R)[0]) + 1
    hL = np.ptp(np.nonzero(L)[0]) + 1
    fr = side_features(R, img, -1 if rl else +1, hL)
    fl = side_features(L, img, +1 if rl else -1, hR)
    if fr is None or fl is None:
        return None
    out = {}
    for k, larger_bad in FEAT_DIR.items():
        a, b = fr[k], fl[k]
        vals = [v for v in (a, b) if v == v]
        if not vals:
            out[k] = float("nan")
            continue
        out[k] = max(vals) if larger_bad else min(vals)       # most abnormal side
    return out


def study_features(s: dict) -> Optional[dict]:
    fs = [f for f in (image_features(r) for r in s["frontals"]) if f]
    if not fs:
        return None
    out = {}
    for k, larger_bad in FEAT_DIR.items():
        vals = [f[k] for f in fs if f[k] == f[k]]
        out[k] = (max(vals) if larger_bad else min(vals)) if vals else float("nan")
    return out


def _abn(v: np.ndarray, k: str) -> np.ndarray:
    """Feature oriented so that larger = more abnormal."""
    return v if FEAT_DIR[k] else -v


def _auc_cv_logit(X: np.ndarray, y: np.ndarray, folds: np.ndarray, keep: Optional[int] = None,
                  always: tuple[int, ...] = ()) -> tuple[np.ndarray, Counter]:
    """Out-of-fold logistic scores. keep=N: inside each training fold, keep the N columns with the largest |AUC-0.5|
    (plus the `always` columns) -> feature selection never sees the held-out fold. Returns (scores, picks)."""
    from sklearn.linear_model import LogisticRegression
    p = np.empty(len(y))
    picks: Counter = Counter()
    for f in range(K):
        te, tr = folds == f, folds != f
        cols = list(range(X.shape[1]))
        if keep is not None:
            cand = [c for c in cols if c not in always]
            cand.sort(key=lambda c: -abs(auc_score(y[tr], X[tr, c]) - 0.5))
            cols = list(always) + cand[:keep]
        picks.update(cols)
        Xt = X[:, cols]
        mu, sd = Xt[tr].mean(0), Xt[tr].std(0) + 1e-9
        clf = LogisticRegression(C=1.0, max_iter=1000).fit((Xt[tr] - mu) / sd, y[tr])
        p[te] = clf.decision_function((Xt[te] - mu) / sd)
    return p, picks


def _sens_at_spec_cv(y, s, folds, spec=0.90) -> tuple[dict, dict]:
    pred = np.zeros(len(y), bool)
    for f in range(K):
        te, tr = folds == f, folds != f
        t = _thr_spec(y[tr], s[tr], spec)
        pred[te] = s[te] >= t
    return wl(int((y & pred).sum()), int(y.sum())), wl(int((~y & ~pred).sum()), int((~y).sum()))


def _thr_spec(y, s, spec):
    neg = np.sort(s[~y])
    k = int(math.floor((1 - spec) * len(neg) + 1e-9))
    return neg[len(neg) - 1 - k] + 1e-12 if k < len(neg) else -np.inf


def paired_boot_auc_diff(y, a, b, groups, n_boot=1000, seed=0) -> tuple[float, float, float]:
    rng = np.random.default_rng(seed)
    n = len(y)
    d = []
    for _ in range(n_boot):
        i = rng.integers(0, n, n)
        if y[i].all() or not y[i].any():
            continue
        d.append(auc_score(y[i], b[i]) - auc_score(y[i], a[i]))
    return auc_score(y, b) - auc_score(y, a), float(np.percentile(d, 2.5)), float(np.percentile(d, 97.5))


def cmd_effusion(a) -> dict:
    st = load_iu_complete()
    labs = TARGETS["derrame"][0]
    sel = [s for s in st.values() if s["frontals"] and (s["normal"] or s["raw"] & labs)]
    rows = []
    for s in sel:
        f = study_features(s)
        if f is None:
            continue
        sc = max((r["scores"].get("Effusion", 0.0) for r in s["frontals"] if r.get("scores")), default=float("nan"))
        rows.append((s["group"], bool(s["raw"] & labs), f, sc, s["fold"], s))
    y = np.array([r[1] for r in rows])
    folds = np.array([r[4] for r in rows])
    score = np.array([r[3] for r in rows])
    res = {"n": len(rows), "pos": int(y.sum()), "features": {}}
    print(f"[B2] derrame/seio vs rx.normal: n={len(rows)} pos={int(y.sum())} (IU dev, estudos completos com frontal nossa)")
    if y.sum() < 5 or (~y).sum() < 5:
        print("  positivos/negativos insuficientes")
        return res
    feats = {k: np.array([r[2][k] for r in rows], float) for k in FEAT_DIR}
    for k, v in feats.items():
        ok = np.isfinite(v)
        av = _abn(v[ok], k)
        au, lo, hi = auc_ci(y[ok], av, n_boot=1000)
        res["features"][k] = {"auc": au, "ci": [lo, hi], "n": int(ok.sum())}
        print(f"  {k}: AUC={au:.3f} [{lo:.3f},{hi:.3f}] (n={int(ok.sum())})")
    # costophrenic rule as shipped (production finding), for reference
    with config():
        cp = np.array([any(f["code"].startswith("rx.costophrenic_blunting") for f in study_findings_now(r[5])) for r in rows])
    res["regra_atual"] = {"sens": wl(int((y & cp).sum()), int(y.sum())), "spec": wl(int((~y & ~cp).sum()), int((~y).sum()))}
    print(f"  regra atual (ângulo >= 95°): sens={fmt(res['regra_atual']['sens'])} spec={fmt(res['regra_atual']['spec'])}")
    au_s, lo_s, hi_s = auc_ci(y[np.isfinite(score)], score[np.isfinite(score)], n_boot=1000)
    res["escore_effusion"] = {"auc": au_s, "ci": [lo_s, hi_s]}
    print(f"  escore Effusion (DenseNet) no mesmo conjunto: AUC={au_s:.3f} [{lo_s:.3f},{hi_s:.3f}]")
    names = list(FEAT_DIR)
    X = np.column_stack([np.nan_to_num(_abn(feats[k], k), nan=np.nanmedian(_abn(feats[k], k))) for k in names])
    pg, picks = _auc_cv_logit(X, y, folds, keep=3)
    au, lo, hi = auc_ci(y, pg, n_boot=1000)
    se, sp = _sens_at_spec_cv(y, pg, folds, 0.90)
    chosen = {names[c]: n for c, n in picks.most_common()}
    res["combo"] = {"features_escolhidas_por_fold": chosen, "auc_cv": au, "ci": [lo, hi], "sens_at_spec90": se, "spec": sp}
    print(f"  combinação (<=3 features escolhidas DENTRO de cada fold; contagem {chosen}; logística, CV por estudo): "
          f"AUC={au:.3f} [{lo:.3f},{hi:.3f}] sens@espec0,90={fmt(se)} espec={fmt(sp)}")
    fin = np.isfinite(score)
    Xs = np.column_stack([score[fin], X[fin]])
    p_both, _ = _auc_cv_logit(Xs, y[fin], folds[fin], keep=3, always=(0,))
    p_score, _ = _auc_cv_logit(score[fin][:, None], y[fin], folds[fin])
    d, dlo, dhi = paired_boot_auc_diff(y[fin], p_score, p_both, None)
    res["soma_ao_escore"] = {"delta_auc": d, "ci": [dlo, dhi]}
    print(f"  escore + geometria vs só escore (CV, bootstrap pareado por estudo): ΔAUC={d:+.3f} [{dlo:+.3f},{dhi:+.3f}]")
    gate = au >= 0.80 and se["p"] >= 0.50 and sp["p"] >= 0.88 and dlo > 0
    res["portao"] = {"aprovado": bool(gate), "criterio": "AUC>=0,80, sens>=0,50 a espec>=0,90 (±0,02; CV) e ΔAUC IC inferior > 0"}
    print(f"  PORTÃO: {'APROVADO' if gate else 'REPROVADO'} ({res['portao']['criterio']})")
    # FN/FP for overlays: ids are dev-only (IU) and are NOT written to versioned files
    order = np.argsort(pg)
    res["fn_ids"] = [rows[i][0] for i in order if y[i]][:10]
    res["fp_ids"] = [rows[i][0] for i in order[::-1] if not y[i]][:10]
    return res


# ------------------------------------------------------------------------------------------------ B3(2) geometric rules
GEOM = {  # measurement -> (direction, current threshold(s) as in findings.py)
    "costophrenic_angle_max": ("high", 95.0),
    "mediastinal_width_ratio": ("high", 30.0),
    "tracheal_deviation_abs_pct": ("high", 3.0),
    "hemidiaphragm_left_high_pct": ("high", 5.0),      # -d (left above right) > 5
    "hemidiaphragm_right_high_pct": ("high", 14.0),    # d > 14
    "lung_area_ratio_low": ("high", -0.55),            # -ratio > -0.55  <=> ratio < 0.55
    "lung_area_ratio_high": ("high", 1.3),
}


def study_geom(s: dict) -> dict:
    vals = defaultdict(list)
    for r in s["frontals"]:
        m = r.get("meas") or {}
        a = [m.get(f"costophrenic_angle_{k}") for k in ("right", "left")]
        a = [v for v in a if v is not None]
        if a:
            vals["costophrenic_angle_max"].append(max(a))
        if m.get("mediastinal_width_ratio") is not None:
            vals["mediastinal_width_ratio"].append(m["mediastinal_width_ratio"])
        if m.get("tracheal_deviation_pct") is not None:
            vals["tracheal_deviation_abs_pct"].append(abs(m["tracheal_deviation_pct"]))
        d = m.get("hemidiaphragm_height_difference_pct")
        if d is not None:
            vals["hemidiaphragm_left_high_pct"].append(-d)
            vals["hemidiaphragm_right_high_pct"].append(d)
        ar = m.get("lung_area_ratio_L_R")
        if ar is not None:
            vals["lung_area_ratio_low"].append(-ar)
            vals["lung_area_ratio_high"].append(ar)
    return {k: max(v) for k, v in vals.items()}


def cmd_geom(a) -> dict:
    st = {g: s for g, s in load_iu_complete().items() if s["frontals"]}
    normals = [s for s in st.values() if s["normal"]]
    res = {}
    print(f"[B3-geom] normais com frontal: {len(normals)} (limiar proposto = percentil 97,5 dos normais nos 4 folds de treino)")
    for k, (_, thr) in GEOM.items():
        nv = np.array([study_geom(s).get(k, np.nan) for s in normals])
        folds = np.array([s["fold"] for s in normals])
        ok = np.isfinite(nv)
        fire_now = int((nv[ok] > thr).sum())
        # CV: threshold = p97.5 of training-fold normals, firing measured on the held-out fold
        fired = 0
        for f in range(K):
            tr, te = ok & (folds != f), ok & (folds == f)
            t = np.percentile(nv[tr], 97.5)
            fired += int((nv[te] > t).sum())
        p975 = float(np.percentile(nv[ok], 97.5)) if ok.any() else float("nan")
        p95 = float(np.percentile(nv[ok], 95)) if ok.any() else float("nan")
        res[k] = {"atual": thr, "disparo_atual_normais": wl(fire_now, int(ok.sum())), "p95": p95, "p975": p975,
                  "disparo_cv_p975": wl(fired, int(ok.sum()))}
        print(f"  {k}: atual {thr} dispara em {fmt(res[k]['disparo_atual_normais'])}; p95={p95:.2f} p97,5={p975:.2f} "
              f"-> disparo CV {fmt(res[k]['disparo_cv_p975'])}")
    # hemidiaphragm elevation label
    labs = TARGETS["hemicupula"][0]
    pos = [s for s in st.values() if s["raw"] & labs]
    for k in ("hemidiaphragm_left_high_pct", "hemidiaphragm_right_high_pct"):
        thr_now, thr_new = GEOM[k][1], res[k]["p975"]
        pv = np.array([study_geom(s).get(k, np.nan) for s in pos])
        pv = pv[np.isfinite(pv)]
        res[k]["sens_label_hemicupula"] = {"atual": wl(int((pv > thr_now).sum()), len(pv)), "p975": wl(int((pv > thr_new).sum()), len(pv))}
    both = np.array([max(study_geom(s).get("hemidiaphragm_left_high_pct", -1e9) - GEOM["hemidiaphragm_left_high_pct"][1],
                         study_geom(s).get("hemidiaphragm_right_high_pct", -1e9) - GEOM["hemidiaphragm_right_high_pct"][1]) > 0 for s in pos])
    res["hemicupula_regra_atual_sens"] = wl(int(both.sum()), len(both))
    print(f"  rótulo hemicúpula elevada (n={len(pos)}): regra atual sens={fmt(res['hemicupula_regra_atual_sens'])}")
    return res


# ------------------------------------------------------------------------------------------------ B4 CTR
def cmd_ctr(a) -> dict:
    st = {g: s for g, s in load_iu_complete().items() if s["frontals"]}
    res: dict = {}
    def ctr_of(s):
        v = [r["meas"].get("cardiothoracic_ratio") for r in s["frontals"]
             if (r.get("structs") or {}).get("heart") in ("model", "cxas") and (r.get("meas") or {}).get("cardiothoracic_ratio") is not None]
        return max(v) if v else None
    labs = TARGETS["cardiomegalia"][0]
    pairs = [(bool(s["raw"] & labs), ctr_of(s), s) for s in st.values() if (s["normal"] or s["raw"] & labs)]
    pairs = [p for p in pairs if p[1] is not None]
    y = np.array([p[0] for p in pairs])
    v = np.array([p[1] for p in pairs], float)
    folds = np.array([p[2]["fold"] for p in pairs])
    au, lo, hi = auc_ci(y, v, n_boot=1000)
    res["auc"] = {"auc": au, "ci": [lo, hi], "n": len(y), "pos": int(y.sum())}
    print(f"[B4] ICT de modelo (máx. das frontais nossas) vs rótulo cardiomegalia x rx.normal: n={len(y)} pos={int(y.sum())} "
          f"AUC={au:.3f} [{lo:.3f},{hi:.3f}]")
    tab = {}
    for c in (0.45, 0.47, 0.50, 0.53, 0.55, 0.60):
        pr = v > c
        tab[str(c)] = {"sens": wl(int((y & pr).sum()), int(y.sum())), "spec": wl(int((~y & ~pr).sum()), int((~y).sum()))}
        print(f"  corte {c:.2f}: sens={fmt(tab[str(c)]['sens'])} espec={fmt(tab[str(c)]['spec'])}")
    se, sp = _sens_at_spec_cv(y, v, folds, 0.90)
    tab["espec0.90_cv"] = {"sens": se, "spec": sp}
    print(f"  corte a espec 0,90 (CV): sens={fmt(se)} espec={fmt(sp)}")
    res["cortes"] = tab
    # B4 metas: 'limítrofe ou aumentado' and 'aumentado(abnormal)'. "antes" = rule shipped until R5 (PA > 0,50
    # borderline / >= 0,55 abnormal; AP > 0,50 borderline), re-stated here ONLY as the baseline; "bandas" = production.
    def legacy(s0):
        out_ = []
        for r in s0["frontals"]:
            v_ = (r.get("meas") or {}).get("cardiothoracic_ratio")
            if v_ is None or (r.get("structs") or {}).get("heart") not in ("model", "cxas") or v_ <= 0.50:
                continue
            out_.append({"code": "rx.cardiomegaly", "severity": "abnormal" if (r["view"] == "PA" and v_ >= 0.55) else "borderline"})
        return out_

    def sim(s0):     # analyze.py patch: scapula AP heuristic off -> those images back to PA
        s1 = dict(s0)
        s1["images"] = [dict(r, view="PA") if (r["view"] == "AP" and "escápulas projetadas" in (r.get("quality") or {}).get("observações", "")) else r
                        for r in s0["images"]]
        s1["frontals"] = [r for r in s1["images"] if is_frontal(r)]
        return s1
    for name, fn in (("antes_R5", lambda s0: legacy(s0)), ("bandas_R6", study_findings_now),
                     ("antes_R5_sem_heuristica_ap", lambda s0: legacy(sim(s0))),
                     ("bandas_R6_sem_heuristica_ap", lambda s0: study_findings_now(sim(s0)))):
        fl = [fn(p[2]) for p in pairs]
        anyc = np.array([any(f["code"] in ("rx.cardiomegaly", "rx.cardiothoracic_ratio_borderline") for f in ff) for ff in fl])
        aug = np.array([any(f["code"] == "rx.cardiomegaly" and f["severity"] == "abnormal" for f in ff) for ff in fl])
        res[name] = {"limitrofe_ou_aumentado": {"sens": wl(int((y & anyc).sum()), int(y.sum())), "spec": wl(int((~y & ~anyc).sum()), int((~y).sum()))},
                     "aumentado": {"sens": wl(int((y & aug).sum()), int(y.sum())), "spec": wl(int((~y & ~aug).sum()), int((~y).sum()))}}
        r = res[name]
        print(f"  {name}: limítrofe-ou-aumentado sens={fmt(r['limitrofe_ou_aumentado']['sens'])} espec={fmt(r['limitrofe_ou_aumentado']['spec'])}"
              f" | aumentado(abnormal) sens={fmt(r['aumentado']['sens'])} espec={fmt(r['aumentado']['spec'])}")
    # AP detection on IU (all PA by acquisition protocol per manifest): fraction of normals our untagged view calls AP
    nv = [s for s in st.values() if s["normal"]]
    ap_norm = sum(1 for s in nv if any(r["view"] == "AP" for r in s["frontals"]))
    res["ap_em_normais_iu"] = wl(ap_norm, len(nv))
    ap_sc = sum(1 for s in nv if any(r["view"] == "AP" and "escápulas projetadas" in (r.get("quality") or {}).get("observações", "") for r in s["frontals"]))
    res["ap_por_escapulas_em_normais_iu"] = wl(ap_sc, len(nv))
    cm = [p for p in pairs if p[0]]
    cm_ap = sum(1 for p in cm if any(r["view"] == "AP" for r in p[2]["frontals"]))
    res["ap_em_cardiomegalia_iu"] = wl(cm_ap, len(cm))
    print(f"  incidência AP estimada (sem tag) em normais IU (manifesto: PA): {fmt(res['ap_em_normais_iu'])}; em cardiomegalia: {fmt(res['ap_em_cardiomegalia_iu'])}")
    print(f"  ... dos quais pela heurística de escápulas: {fmt(res['ap_por_escapulas_em_normais_iu'])}")
    return res


# ------------------------------------------------------------------------------------------------ weak external (EPMC)
def cmd_epmc(a) -> dict:
    """Weak external check on the Europe PMC TEST part (captions = weak labels; descriptive only, 1 run). Uses the fast
    DenseNet score table (manifest chest figures, non-lateral by manifest/caption): only the MODEL alerts are compared,
    because the full analysis cache of these figures was not built (machine time). Old vs new tuning files."""
    rows = [r for r in R2.load_rows("epmc", kind="scores") if r.get("split") == "test"]
    res: dict = {"n_figuras": len(rows), "split_pendente": any(r.get("split_pending") for r in rows)}
    lab_codes = {"effusion": ("rx.model.effusion",), "cardiomegaly": ("rx.model.cardiomegaly",),
                 "consolidation": ("rx.model.consolidation", "rx.model.pneumonia", "rx.model.lung_opacity", "rx.model.infiltration"),
                 "pneumothorax": ("rx.model.pneumothorax",), "atelectasis": ("rx.model.atelectasis",)}

    def ns(r):
        v = (r.get("gt_view") or "").upper()
        return image_ns({"view": "AP" if v == "AP" else "PA", "region": "chest", "meas": {}, "structs": {},
                         "quality": {}, "scores": r.get("scores") or {}})
    from app.rx.findings import study_findings
    print(f"[externo fraco EPMC teste{' (split pendente de registro em splits.json)' if res['split_pendente'] else ''}] "
          f"figuras de tórax não laterais={len(rows)} (só alertas do modelo)")
    for name in ("current", a.config if a.config != "current" else str(Path(a.out_dir))):
        c, t = config_paths(name)
        with config(c, t):
            fs = [[{"code": f.code, "severity": f.severity} for f in study_findings([ns(r)])] for r in rows]
        out = {}
        for lab, codes in lab_codes.items():
            pos = [i for i, r in enumerate(rows) if lab in r["labels"]]
            neg = [i for i, r in enumerate(rows) if lab not in r["labels"]]
            hit = lambda i: any(f["code"].startswith(codes) for f in fs[i] if is_alert(f))  # noqa: E731
            out[lab] = {"sens": wl(sum(hit(i) for i in pos), len(pos)), "disparo_sem_legenda": wl(sum(hit(i) for i in neg), len(neg))}
        anyal = wl(sum(1 for f in fs if any(is_alert(x) for x in f)), len(fs))
        res["antes" if name == "current" else "depois"] = {"rotulos": out, "alguma_alerta": anyal}
        print(f"  config {'atual' if name == 'current' else 'nova'}: figuras com algum alerta do modelo={fmt(anyal)}")
        for lab, d in out.items():
            print(f"    {lab}: sens={fmt(d['sens'])} | disparo em figuras sem a legenda={fmt(d['disparo_sem_legenda'])}")
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["calib", "normals", "effusion", "geom", "ctr", "epmc", "all"])
    ap.add_argument("--write", action="store_true", help="calib: write new tuning files to --out-dir")
    ap.add_argument("--out-dir", default=str(HERE.parent.parent / "data" / "bench" / "rx_round2" / "tuning_new"))
    ap.add_argument("--spec-possible", type=float, default=0.85)
    ap.add_argument("--n-boot", type=int, default=500)
    ap.add_argument("--all-pathologies", action="store_true", help="calib: also evaluate the proxy-label pathologies")
    ap.add_argument("--cv", action="store_true", help="normals: refit the calibration on 4 folds, findings on the 5th")
    ap.add_argument("--config", default="current", help="current | DIR with rx_calibration.json + rx_thresholds.json")
    ap.add_argument("--ctr", default=None, help="obsoleto (R6: bandas aprovadas são o padrão); mantido por compatibilidade")
    ap.add_argument("--json", default=None, help="write all results (may contain IU dev ids; keep out of git)")
    a = ap.parse_args(argv)
    fns = {"calib": cmd_calib, "normals": cmd_normals, "effusion": cmd_effusion, "geom": cmd_geom, "ctr": cmd_ctr, "epmc": cmd_epmc}
    res = {}
    for name in (fns if a.cmd == "all" else [a.cmd]):
        res[name] = fns[name](a)
    if a.json:
        Path(a.json).write_text(json.dumps(res, indent=1, default=lambda o: sorted(o) if isinstance(o, set) else float(o)), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
