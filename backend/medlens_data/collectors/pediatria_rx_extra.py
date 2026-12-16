"""Collector "pediatria-rx-extra": MORE paediatric (<18 y) frontal chest radiographs, sibling of pediatria_rx.py.

Sources (all open; licences recorded per item; see docs/research/rx_pediatria_validacao.md section 9):

  nih      NIH Clinical Center ChestX-ray14 (Wang et al. CVPR 2017). 112,120 frontal CXRs, 5,241 of patients aged
           1-17 y (1,600 patients; "Patient Age" in whole years). Images fetched one by one from the Hugging Face
           flat mirror iraqigold/nih-chest-xray-14-flat (box.com, the official host, is blocked here).
           Selection: every image aged 1-4 y + one image per patient aged 5-17 y + every paediatric image that has a
           NIH bounding box. Licence: NIH CC "no restrictions", citation + acknowledgement requested.
           Optional second-model masks: CheXmask 1.0.0 (PhysioNet, CC BY 4.0) HybridGNet lungs+heart for ChestX-ray8,
           filtered to the paediatric rows -> stored as SECOND-MODEL CANDIDATES (never ground truth).
  kermany  Guangzhou Women and Children's Medical Center paediatric pneumonia set (Kermany et al. Cell 2018,
           Mendeley rscbjbr9sj, CC BY 4.0): 5,856 AP CXRs of children "one to five years old" (cohort-level; NO
           per-image age). Mendeley's own file host sits behind a Cloudflare challenge; fetched from the unmodified
           HF mirror ahulikal/chest-xray-pneumonia-mirror (Kaggle paultimothymooney layout, original filenames).
           A stratified subset (by label and patient) is copied into the dataset folder; the zip stays in raw/.

Subcommands:
  nih-select      write raw/selection.csv
  nih-download    fetch selected PNGs (polite, resumable)
  nih-build       manifest for data/datasets/pediatria_rx_nih/ (+ CheXmask paediatric masks if raw csv present)
  kermany-build   unzip subset + manifest for data/datasets/pediatria_rx_kermany/
  combined        merge pediatria_rx + _nih + _kermany into data/datasets/pediatria_rx_all/manifest.jsonl
  candidates [N]  run our pipeline on a band-stratified sample of the combined set (images WITHOUT reference heart
                  masks), save candidate masks + overlays, APPEND rows to docs/research/rx_pediatria_revisao.csv
                  marked "candidato - nao e gabarito ate revisao medica". Dice only vs. real reference masks.

Patient-side convention: frontal display => patient RIGHT is image LEFT; mask keys right_*/left_* are PATIENT side.
"""
from __future__ import annotations

import csv
import io
import os
import json
import random
import re
import sys
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from PIL import Image

from medlens_data import DATA_ROOT, REPO, PoliteSession, Record, write_manifest
from medlens_data.collectors.pediatria_rx import BANDS, band_of, overlay

BACKEND = REPO / "backend"
NIH = DATA_ROOT / "pediatria_rx_nih"
KER = DATA_ROOT / "pediatria_rx_kermany"
ALL = DATA_ROOT / "pediatria_rx_all"
REVIEW_CSV = REPO / "docs" / "research" / "rx_pediatria_revisao.csv"
CANDIDATE_WARNING = "candidato - nao e gabarito ate revisao medica (mascara = SAIDA DE MODELO)"

NIH_MIRROR = "https://huggingface.co/datasets/iraqigold/nih-chest-xray-14-flat/resolve/main"
NIH_LICENSE = ("NIH Clinical Center ChestX-ray14: no restrictions on use (README_CHESTXRAY); cite Wang et al. 2017 and "
               "acknowledge the NIH Clinical Center. Fetched from HF mirror iraqigold/nih-chest-xray-14-flat.")
NIH_ATTR = ("Wang X, Peng Y, Lu L, Lu Z, Bagheri M, Summers RM. ChestX-ray8. CVPR 2017. "
            "Data: NIH Clinical Center (https://nihcc.app.box.com/v/ChestXray-NIHCC).")
CHEXMASK_ATTR = ("Gaggion N, Mosquera C, et al. CheXmask: a large-scale dataset of anatomical segmentation masks for "
                 "multi-center chest x-ray images. Sci Data 2024;11:511. PhysioNet 1.0.0, CC BY 4.0.")
KER_URL = "https://huggingface.co/datasets/ahulikal/chest-xray-pneumonia-mirror/resolve/main/chest_xray.zip"
KER_LICENSE = "CC BY 4.0 (Mendeley Data rscbjbr9sj; HF mirror ahulikal/chest-xray-pneumonia-mirror, unmodified)"
KER_ATTR = ("Kermany D, Zhang K, Goldbaum M. Labeled OCT and Chest X-Ray Images for Classification. Mendeley Data "
            "2018, doi:10.17632/rscbjbr9sj; Kermany DS et al. Cell 2018;172(5):1122-1131. Guangzhou Women and "
            "Children's Medical Center.")

# first image of each images_0kk folder OF THE HF MIRROR (checked via the tree API; 011/012 differ from the official tar split)
_NIH_FOLDERS = ["00000001_000", "00001336_000", "00003923_014", "00006585_007", "00009232_004", "00011558_008",
                "00013774_026", "00016051_010", "00018387_035", "00020945_050", "00024718_000", "00028173_003"]


def nih_folder(name: str) -> str:
    stem = name[:-4]
    k = 0
    for i, first in enumerate(_NIH_FOLDERS):
        if stem >= first:
            k = i
    return f"images_{k + 1:03d}/images/{name}"


# ------------------------------------------------------------------ NIH
def _nih_rows():
    return list(csv.DictReader((NIH / "raw" / "Data_Entry_2017.csv").open()))


def nih_select() -> list[dict]:
    rows = [r for r in _nih_rows() if int(r["Patient Age"]) < 18]
    bbox = {b["Image Index"] for b in csv.DictReader((NIH / "raw" / "BBox_List_2017.csv").open())}
    by_pt: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        by_pt[r["Patient ID"]].append(r)
    sel = {}
    for r in rows:
        if int(r["Patient Age"]) <= 4 or r["Image Index"] in bbox:
            sel[r["Image Index"]] = r
    for pt, rs in by_pt.items():
        rs.sort(key=lambda r: int(r["Follow-up #"]))
        r = rs[0]
        sel.setdefault(r["Image Index"], r)
    out = sorted(sel.values(), key=lambda r: r["Image Index"])
    with (NIH / "raw" / "selection.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0]))
        w.writeheader()
        w.writerows(out)
    return out


def nih_download(limit: int | None = None):
    sel = list(csv.DictReader((NIH / "raw" / "selection.csv").open()))
    s = PoliteSession(delay_s=1.0)
    (NIH / "images").mkdir(parents=True, exist_ok=True)
    done = 0
    for r in sel[:limit]:
        dst = NIH / "images" / r["Image Index"]
        if dst.exists() and dst.stat().st_size > 1000:
            continue
        rel = nih_folder(r["Image Index"])
        k = int(rel[7:10])
        data = None
        for kk in (k, k + 1, k - 1):  # batch boundaries of the mirror may differ by a few images
            if not 1 <= kk <= 12:
                continue
            try:
                data = s.get(f"{NIH_MIRROR}/images_{kk:03d}/images/{r['Image Index']}", binary=True, use_cache=False, timeout=120)
                break
            except RuntimeError:
                continue
        if data is None:
            print("not found in mirror:", r["Image Index"], flush=True)
            continue
        Image.open(io.BytesIO(data)).verify()
        dst.write_bytes(data)
        done += 1
        if done % 100 == 0:
            print("downloaded", done, flush=True)
    return done


def _rle_decode(rle: str, h: int, w: int) -> np.ndarray:
    runs = np.array([int(x) for x in rle.split()], dtype=np.int64)
    m = np.zeros(h * w, dtype=bool)
    for st, ln in zip(runs[::2] - 1, runs[1::2]):
        m[st:st + ln] = True
    return m.reshape(h, w)


def _chexmask_rows() -> dict[str, dict]:
    p = NIH / "raw" / "chexmask_chestxray8_pediatric.csv"
    if not p.exists():
        return {}
    csv.field_size_limit(10 ** 9)
    return {r["Image Index"]: r for r in csv.DictReader(p.open())}


def nih_build() -> list[Record]:
    sys.path.insert(0, str(BACKEND))
    cm = _chexmask_rows()
    bbox: dict[str, list[dict]] = defaultdict(list)
    for b in csv.DictReader((NIH / "raw" / "BBox_List_2017.csv").open()):
        bbox[b["Image Index"]].append({"label": b["Finding Label"], "x": float(b["Bbox [x"]), "y": float(b["y"]),
                                       "w": float(b["w"]), "h": float(b["h]"])})
    test_list = set((NIH / "raw" / "test_list.txt").read_text().split()) if (NIH / "raw" / "test_list.txt").exists() else set()
    recs = []
    side_check = Counter()
    for r in csv.DictReader((NIH / "raw" / "selection.csv").open()):
        name = r["Image Index"]
        if not (NIH / "images" / name).exists():
            continue
        rid = "NIH_" + name[:-4]
        years = int(r["Patient Age"])
        months = years * 12
        labels = ["rx.normal"] if r["Finding Labels"] == "No Finding" else \
            ["rx." + l.strip().lower().replace(" ", "_") for l in r["Finding Labels"].split("|")]
        extra = {"origin_source": "nih_chestxray14", "age_months": months, "age_years_completed": years,
                 "age_band": band_of(months), "sex": r["Patient Gender"], "patient_id": "NIH_" + r["Patient ID"],
                 "follow_up": int(r["Follow-up #"]), "nih_finding_labels": r["Finding Labels"],
                 "image_size": [int(r["OriginalImage[Width"]), int(r["Height]"])],
                 "pixel_spacing_mm": float(r["OriginalImagePixelSpacing[x"]),
                 "age_note": "NIH gives whole years; age_months = years*12 (lower bound); labels are NLP-mined (noisy)",
                 "masks": {}, "masks_are_ground_truth": False, "heart_gt": False,
                 "official_split": "test" if name in test_list else "train_val",
                 "orientation": "standard frontal display (patient right = image left); not verified per image"}
        if name in bbox:
            extra["nih_bboxes_1024"] = bbox[name]
        if name in cm:
            c = cm[name]
            h, w = int(c["Height"]), int(c["Width"])
            out = {}
            md = NIH / "chexmask" / rid
            md.mkdir(parents=True, exist_ok=True)
            masks = {k: _rle_decode(c[col], h, w) for k, col in (("lung_a", "Left Lung"), ("lung_b", "Right Lung"), ("heart", "Heart"))}
            # decide patient side by centroid: the lung whose centroid is on IMAGE LEFT is the PATIENT RIGHT lung
            ca = np.where(masks["lung_a"].any(0))[0].mean() if masks["lung_a"].any() else 0
            cb = np.where(masks["lung_b"].any(0))[0].mean() if masks["lung_b"].any() else 0
            right, left = (masks["lung_a"], masks["lung_b"]) if ca < cb else (masks["lung_b"], masks["lung_a"])
            side_check["chexmask 'Left Lung' is image-" + ("left" if ca < cb else "right")] += 1
            for k, m in (("right_lung", right), ("left_lung", left), ("heart", masks["heart"])):
                Image.fromarray((m * 255).astype(np.uint8)).save(md / f"{k}.png")
                out[k] = str((md / f"{k}.png").relative_to(NIH))
            extra["second_model_masks"] = out
            extra["second_model"] = {"name": "CheXmask HybridGNet (adult-trained; NOT ground truth)",
                                     "dice_rca_mean": float(c["Dice RCA (Mean)"]), "dice_rca_max": float(c["Dice RCA (Max)"]),
                                     "attribution": CHEXMASK_ATTR, "license": "CC BY 4.0"}
        recs.append(Record(id=rid, source="pediatria_rx_nih", modality="RX", kind="image", path=f"images/{name}",
                           url=f"{NIH_MIRROR}/{nih_folder(name)}", license=NIH_LICENSE, attribution=NIH_ATTR,
                           labels=labels, view=r["View Position"], group="NIH_" + r["Patient ID"], extra=extra))
    write_manifest("pediatria_rx_nih", recs)
    print("side check", dict(side_check))
    return recs


# ------------------------------------------------------------------ Kermany
def kermany_build(per_label: int = 400, seed: int = 7) -> list[Record]:
    """Copy a patient-stratified subset (one image per patient, up to per_label per class/split) and write manifest."""
    zf = zipfile.ZipFile(KER / "raw" / "chest_xray.zip")
    names = [n for n in zf.namelist() if n.lower().endswith((".jpeg", ".jpg", ".png")) and "__MACOSX" not in n]
    groups: dict[tuple, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    for n in names:
        parts = n.split("/")
        split, cls, fn = parts[-3], parts[-2], parts[-1]
        m = re.match(r"(person\d+)_(bacteria|virus)_\d+", fn)
        if m:
            pt, sub = m.group(1), m.group(2)
        else:  # NORMAL: IM-0115-0001.jpeg / NORMAL2-IM-1427-0001.jpeg  -> patient = IM-xxxx
            m2 = re.match(r"((?:NORMAL2-)?IM-\d+)-\d+", fn)
            pt, sub = (m2.group(1) if m2 else fn), "normal"
        groups[(split, sub)][f"{split}_{pt}"].append(n)
    rnd = random.Random(seed)
    recs = []
    (KER / "images").mkdir(parents=True, exist_ok=True)
    for (split, sub), pts in sorted(groups.items()):
        keys = sorted(pts)
        rnd.shuffle(keys)
        for pt in keys[:per_label]:
            n = sorted(pts[pt])[0]
            fn = n.split("/")[-1]
            rid = f"KER_{split}_{Path(fn).stem}"
            dst = KER / "images" / f"{rid}.jpeg"
            if not dst.exists():
                dst.write_bytes(zf.read(n))
            with Image.open(dst) as im:
                size = list(im.size)
            label = {"normal": ["rx.normal"], "bacteria": ["rx.pneumonia", "rx.pneumonia_bacterial"],
                     "virus": ["rx.pneumonia", "rx.pneumonia_viral"]}[sub]
            recs.append(Record(
                id=rid, source="pediatria_rx_kermany", modality="RX", kind="image", path=f"images/{rid}.jpeg",
                url=KER_URL + "#" + n, license=KER_LICENSE, attribution=KER_ATTR, labels=label, view="AP",
                group=f"KER_{pt}",
                extra={"origin_source": "kermany_guangzhou", "age_months": None, "age_years_completed": None,
                       "age_band": "1-5a", "age_band_basis": "cohort-level (Kermany 2018: patients one to five "
                       "years old); NO per-image age -> may include <12 mo or >=5 y",
                       "sex": None, "patient_id": f"KER_{pt}", "kermany_split": split, "zip_member": n,
                       "image_size": size, "masks": {}, "masks_are_ground_truth": False, "heart_gt": False,
                       "orientation": "AP; standard display assumed (not verified per image)"}))
    write_manifest("pediatria_rx_kermany", recs)
    return recs


# ------------------------------------------------------------------ Europe PMC infant / child chest figures
EPMC = DATA_ROOT / "pediatria_rx_epmc"
EPMC_QUERY = ('(neonate OR neonatal OR newborn OR infant OR preterm OR "month-old" OR "day-old" OR "week-old" OR '
              'toddler) AND ("chest radiograph" OR "chest x-ray" OR "chest radiography" OR "chest film") AND '
              'OPEN_ACCESS:y AND (LICENSE:"cc by" OR LICENSE:"cc0") AND PUB_TYPE:"case reports"')
_NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
        "eleven": 11, "twelve": 12, "fourteen": 14, "fifteen": 15, "eighteen": 18, "twenty": 20}


def caption_age_months(text: str):
    """(age_months or None, age_band or None, basis). Conservative: only explicit ages or neonate/newborn/preterm."""
    t = text.lower().replace("‐", "-").replace("–", "-")
    m = re.search(r"\b(\d{1,2}|" + "|".join(_NUM) + r")[- ](day|week|month|year)s?[- ]old\b", t)
    if not m:
        m = re.search(r"\baged? (\d{1,2}) (day|week|month|year)s?\b", t)
    if m:
        n = int(m.group(1)) if m.group(1).isdigit() else _NUM[m.group(1)]
        unit = m.group(2)
        mo = {"day": n / 30.4, "week": n / 4.35, "month": n, "year": n * 12}[unit]
        mo = int(mo)
        return mo, band_of(mo) if mo < 216 else "fora", f"caption '{m.group(0)}'"
    if re.search(r"\b(neonat\w*|newborn|preterm|premature infant|first (24|48) hours of life|day \d+ of life|hours? of life)\b", t):
        return 0, "0-1a", "caption says neonate/newborn/preterm (age < 1 month assumed)"
    if re.search(r"\binfant\b", t) and not re.search(r"\b(year|yr)s?\b", t):
        return None, "0-1a", "caption says 'infant' (<12 months by definition; exact age unknown)"
    return None, None, ""


def _is_chest(caption: str) -> bool:
    c = caption.lower()
    if "lateral" in c and not re.search(r"frontal|anteroposterior|posteroanterior|\bap\b|\bpa\b", c):
        return False
    if not re.search(r"chest|thora|lung|babygram|thoracoabdominal|cardiac silhouette|mediastin", c):
        return False
    return not re.search(r"\b(ct|computed tomography|mri|ultrasound|echocardiograph|angiograph|scintigra)\b", c) or \
        re.search(r"(chest )?(x-ray|radiograph)", c) is not None


def epmc_harvest(max_articles: int = 600):
    """Targeted Europe PMC case-report harvest (reuses europepmc_rx pipeline; output in pediatria_rx_epmc/)."""
    from medlens_data.collectors import europepmc_rx as E
    from medlens_data.sieve_rx import SieveStats
    out = EPMC
    out.mkdir(parents=True, exist_ok=True)
    state = out / "_articles.jsonl"
    done = set()
    if state.exists():
        done = {json.loads(l)["pmcid"] for l in state.open() if l.strip()}
    known = set()
    if (DATA_ROOT / "europepmc_rx" / "_articles.jsonl").exists():
        known = {json.loads(l)["pmcid"] for l in (DATA_ROOT / "europepmc_rx" / "_articles.jsonl").open() if l.strip()}
    hosts = E.Hosts(out / "_cache")
    stats = SieveStats()
    n = 0
    for pm in E.search_pmcids(hosts, EPMC_QUERY, page_size=200):
        if pm in done or pm in known:
            continue
        r = E.process_article(hosts, pm, out, stats)
        with state.open("a", encoding="utf-8") as f:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
        n += 1
        if n % 25 == 0:
            print("articles", n, flush=True)
        if n >= max_articles:
            break
    return n


def epmc_build() -> list[Record]:
    """Paediatric chest figures with an age statement from (a) existing europepmc_rx and (b) the targeted harvest."""
    recs = []
    seen = set()
    srcs = [(DATA_ROOT / "europepmc_rx" / "manifest.jsonl", "europepmc_rx")]
    harvested = []
    if (EPMC / "_articles.jsonl").exists():
        for l in (EPMC / "_articles.jsonl").open():
            if l.strip():
                harvested += json.loads(l)["records"]
    rows = [(json.loads(l), "europepmc_rx") for l in srcs[0][0].open()] if srcs[0][0].exists() else []
    rows += [(r, "pediatria_rx_epmc") for r in harvested]
    for r, d in rows:
        if r["id"] in seen or not (DATA_ROOT / d / r["path"]).exists():
            continue
        cap = r["caption"]
        if not _is_chest(cap):
            continue
        mo, band, basis = caption_age_months(cap)
        if band is None or band == "fora":
            mo, band, basis = caption_age_months(r["extra"].get("article_title", ""))
            basis = ("article title only (figure may be a later follow-up): " + basis) if basis else ""
            mo = None
        if band is None or band == "fora":
            continue
        seen.add(r["id"])
        rr = dict(r)
        rr["source"] = "pediatria_rx_epmc"
        rr["path"] = f"../{d}/{r['path']}" if d != "pediatria_rx_epmc" else r["path"]
        ex = dict(r["extra"])
        ex.update({"origin_source": "europepmc_figure", "age_months": mo,
                   "age_years_completed": (mo // 12) if mo is not None else None, "age_band": band,
                   "age_basis": basis, "patient_id": "EPMC_" + r["extra"].get("pmcid", r["id"]), "sex": None,
                   "masks": {}, "masks_are_ground_truth": False, "heart_gt": False,
                   "figure_caveat": "journal figure: may be cropped, annotated (arrows), multi-panel, resized; "
                                    "teaching/eval only, never training ground truth"})
        rr["extra"] = ex
        rr["caption"] = cap
        recs.append(Record(**{k: rr[k] for k in Record.__dataclass_fields__}))
    write_manifest("pediatria_rx_epmc", recs)
    print(Counter(r.extra["age_band"] for r in recs))
    return recs


# ------------------------------------------------------------------ combined
def combined() -> list[dict]:
    rows = []
    for src in ("pediatria_rx", "pediatria_rx_nih", "pediatria_rx_kermany", "pediatria_rx_epmc"):
        p = DATA_ROOT / src / "manifest.jsonl"
        if not p.exists():
            continue
        for l in p.open():
            r = json.loads(l)
            r["extra"]["dataset_dir"] = src
            r["path"] = os.path.normpath(f"../{src}/{r['path']}")
            for k in ("masks", "second_model_masks"):
                if r["extra"].get(k):
                    r["extra"][k] = {kk: f"../{src}/{v}" for kk, v in r["extra"][k].items()}
            r["source"] = "pediatria_rx_all"
            rows.append(r)
    ALL.mkdir(parents=True, exist_ok=True)
    with (ALL / "manifest.jsonl").open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    c = Counter((r["extra"]["age_band"], r["extra"]["origin_source"]) for r in rows)
    for k in sorted(c):
        print(k, c[k])
    return rows


# ------------------------------------------------------------------ candidates
def _sample(rows: list[dict], per_band, seed: int = 11) -> list[dict]:
    """Per band: images without reference heart, one per patient, mixing sources/labels; prioritise 0-1 / 1-5.
    per_band: int or dict band -> n (a smaller n gives a prefix of the larger sample: same picks)."""
    rnd = random.Random(seed)
    out = []
    for band, _, _ in BANDS:
        n_band = per_band.get(band, 0) if isinstance(per_band, dict) else per_band
        pool = [r for r in rows if r["extra"]["age_band"] == band and not r["extra"].get("heart_gt", "heart" in r["extra"].get("masks", {}))
                and r["extra"]["origin_source"] in ("nih_chestxray14", "kermany_guangzhou", "europepmc_figure")]
        by_src = defaultdict(list)
        seen = set()
        rnd.shuffle(pool)
        for r in pool:
            if r["extra"]["patient_id"] in seen:
                continue
            seen.add(r["extra"]["patient_id"])
            by_src[r["extra"]["origin_source"]].append(r)
        srcs = sorted(by_src)
        picked = []
        while len(picked) < n_band and any(by_src.values()):
            for s in srcs:
                if by_src[s] and len(picked) < n_band:
                    picked.append(by_src[s].pop())
        out += picked
    return out


CXAS_PY = Path.home() / "medlens-venvs" / "cxas" / "bin" / "python"


def _side_split(a: np.ndarray, b: np.ndarray):
    """Two lung masks of unknown side convention -> (patient_right, patient_left) by image-x centroid."""
    ca = np.where(a.any(0))[0].mean() if a.any() else 0
    cb = np.where(b.any(0))[0].mean() if b.any() else 0
    return (a, b) if ca < cb else (b, a)


def run_cxas(items: list[tuple[str, np.ndarray]], workdir: Path, batch: int = 10) -> dict[str, dict[str, np.ndarray]]:
    """CXAS (separate venv, subprocess) on already-loaded grayscale images. Returns id -> {lungs, right_lung, left_lung, heart}."""
    import subprocess
    out = {}
    if not CXAS_PY.exists():
        return out
    runner = BACKEND / "app" / "rx" / "cxas_runner.py"
    inp = workdir / "in"
    inp.mkdir(parents=True, exist_ok=True)
    for i in range(0, len(items), batch):
        chunk = items[i:i + batch]
        paths = []
        for rid, img in chunk:
            pth = inp / f"{rid}.png"
            Image.fromarray(img).save(pth)
            paths.append(str(pth))
        od = workdir / f"out{i:05d}"
        try:
            pr = subprocess.run([str(CXAS_PY), "-I", str(runner), "--out", str(od), "--device", "cpu", "--view", "frontal"] + paths,
                                capture_output=True, text=True, timeout=3600)
            js = json.loads(pr.stdout.strip().splitlines()[-1])
        except Exception as e:  # CXAS is optional
            print("cxas failed", type(e).__name__, e, flush=True)
            continue
        if not js.get("ok"):
            print("cxas error", js.get("error"), flush=True)
            continue
        for (rid, img), res in zip(chunk, js["results"]):
            ms = {k: np.array(Image.open(v)) > 127 for k, v in res["masks"].items() if k in ("heart", "left_lung", "right_lung")}
            if {"heart", "left_lung", "right_lung"} <= set(ms):
                r_, l_ = _side_split(ms["right_lung"], ms["left_lung"])
                out[rid] = {"right_lung": r_, "left_lung": l_, "lungs": r_ | l_, "heart": ms["heart"],
                            "cxas_label_side_consistent": bool(r_ is ms["right_lung"])}
        print("cxas", min(i + batch, len(items)), "/", len(items), flush=True)
    return out


def _save_masks(d: Path, masks: dict, prefix: str = ""):
    d.mkdir(parents=True, exist_ok=True)
    for k in ("lungs", "left_lung", "right_lung", "heart"):
        if k in masks:
            Image.fromarray((masks[k] * 255).astype(np.uint8)).save(d / f"{prefix}{k}.png")


def _load_masks(d: Path, prefix: str = "") -> dict:
    return {k: np.array(Image.open(d / f"{prefix}{k}.png")) > 127 for k in ("lungs", "left_lung", "right_lung", "heart")
            if (d / f"{prefix}{k}.png").exists()}


def candidates(per_band: int = 30, use_cxas: bool = True) -> dict:
    """Resumable: phase 1 app pipeline (per image, cached in candidates/<id>/ + _cand/<id>.json), phase 2 CXAS
    (0-1 and 1-5 y only; cached as candidates/<id>/cxas_*.png), phase 3 overlays + review rows."""
    sys.path.insert(0, str(BACKEND))
    from bench.rx_bench import _fake_ds, ctr_from_masks, decode_struct_mask, dice_iou, load_gray, load_mask
    rows = [json.loads(l) for l in (ALL / "manifest.jsonl").open()]
    sample = _sample(rows, per_band)
    cdir = lambda r: DATA_ROOT / r["extra"]["dataset_dir"] / "candidates" / r["id"]
    (ALL / "_cand").mkdir(parents=True, exist_ok=True)
    (ALL / "sample.json").write_text(json.dumps([r["id"] for r in sample]))
    analyze_image = None
    for i, r in enumerate(sample):
        jp = ALL / "_cand" / f"{r['id']}.json"
        if jp.exists():
            continue
        if analyze_image is None:
            from app.rx import analyze_image
        img = load_gray(ALL / r["path"], 1024)
        view = r["view"] if r["view"] in ("PA", "AP") else "AP"
        a = analyze_image(img, r["id"], _fake_ds(view), use_model=True)
        pred = {}
        for st in a.structures:
            m = decode_struct_mask(st, img.shape)
            if m is not None and st.key in ("left_lung", "right_lung", "heart"):
                pred[st.key] = m
        if "left_lung" in pred or "right_lung" in pred:
            pred["lungs"] = pred.get("left_lung", np.zeros(img.shape, bool)) | pred.get("right_lung", np.zeros(img.shape, bool))
        _save_masks(cdir(r), pred)
        jp.write_text(json.dumps({"seg_quality": a.quality.get("segmentação", ""), "shape": list(img.shape)}))
        print("pipeline", i + 1, "/", len(sample), r["id"], flush=True)
    if os.environ.get("MEDLENS_PED_PHASE1_ONLY"):
        return {}
    if use_cxas:
        bands = os.environ.get("MEDLENS_PED_CXAS_BANDS", "0-1a,1-5a").split(",")
        todo = [r for r in sample if r["extra"]["age_band"] in bands and not (cdir(r) / "cxas_heart.png").exists()]
        for j in range(0, len(todo), 8):
            chunk = todo[j:j + 8]
            cx = run_cxas([(r["id"], load_gray(ALL / r["path"], 1024)) for r in chunk], ALL / "_cxas_tmp" / f"b{j:04d}", batch=8)
            for r in chunk:
                if r["id"] in cx:
                    _save_masks(cdir(r), cx[r["id"]], "cxas_")
    existing = set()
    if REVIEW_CSV.exists():
        existing = {l.split(";")[0].lstrip("\ufeff") for l in REVIEW_CSV.open(encoding="utf-8-sig")}
    results, out_rows = {}, []
    for r in sample:
        ex = r["extra"]
        img = load_gray(ALL / r["path"], 1024)
        shape = img.shape
        meta = json.loads((ALL / "_cand" / f"{r['id']}.json").read_text())
        pred = _load_masks(cdir(r))
        c = _load_masks(cdir(r), "cxas_")
        sm = {k: load_mask(ALL / p, shape) for k, p in ex.get("second_model_masks", {}).items()}
        if sm:
            sm["lungs"] = sm["left_lung"] | sm["right_lung"]
        res = {"origin": ex["origin_source"], "age_band": ex["age_band"], "age_months": ex["age_months"], "view": r["view"],
               "seg_quality": meta["seg_quality"], "ctr_candidate": ctr_from_masks(pred.get("heart"), pred.get("lungs"))}
        if sm:
            res["ctr_chexmask"] = ctr_from_masks(sm["heart"], sm["lungs"])
            res["chexmask_rca_mean"] = ex["second_model"]["dice_rca_mean"]
            res["agree_chexmask"] = {k: dice_iou(pred[k], sm[k])[0] for k in ("lungs", "heart") if k in pred}
        if c:
            res["ctr_cxas"] = ctr_from_masks(c.get("heart"), c.get("lungs"))
            res["agree_cxas"] = {k: dice_iou(pred[k], c[k])[0] for k in ("lungs", "heart") if k in pred and k in c}
        layers = {}
        if sm:
            layers["CheXmask coracao (magenta)"] = (sm["heart"], (255, 0, 255))
        if c:
            layers["CXAS coracao (azul)"] = (c["heart"], (0, 128, 255))
            layers["CXAS pulmoes (verde)"] = (c["lungs"], (0, 255, 0))
        if "heart" in pred:
            layers["coracao CANDIDATO app (vermelho)"] = (pred["heart"], (255, 0, 0))
        if "lungs" in pred:
            layers["pulmoes CANDIDATOS app (amarelo)"] = (pred["lungs"], (255, 220, 0))
        ov_rel = f"data/datasets/{ex['dataset_dir']}/overlays/{r['id']}.png"
        age_txt = f"{ex['age_months']}m" if ex["age_months"] is not None else "idade?"
        overlay(img, layers, f"{r['id']} {age_txt} {r['view']} [{ex['age_band']}] CANDIDATO - nao e gabarito", REPO / ov_rel)
        res["overlay"] = ov_rel
        results[r["id"]] = res
        if r["id"] in existing:
            continue
        notes = [f"incidencia {r['view'] or 'n/d'}", "segmentacao app: " + meta["seg_quality"]]
        if ex.get("age_basis"):
            notes.append("idade: " + ex["age_basis"])
        if res.get("agree_cxas"):
            notes.append("concordancia app x CXAS (Dice; NAO e acuracia): " + ", ".join(f"{k} {v:.2f}" for k, v in res["agree_cxas"].items())
                         + (f"; ICT CXAS {res['ctr_cxas']:.3f}" if res.get("ctr_cxas") else ""))
        if res.get("agree_chexmask"):
            notes.append("app x CheXmask: " + ", ".join(f"{k} {v:.2f}" for k, v in res["agree_chexmask"].items())
                         + (f"; ICT CheXmask {res['ctr_chexmask']:.3f}" if res.get("ctr_chexmask") else "")
                         + f"; RCA CheXmask {res['chexmask_rca_mean']:.2f}")
        if ex["origin_source"] == "europepmc_figure":
            notes.append("figura de artigo (pode ter setas/recorte)")
        if ex["origin_source"] == "kermany_guangzhou":
            notes.append("idade so da coorte (1-5 a)")
        out_rows.append({
            "id": r["id"], "fonte": ex["origin_source"], "idade_meses": ex["age_months"] if ex["age_months"] is not None else "",
            "faixa_etaria": ex["age_band"], "sexo": ex.get("sex") or "", "paciente": ex["patient_id"], "split_proposto": "dev",
            "overlay": ov_rel,
            "mascaras_coracao": "SOMENTE candidatas de modelo (app" + (" + CXAS" if c else "") + (" + CheXmask" if sm else "") + ")",
            "dice_pulmoes_vs_referencia": "", "dice_coracao_vs_referencia": "",
            "ctr_candidato": round(res["ctr_candidate"], 3) if res["ctr_candidate"] else "", "ctr_referencia": "",
            "decisao_medico (aceitar / corrigir / rejeitar)": "", "ctr_corrigido_pelo_medico": "",
            "problema_observado (timo/rotacao/inspiracao/outro)": "", "observacoes": "; ".join(notes),
            "aviso": CANDIDATE_WARNING})
    (ALL / "candidates_results.json").write_text(json.dumps(results, indent=1))
    if out_rows:
        new = not REVIEW_CSV.exists()
        with REVIEW_CSV.open("a", newline="", encoding="utf-8-sig" if new else "utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(out_rows[0]), delimiter=";")
            if new:
                w.writeheader()
            w.writerows(out_rows)
    print("appended", len(out_rows), Counter(r["faixa_etaria"] for r in out_rows))
    return results


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "nih-select":
        print(len(nih_select()), "selected")
    elif cmd == "nih-download":
        print(nih_download(int(sys.argv[2]) if len(sys.argv) > 2 else None), "downloaded")
    elif cmd == "nih-build":
        print(len(nih_build()), "records")
    elif cmd == "kermany-build":
        print(len(kermany_build(int(sys.argv[2]) if len(sys.argv) > 2 else 400)), "records")
    elif cmd == "epmc-harvest":
        print(epmc_harvest(int(sys.argv[2]) if len(sys.argv) > 2 else 600), "articles")
    elif cmd == "epmc-build":
        print(len(epmc_build()), "records")
    elif cmd == "combined":
        print(len(combined()), "records")
    elif cmd == "candidates":
        arg = sys.argv[2] if len(sys.argv) > 2 else "30"
        pb = dict(zip([b for b, _, _ in BANDS], map(int, arg.split(",")))) if "," in arg else int(arg)
        print(len(candidates(pb, "--no-cxas" not in sys.argv)), "analysed")
    else:
        print(__doc__)
