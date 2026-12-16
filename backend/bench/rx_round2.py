"""RX round-6 feature cache (lote B0): untagged `analyze_image` with models, per image, for offline rule design.

    python -m bench.rx_round2 extract --source iu --workers 2 [--limit N]
    python -m bench.rx_round2 extract --source epmc --workers 2 [--epmc-scope chest-test|chest|all]
    python -m bench.rx_round2 counts --source iu

Data discipline (bench/splits.json is FROZEN and authoritative; this module never defines its own split):
  * IU X-ray is DEV ONLY (TorchXRayVision 'all' was trained on OpenI = IU -> leakage). There is no "IU test". Honest
    estimates inside IU = cross-validation BY STUDY: fold = sha1(study group) % 5 (`cv_fold`). Report as
    "IU dev, validação cruzada por estudo" with the optimism caveat.
  * Europe PMC (`europepmc_rx`): split via `bench.splits.split_of` once registered in splits.json (orchestrator patch
    docs/planning/patches/B_splits_europepmc.patch: patient_hash over ^(PMC\\d+), 70% dev). Until then the same
    function `bench.splits.hash_bucket` is applied with the proposed config and rows carry `split_pending=True`.
    Weak labels (captions): only ever a descriptive external check, never used to fit anything.
The cache stores, per image, the untagged output (view/region/measurements/scores/quality/findings) plus the
working-resolution masks and image (`load_npz`) so rules can be redesigned offline without re-running the networks.
Data stays in data/bench/rx_round2 (git-ignored).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import sys
import time
import traceback
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Optional

import numpy as np

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from bench import splits as SPLITS  # noqa: E402
from bench.rx_bench import _init_worker, cache_dir, caption_hints, caption_labels, data_root, load_gray, text_labels  # noqa: E402

WORK = 384          # cached mask/image resolution (longest side)
N_FOLDS = 5
IU_TARGET_LABELS = ("rx.pleural_effusion", "rx.costophrenic_blunting", "rx.pneumothorax", "rx.consolidation",
                    "rx.hemidiaphragm_elevation", "rx.cardiomegaly", "rx.atelectasis", "rx.pulmonary_congestion")
N_NORMAL = 600
N_OTHER = 300
# proposed registration (pending orchestrator patch); used only while europepmc_rx is absent from splits.json
EPMC_PROPOSED = {"method": "patient_hash", "patient_key_regex": r"^(PMC\d+)", "dev_pct": 70}


def cv_fold(group: str, k: int = N_FOLDS) -> int:
    """Cross-validation fold of an IU study (all images of a study share it). Not a dev/test split."""
    return int(hashlib.sha1(group.encode()).hexdigest(), 16) % k


def split_for(src: str, rid: str) -> tuple[str, bool]:
    """(split, pending) from the frozen splits.json; europepmc_rx falls back to the proposed config until registered."""
    if src in SPLITS.load_splits()["sources"]:
        return SPLITS.split_of(src, rid), False
    if src == "europepmc_rx":
        import re
        m = re.match(EPMC_PROPOSED["patient_key_regex"], rid)
        key = m.group(1) if m else rid
        return ("dev" if SPLITS.hash_bucket(key) < EPMC_PROPOSED["dev_pct"] else "test"), True
    raise KeyError(f"{src} not registered in bench/splits.json")


def r2_dir() -> Path:
    p = cache_dir().parent / "rx_round2"
    (p / "npz").mkdir(parents=True, exist_ok=True)
    return p


def _decode(st, shape):
    import base64
    import io
    from PIL import Image
    if not st.mask_png_b64:
        return None
    m = np.array(Image.open(io.BytesIO(base64.b64decode(st.mask_png_b64))).convert("L")) > 0
    return m if m.shape == shape else None


def _small(a: np.ndarray, shape) -> np.ndarray:
    from skimage.transform import resize
    if a.dtype == bool:
        return resize(a.astype(np.uint8), shape, order=0, preserve_range=True, anti_aliasing=False) > 0
    return (resize(a.astype(np.float32) / 255.0, shape, order=1, anti_aliasing=True) * 255).astype(np.uint8)


def run_extract(task: dict) -> dict:
    out = {k: task[k] for k in ("key", "source", "id", "group", "split", "split_pending", "fold", "labels",
                                "raw_labels", "gt_view", "hints")}
    try:
        import base64
        import io
        from PIL import Image
        from app.rx import analyze_image, study_findings
        img = load_gray(Path(task["root"]) / task["path"], 1024)
        t0 = time.perf_counter()
        a = analyze_image(img, task["id"], None, use_model=True)       # untagged: what a PNG/JPG upload gets
        out["t"] = round(time.perf_counter() - t0, 2)
        out.update(view=a.view.value, region=a.region.value, scores=a.model_scores, quality=a.quality,
                   out_of_scope=bool(getattr(a, "out_of_scope", False)),
                   region_uncertain=bool(getattr(a, "region_uncertain", False)),
                   meas={m.key: m.value for m in a.measurements},
                   structs={s.key: s.origin for s in a.structures},
                   findings=[{"code": f.code, "severity": f.severity} for f in study_findings([a])])
        shape = (a.height, a.width)
        f = max(shape) / WORK
        small = (max(1, round(shape[0] / f)), max(1, round(shape[1] / f))) if f > 1 else shape
        arrs = {}
        for s in a.structures:
            m = _decode(s, shape)
            if m is not None:
                arrs["m_" + s.key] = np.packbits(_small(m, small))
        rendered = np.array(Image.open(io.BytesIO(base64.b64decode(a.image_png_b64))).convert("L"))
        arrs["img"] = _small(rendered, small)
        arrs["shape"] = np.array(small)
        np.savez_compressed(Path(task["npz"]), **arrs)
        out["ok"] = True
    except Exception as e:
        out.update(ok=False, error=f"{type(e).__name__}: {e}", tb=traceback.format_exc(limit=3))
    return out


def run_scores(task: dict) -> dict:
    """Fast DenseNet-only pass (no PSPNet): same preprocessing as analyze_image (u8, burned-text scrub, polarity without
    the PSP arbitration, autocrop, to_work) then seg_model.pathology_scores. Used to get the full-N score table for the
    alert calibration while the slow cache fills; `check-scores` verifies it against the full analysis rows."""
    out = {k: task[k] for k in ("key", "source", "id", "group", "split", "split_pending", "fold", "labels",
                                "raw_labels", "gt_view")}
    try:
        from app.dicom.burned_text import scrub as scrub_burned_text, scrub_enabled
        from app.rx import seg_model
        from app.rx._common import autocrop, polarity_margin, to_work
        from app.rx.analyze import _as_u8
        img = _as_u8(load_gray(Path(task["root"]) / task["path"], 1024))
        if scrub_enabled():
            img, _ = scrub_burned_text(img, None)
        m = polarity_margin(img)
        out["polarity_margin"] = round(float(m), 4)
        if m > 0.12:
            img = (255 - img).astype(np.uint8)
        imgc, _ = autocrop(img)
        work, _ = to_work(imgc)
        out["scores"] = seg_model.pathology_scores(work, True)
        out["ok"] = bool(out["scores"])
    except Exception as e:
        out.update(ok=False, error=f"{type(e).__name__}: {e}")
    return out


def load_npz(row: dict) -> dict:
    """-> {'img': uint8 HxW, 'shape': (H, W), <structure key>: bool HxW}"""
    z = np.load(r2_dir() / "npz" / f"{row['source']}__{row['id']}.npz")
    h, w = (int(x) for x in z["shape"])
    out = {"img": z["img"], "shape": (h, w)}
    for k in z.files:
        if k.startswith("m_"):
            out[k[2:]] = np.unpackbits(z[k])[:h * w].reshape(h, w).astype(bool)
    return out


def _iu_sample(gl: list, seed: int) -> list:
    """Enriched fixed IU sample (sens/spec are prevalence-free): every study with a target label, then N_NORMAL
    rx.normal studies and N_OTHER other-abnormal studies, in the fixed shuffled order."""
    def raw(rs):
        return {l for r in rs for l in (r.labels or [])}
    pos = [g for g in gl if raw(g[1]) & set(IU_TARGET_LABELS)]
    nor = [g for g in gl if "rx.normal" in raw(g[1]) and not raw(g[1]) & set(IU_TARGET_LABELS)][:N_NORMAL]
    oth = [g for g in gl if raw(g[1]) and not raw(g[1]) & (set(IU_TARGET_LABELS) | {"rx.normal"})][:N_OTHER]
    out = pos + nor + oth
    random.Random(seed + 1).shuffle(out)
    return out


def build_extract_tasks(source: str, limit: Optional[int], seed: int = 0, epmc_scope: str = "chest-test") -> list[dict]:
    from medlens_data import read_manifest
    src = {"iu": "iu_xray", "epmc": "europepmc_rx"}[source]
    root = data_root() / src
    recs = [r for r in read_manifest(src) if (root / r.path).exists()]
    groups: dict[str, list] = defaultdict(list)
    for r in recs:
        if source == "epmc" and (r.quality or {}).get("duplicate_of"):
            continue
        groups[r.group or r.id].append(r)
    gl = sorted(groups.items())
    random.Random(seed).shuffle(gl)
    if source == "iu":
        gl = _iu_sample(gl, seed)
    else:
        def reg(rs):
            return (rs[0].extra or {}).get("region")
        if epmc_scope == "all":
            pass
        else:
            gl = [g for g in gl if reg(g[1]) == "chest"]
            if epmc_scope == "chest-test":
                gl = [g for g in gl if split_for(src, g[0])[0] == "test"]
    if limit:
        gl = gl[:limit]
    tasks = []
    for g, rs in gl:
        labs: set[str] = set()
        for r in rs:
            labs |= text_labels(r)
            if source == "epmc":
                labs |= caption_labels(r.caption or "")
        rawl = sorted({l for r in rs for l in (r.labels or [])})
        for r in rs:
            sp, pending = split_for(src, r.id)
            tasks.append({"key": f"{src}:{r.id}", "source": src, "id": r.id, "group": g, "split": sp,
                          "split_pending": pending, "fold": cv_fold(g) if source == "iu" else None,
                          "root": str(root), "path": r.path, "labels": sorted(labs), "raw_labels": rawl,
                          "gt_view": r.view,
                          "hints": ({**caption_hints(r.caption or "", r.view), "manifest_region": (r.extra or {}).get("region")}
                                    if source == "epmc" else None),
                          "npz": str(r2_dir() / "npz" / f"{src}__{r.id}.npz")})
    return tasks


def _frontal_first(tasks: list[dict]) -> list[dict]:
    """Stable execution-order tiers (the sample itself is unchanged): (0) non-lateral images of rx.normal studies and of
    effusion/costophrenic/cardiomegaly studies, (1) non-lateral images of other target studies, (2) other non-lateral images,
    (3) laterals (classified by us anyway; the alert/rule work needs frontals). Study order inside a tier is the fixed
    shuffled order. Lets B2/B3 start on a complete-by-tier subset on a shared, slow machine."""
    eff = {"rx.pleural_effusion", "rx.costophrenic_blunting", "rx.cardiomegaly"}

    def tier(t):
        if (t["gt_view"] or "").upper() == "LATERAL":
            return 3
        raw = set(t["raw_labels"])
        if "rx.normal" in raw or raw & eff:
            return 0
        return 1 if raw & set(IU_TARGET_LABELS) else 2
    return sorted(tasks, key=tier)


def load_rows(source: str, ok_only: bool = True, kind: str = "") -> list[dict]:
    src = {"iu": "iu_xray", "epmc": "europepmc_rx"}[source]
    out = {}
    pat = f"scores_{src}*.jsonl" if kind == "scores" else f"{src}*.jsonl"
    for p in sorted(r2_dir().glob(pat)):
        for line in p.open(encoding="utf-8"):
            try:
                d = json.loads(line)
            except Exception:
                continue
            if d.get("ok") or not ok_only:
                if d.get("ok") or d["key"] not in out:
                    out[d["key"]] = d
    return list(out.values())


def cmd_extract(args) -> int:
    scores = args.cmd == "scores"
    tasks = _frontal_first(build_extract_tasks(args.source, args.limit, epmc_scope=args.epmc_scope))
    if scores:
        tasks = [t for t in tasks if (t["gt_view"] or "").upper() != "LATERAL"]
    src = tasks[0]["source"] if tasks else ""
    done = {r["key"] for r in load_rows(args.source, ok_only=False, kind="scores" if scores else "")}
    todo = [t for t in tasks if t["key"] not in done]
    print(f"[{args.cmd} {args.source}] {len(tasks)} images, {len(todo)} new", flush=True)
    if not todo:
        return 0
    outp = r2_dir() / f"{'scores_' if scores else ''}{src}.{os.getpid()}.jsonl"
    t0 = time.time()
    with outp.open("a", encoding="utf-8") as f, ProcessPoolExecutor(args.workers, initializer=_init_worker) as ex:
        # the pool's work queue is FIFO: frontal-first submission order is (roughly) the completion order
        futs = [ex.submit(run_scores if scores else run_extract, t) for t in todo]
        for n, fu in enumerate(as_completed(futs), 1):
            f.write(json.dumps(fu.result(), ensure_ascii=False, default=float) + "\n")
            f.flush()
            if n % 25 == 0:
                print(f"  {n}/{len(todo)} {time.time() - t0:.0f}s", flush=True)
    return 0


def cmd_counts(args) -> int:
    tasks = build_extract_tasks(args.source, args.limit, epmc_scope=args.epmc_scope)
    rows = {r["key"]: r for r in load_rows(args.source, ok_only=False)}
    studies = defaultdict(list)
    for t in tasks:
        studies[t["group"]].append(t)
    lab = Counter()
    for g, ts in studies.items():
        for l in set(ts[0]["raw_labels"]):
            lab[l] += 1
    ok = sum(1 for t in tasks if rows.get(t["key"], {}).get("ok"))
    err = sum(1 for t in tasks if t["key"] in rows and not rows[t["key"]].get("ok"))
    print(f"{args.source}: {len(studies)} studies / {len(tasks)} images; cached ok={ok} error={err} "
          f"missing={len(tasks) - ok - err} (ok {100 * ok / max(1, len(tasks)):.1f}%)")
    for l, n in lab.most_common():
        print(f"  {l}: {n} studies")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, fn in (("extract", cmd_extract), ("scores", cmd_extract), ("counts", cmd_counts)):
        e = sub.add_parser(name)
        e.add_argument("--source", choices=["iu", "epmc"], required=True)
        e.add_argument("--workers", type=int, default=2, help="shared machine: keep <= 2")
        e.add_argument("--limit", type=int, default=None, help="max studies/articles")
        e.add_argument("--epmc-scope", choices=["chest-test", "chest", "all"], default="chest-test")
        e.set_defaults(fn=fn)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
