"""Round-2 RX tuning harness: feature cache + dev/test evaluation with a split fixed BEFORE tuning.

    python -m bench.rx_round2 extract --source iu --workers 4 [--limit N]
    python -m bench.rx_round2 extract --source epmc --workers 4

Split (documented in docs/benchmarks/rx_round2_log.md, never changed after tuning started):
  * IU: study id (Record.group)  -> sha1 % 10 < 7 = dev, else test
  * Europe PMC: article (Record.group = PMCID) -> same rule (external weak check; never used for tuning thresholds)
The cache stores, per image, the untagged `analyze_image` output (view/region/measurements/scores) plus the
working-resolution masks and image, so rules can be redesigned offline without re-running the networks.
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
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Optional

import numpy as np

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from bench.rx_bench import _init_worker, cache_dir, caption_hints, caption_labels, data_root, load_gray, text_labels  # noqa: E402

WORK = 384          # cached mask/image resolution (longest side)
IU_TARGET_LABELS = ("rx.pleural_effusion", "rx.costophrenic_blunting", "rx.pneumothorax", "rx.consolidation",
                    "rx.hemidiaphragm_elevation", "rx.cardiomegaly", "rx.atelectasis", "rx.pulmonary_congestion")


def split_of(group: str) -> str:
    return "dev" if int(hashlib.sha1(group.encode()).hexdigest(), 16) % 10 < 7 else "test"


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
    out = {k: task[k] for k in ("key", "source", "id", "group", "split", "labels", "raw_labels", "gt_view", "hints")}
    try:
        import base64
        import io
        from PIL import Image
        from app.rx import analyze_image, study_findings
        img = load_gray(Path(task["root"]) / task["path"], 1024)
        t0 = time.perf_counter()
        a = analyze_image(img, task["id"], None, use_model=True)
        out["t"] = round(time.perf_counter() - t0, 2)
        out.update(view=a.view.value, region=a.region.value, scores=a.model_scores, quality=a.quality,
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


def load_npz(row: dict) -> dict:
    """-> {'img': uint8 HxW, 'shape': (H, W), <structure key>: bool HxW}"""
    z = np.load(r2_dir() / "npz" / f"{row['source']}__{row['id']}.npz")
    h, w = (int(x) for x in z["shape"])
    out = {"img": z["img"], "shape": (h, w)}
    for k in z.files:
        if k.startswith("m_"):
            out[k[2:]] = np.unpackbits(z[k])[:h * w].reshape(h, w).astype(bool)
    return out


def build_extract_tasks(source: str, limit: Optional[int], seed: int = 0) -> list[dict]:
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
        # enriched sample (sens/spec are prevalence-free): every study with a target label, then 600 normal
        # studies and 300 other-abnormal studies, in the fixed shuffled order
        def raw(rs):
            return {l for r in rs for l in (r.labels or [])}
        pos = [g for g in gl if raw(g[1]) & set(IU_TARGET_LABELS)]
        nor = [g for g in gl if "rx.normal" in raw(g[1])][:600]
        oth = [g for g in gl if raw(g[1]) and not raw(g[1]) & (set(IU_TARGET_LABELS) | {"rx.normal"})][:300]
        gl = pos + nor + oth
        random.Random(seed + 1).shuffle(gl)
    else:
        # all non-chest figures (region accuracy) + 700 chest figures (weak external check of the alerts)
        def reg(rs):
            return (rs[0].extra or {}).get("region")
        non = [g for g in gl if reg(g[1]) not in ("chest", None)]
        che = [g for g in gl if reg(g[1]) == "chest"][:700]
        gl = non + che
        random.Random(seed + 1).shuffle(gl)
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
            tasks.append({"key": f"{src}:{r.id}", "source": src, "id": r.id, "group": g, "split": split_of(g),
                          "root": str(root), "path": r.path, "labels": sorted(labs), "raw_labels": rawl,
                          "gt_view": r.view,
                          "hints": ({**caption_hints(r.caption or "", r.view), "manifest_region": (r.extra or {}).get("region")}
                                    if source == "epmc" else None),
                          "npz": str(r2_dir() / "npz" / f"{src}__{r.id}.npz")})
    return tasks


def load_rows(source: str) -> list[dict]:
    src = {"iu": "iu_xray", "epmc": "europepmc_rx"}[source]
    out = {}
    for p in sorted(r2_dir().glob(f"{src}*.jsonl")):
        for line in p.open(encoding="utf-8"):
            try:
                d = json.loads(line)
            except Exception:
                continue
            if d.get("ok"):
                out[d["key"]] = d
    return list(out.values())


def cmd_extract(args) -> int:
    tasks = build_extract_tasks(args.source, args.limit)
    src = tasks[0]["source"] if tasks else ""
    done = {r["key"] for r in load_rows(args.source)}
    todo = [t for t in tasks if t["key"] not in done]
    print(f"[extract {args.source}] {len(tasks)} images, {len(todo)} new", flush=True)
    outp = r2_dir() / f"{src}.{os.getpid()}.jsonl"
    t0 = time.time()
    with outp.open("a", encoding="utf-8") as f, ProcessPoolExecutor(args.workers, initializer=_init_worker) as ex:
        futs = [ex.submit(run_extract, t) for t in todo]
        for n, fu in enumerate(as_completed(futs), 1):
            f.write(json.dumps(fu.result(), ensure_ascii=False) + "\n")
            f.flush()
            if n % 25 == 0:
                print(f"  {n}/{len(todo)} {time.time() - t0:.0f}s", flush=True)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("extract")
    e.add_argument("--source", choices=["iu", "epmc"], required=True)
    e.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2)))
    e.add_argument("--limit", type=int, default=None, help="max studies/articles")
    e.set_defaults(fn=cmd_extract)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
