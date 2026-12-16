"""Collector "pediatria-rx": paediatric (<18 y) frontal chest radiographs for VALIDATING our segmentation / CTR.

No open paediatric chest-radiograph set with heart masks was reachable (see docs/research/rx_pediatria_validacao.md).
What exists, and is built here from sources ALREADY on disk (data/datasets/montgomery, .../shenzhen):

  Montgomery County CXR set : paediatric subset (age < 18 y, ages from the NLM readings), lung masks (NLM) and
                              HEART masks (Brioso et al., Zenodo 8108809, CC BY 4.0)  -> real reference masks.
  Shenzhen No.3 Hospital set: paediatric subset (age from NLM clinical readings, months/years), lung masks only
                              (Stirenko 2018, CC BY-NC-SA). Heart: NONE -> CANDIDATE masks from our model, for review.

Subcommands:
  build      copy images/masks into data/datasets/pediatria_rx/, write manifest.jsonl (Record lines)
  candidates run our pipeline (torchxrayvision PSPNet via app.rx.analyze_image) on every image, save candidate
             masks + overlays + results.json + docs/research/rx_pediatria_revisao.csv (review sheet)

Candidate masks are MODEL OUTPUT. They are never ground truth until a physician marks them accepted/corrected.
Patient-side convention: standard frontal display => patient RIGHT is image LEFT; keys right_*/left_* are PATIENT side.
"""
from __future__ import annotations

import csv
import glob
import json
import re
import shutil
import sys
import zipfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from medlens_data import DATA_ROOT, REPO, Record, write_manifest

SRC = "pediatria_rx"
OUT = DATA_ROOT / SRC
BACKEND = REPO / "backend"
BANDS = [("0-1a", 0, 12), ("1-5a", 12, 60), ("5-12a", 60, 144), ("12-18a", 144, 216)]


def band_of(months: int) -> str:
    for name, lo, hi in BANDS:
        if lo <= months < hi:
            return name
    return "fora"


# ------------------------------------------------------------------ age parsing
def _montgomery_age(caption: str):
    m = re.search(r"Age:\s*(\d+)\s*Y", caption)
    s = re.search(r"Sex:\s*(\w)", caption)
    return (int(m.group(1)) * 12 if m else None), (s.group(1) if s else None)


def _shenzhen_readings() -> dict[str, str]:
    rd: dict[str, str] = {}
    for z in glob.glob(str(DATA_ROOT / "shenzhen" / "raw" / "*reading*.zip")):
        zf = zipfile.ZipFile(z)
        for n in zf.namelist():
            if n.endswith(".txt") and "CHN" in n:
                rd[n.split("/")[-1][:-4]] = zf.read(n).decode("utf8", "replace")
    return rd


def _shenzhen_age(text: str):
    """'male 3yrs' / 'female 1 yrs' / 'male 16mo' / 'male35yrs' -> (months, sex). Whole years only => months = years*12."""
    m = re.search(r"(male|female|femal)\W*(\d+)\s*(yrs|yr|years|year|months|month|mo|days|day|d)?", text, re.I)
    if not m:
        return None, None
    n = int(m.group(2))
    unit = (m.group(3) or "yrs").lower()
    months = n if unit.startswith("mo") or unit.startswith("month") else (0 if unit.startswith("d") else n * 12)
    return months, ("M" if m.group(1).lower() == "male" else "F")


# ------------------------------------------------------------------ build
def _copy(src: Path, dst: Path):
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dst)


def _shenzhen_views() -> dict[str, str]:
    """Incidence read by eye from the burned-in 'ap'/'pa' marker (weak labels, backend/proto/ped_view_weak_labels.json).
    Unlisted Shenzhen images have no marker -> 'unknown'. Montgomery always carries 'PA ERECT'."""
    p = REPO / "backend" / "proto" / "ped_view_weak_labels.json"
    if not p.exists():
        return {}
    wl = json.loads(p.read_text())
    return {**{i: "AP" for i in wl.get("AP", [])}, **{i: "PA" for i in wl.get("PA_shenzhen", [])}}


def build() -> list[Record]:
    sys.path.insert(0, str(BACKEND))
    from bench.splits import split_of
    recs: list[Record] = []
    (OUT / "images").mkdir(parents=True, exist_ok=True)
    # --- Montgomery
    mont = [json.loads(l) for l in (DATA_ROOT / "montgomery" / "manifest.jsonl").open()]
    for r in mont:
        months, sex = _montgomery_age(r["caption"])
        if months is None or months >= 216:
            continue
        rid = r["id"]
        masks = {}
        for k, p in r["extra"]["masks"].items():
            if k in ("left_lung", "right_lung", "heart"):
                dst = OUT / "masks" / rid / f"{k}.png"
                _copy(DATA_ROOT / "montgomery" / p, dst)
                masks[k] = str(dst.relative_to(OUT))
        _copy(DATA_ROOT / "montgomery" / r["path"], OUT / "images" / f"{rid}.png")
        recs.append(Record(
            id=rid, source=SRC, modality="RX", kind="image", path=f"images/{rid}.png", url=r["url"],
            license=r["license"], attribution=r["attribution"], caption="", labels=r["labels"], view="PA",
            group=rid,
            extra={"origin_source": "montgomery", "age_months": months, "age_years_completed": months // 12,
                   "age_band": band_of(months), "sex": sex,
                   "masks": masks, "mask_origin": "reference: lungs NLM manual; heart Brioso 2023 (Zenodo 8108809)",
                   "masks_are_ground_truth": True, "orientation": r["extra"]["orientation"],
                   "image_size": r["extra"]["image_size"], "pixel_spacing_mm": r["extra"].get("pixel_spacing_mm"),
                   "age_note": "NLM gives whole years; age_months = years*12 (lower bound)"}))
    # --- Shenzhen
    rd = _shenzhen_readings()
    views = _shenzhen_views()
    for l in (DATA_ROOT / "shenzhen" / "manifest.jsonl").open():
        r = json.loads(l)
        months, sex = _shenzhen_age(rd.get(r["id"], ""))
        if months is None or months >= 216:
            continue
        rid = r["id"]
        masks = {}
        p = r["extra"]["masks"].get("lungs")
        if p:
            dst = OUT / "masks" / rid / "lungs.png"
            _copy(DATA_ROOT / "shenzhen" / p, dst)
            masks["lungs"] = str(dst.relative_to(OUT))
        _copy(DATA_ROOT / "shenzhen" / r["path"], OUT / "images" / f"{rid}.png")
        recs.append(Record(
            id=rid, source=SRC, modality="RX", kind="image", path=f"images/{rid}.png", url=r["url"],
            license=r["license"], attribution=r["attribution"], caption="", labels=r["labels"], view=views.get(r["id"], "unknown"),
            group=rid,
            extra={"origin_source": "shenzhen", "age_months": months, "age_years_completed": months // 12,
                   "age_band": band_of(months), "sex": sex, "reading": rd.get(r["id"], "").strip()[:160],
                   "masks": masks, "mask_origin": "reference: lungs Stirenko 2018 (union only; patient side NOT reliable)",
                   "masks_are_ground_truth": True, "heart_gt": False,
                   "orientation": r["extra"]["orientation"], "image_size": r["extra"]["image_size"],
                   "age_note": "NLM reading gives whole years (or months); age_months=years*12 (lower bound)"}))
    # --- patient group + proposed split (conservative: test only if every origin id of the patient is test)
    # Montgomery 0264/0313/0316: all M, 15-16 y, TB follow-up with the same LUL lesion -> treated as ONE patient.
    same = {"MCUCXR_0313_1": "MCUCXR_0264", "MCUCXR_0316_1": "MCUCXR_0264"}
    for rec in recs:
        key = same.get(rec.id) or re.match(r"^(MCUCXR_\d{4}|CHNCXR_\d{4})", rec.id).group(1)
        rec.extra["patient_id"] = key
    by_pt: dict[str, list[Record]] = {}
    for rec in recs:
        by_pt.setdefault(rec.extra["patient_id"], []).append(rec)
    for pt, rs in by_pt.items():
        sp = {split_of(r.extra["origin_source"], r.id) for r in rs}
        for r in rs:
            r.extra["origin_split"] = split_of(r.extra["origin_source"], r.id)
            r.extra["split_proposed"] = "test" if sp == {"test"} else "dev"
            r.group = pt
    write_manifest(SRC, recs)
    return recs


# ------------------------------------------------------------------ candidates / evaluation
def _load_img(path: Path, max_side=1024) -> np.ndarray:
    sys.path.insert(0, str(BACKEND))
    from bench.rx_bench import load_gray
    return load_gray(path, max_side)


def _load_mask(path: Path, shape):
    from bench.rx_bench import load_mask
    return load_mask(path, shape)


def _contour(m: np.ndarray):
    from scipy import ndimage as ndi
    return m & ~ndi.binary_erosion(m, iterations=2)


def overlay(img: np.ndarray, layers: dict[str, tuple[np.ndarray, tuple[int, int, int]]], title: str, out: Path):
    rgb = np.stack([img] * 3, -1).copy()
    for _, (m, col) in layers.items():
        c = _contour(m)
        rgb[c] = col
    im = Image.fromarray(rgb)
    s = 768 / max(im.size)
    if s < 1:
        im = im.resize((round(im.size[0] * s), round(im.size[1] * s)), Image.LANCZOS)
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, im.size[0], 16], fill=(0, 0, 0))
    d.text((3, 2), title, fill=(255, 255, 255))
    d.text((6, im.size[1] // 2), "D(pac.)", fill=(255, 255, 0))          # patient right = image left
    d.text((im.size[0] - 44, im.size[1] // 2), "E(pac.)", fill=(255, 255, 0))
    leg = " | ".join(f"{k}" for k in layers)
    d.rectangle([0, im.size[1] - 14, im.size[0], im.size[1]], fill=(0, 0, 0))
    d.text((3, im.size[1] - 12), leg, fill=(255, 255, 255))
    out.parent.mkdir(parents=True, exist_ok=True)
    im.save(out)


def candidates() -> dict:
    sys.path.insert(0, str(BACKEND))
    from app.rx import analyze_image
    from bench.rx_bench import (_fake_ds, _meas, ctr_from_masks, decode_struct_mask, dice_iou)
    recs = [json.loads(l) for l in (OUT / "manifest.jsonl").open()]
    results = {}
    rows = []
    for r in recs:
        ex = r["extra"]
        img = _load_img(OUT / r["path"])
        shape = img.shape
        gts = {k: _load_mask(OUT / p, shape) for k, p in ex["masks"].items()}
        if "lungs" not in gts and "left_lung" in gts:
            gts["lungs"] = gts["left_lung"] | gts["right_lung"]
        a = analyze_image(img, r["id"], _fake_ds("PA"), use_model=True)
        pred = {}
        for st in a.structures:
            m = decode_struct_mask(st, shape)
            if m is not None:
                pred[st.key] = m
        if "left_lung" in pred or "right_lung" in pred:
            pred["lungs"] = pred.get("left_lung", np.zeros(shape, bool)) | pred.get("right_lung", np.zeros(shape, bool))
        res = {"age_months": ex["age_months"], "age_band": ex["age_band"], "split": ex["split_proposed"],
               "origin": ex["origin_source"], "patient": ex["patient_id"], "dice": {}, "ctr_model": _meas(a, "cardiothoracic_ratio"),
               "ctr_from_pred_masks": ctr_from_masks(pred.get("heart"), pred.get("lungs")),
               "ctr_gt": ctr_from_masks(gts.get("heart"), gts.get("lungs")), "seg_origin": sorted({s.origin for s in a.structures}),
               "quality": a.quality.get("segmentação", "")}
        for k in ("lungs", "left_lung", "right_lung", "heart"):
            if k in gts:
                res["dice"][k] = dice_iou(pred[k], gts[k])[0] if k in pred else 0.0
        if "heart" in pred and "lungs" in pred:
            # heart candidate centroid side (patient left = image right in a normal frontal film)
            xs = np.where(pred["heart"].any(0))[0]
            lx = np.where(pred["lungs"].any(0))[0]
            res["heart_centroid_rel"] = round(float((np.mean(xs) - lx.min()) / max(1, lx.max() - lx.min())), 3)
        results[r["id"]] = res
        # outputs: candidate masks + overlay
        cd = OUT / "candidates" / r["id"]
        cd.mkdir(parents=True, exist_ok=True)
        for k, m in pred.items():
            if k in ("lungs", "left_lung", "right_lung", "heart"):
                Image.fromarray((m * 255).astype(np.uint8)).save(cd / f"{k}.png")
        layers = {}
        if "lungs" in gts:
            layers["pulmoes de referencia (verde)"] = (gts["lungs"], (0, 255, 0))
        if "heart" in gts:
            layers["coracao de referencia (azul)"] = (gts["heart"], (0, 128, 255))
        if "heart" in pred:
            layers["coracao CANDIDATO do modelo (vermelho)"] = (pred["heart"], (255, 0, 0))
        if "lungs" in pred:
            layers["pulmoes CANDIDATOS (amarelo)"] = (pred["lungs"], (255, 220, 0))
        ov = f"overlays/{r['id']}.png"
        overlay(img, layers, f"{r['id']} {ex['age_months']//12}a {ex['sex']} [{ex['age_band']}] NAO e padrao-ouro ate revisao", OUT / ov)
        heart_gt = "heart" in gts
        rows.append({
            "id": r["id"], "fonte": ex["origin_source"], "idade_meses": ex["age_months"], "faixa_etaria": ex["age_band"],
            "sexo": ex["sex"], "paciente": ex["patient_id"], "split_proposto": ex["split_proposed"], "overlay": f"data/datasets/{SRC}/{ov}",
            "mascaras_coracao": "referencia (Brioso 2023) + candidata do modelo" if heart_gt else "SOMENTE candidata do modelo (nao e padrao-ouro)",
            "dice_pulmoes_vs_referencia": round(res["dice"].get("lungs", float("nan")), 3),
            "dice_coracao_vs_referencia": round(res["dice"]["heart"], 3) if heart_gt else "",
            "ctr_candidato": round(res["ctr_from_pred_masks"], 3) if res["ctr_from_pred_masks"] else "",
            "ctr_referencia": round(res["ctr_gt"], 3) if res["ctr_gt"] else "",
            "decisao_medico (aceitar / corrigir / rejeitar)": "", "ctr_corrigido_pelo_medico": "",
            "problema_observado (timo/rotacao/inspiracao/outro)": "", "observacoes": "",
            "aviso": "mascara candidata = SAIDA DE MODELO; nao e verdade-terreno ate revisada"})
    json.dump(results, (OUT / "results.json").open("w"), indent=1)
    p = REPO / "docs" / "research" / "rx_pediatria_revisao.csv"
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), delimiter=";")
        w.writeheader()
        w.writerows(rows)
    return results


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "build"
    if cmd == "build":
        rs = build()
        print(len(rs), "records")
    elif cmd == "candidates":
        r = candidates()
        print(len(r), "analysed")
