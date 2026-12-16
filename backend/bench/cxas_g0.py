"""G0 (lote G, plano R6): CXAS como professor? Overlays lado a lado (caminho atual x CXAS) em radiografias IU locais.

Uso (a partir de backend/; CXAS no venv proprio, ver app/rx/cxas_runner.py; IU nunca sai desta maquina):
    python -m bench.cxas_g0 pick     --out DIR            # sorteia 20 frontais + 20 perfis pela vista PREVISTA (seed 0)
    python -m bench.cxas_g0 overlay  --out DIR            # le DIR/cx_lat, DIR/cx_fro (saida do runner) + gera folhas PNG
    python -m bench.cxas_g0 sanity   --out DIR            # sanidade anatomica automatica (coracao/coluna/traqueia...)
So gera arquivos em DIR (scratch). Nada e versionado.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

DATASETS = Path(os.environ.get("MEDLENS_DATASETS", Path(__file__).resolve().parents[2] / "data" / "datasets"))
COLORS = {"heart": (239, 68, 68), "spine": (234, 179, 8), "sternum": (255, 255, 255), "trachea": (34, 197, 94),
          "aorta": (249, 115, 22), "left_lung": (6, 182, 212), "right_lung": (59, 130, 246),
          "left_hemidiaphragm": (45, 212, 191), "right_hemidiaphragm": (20, 184, 166), "diaphragm": (20, 184, 166),
          "lung_field": (59, 130, 246), "left_clavicle": (244, 114, 182), "right_clavicle": (251, 113, 133)}
SHOW_FRONTAL = ["heart", "spine", "trachea", "aorta", "left_lung", "right_lung", "left_hemidiaphragm",
                "right_hemidiaphragm", "left_clavicle", "right_clavicle"]
SHOW_LATERAL = ["heart", "spine", "sternum", "trachea", "aorta", "left_lung", "right_lung", "left_hemidiaphragm",
                "right_hemidiaphragm"]


def pick(out: Path, n: int = 20, seed: int = 0) -> dict:
    from app.rx import seg_heuristic as H, view as V
    from app.rx._common import autocrop, to_work
    rows = [json.loads(line) for line in open(DATASETS / "iu_xray" / "manifest.jsonl")]
    random.Random(seed).shuffle(rows)
    res = {"frontal": [], "lateral": []}
    for r in rows:
        if all(len(v) >= n for v in res.values()):
            break
        img = np.asarray(Image.open(DATASETS / "iu_xray" / r["path"]).convert("L"))
        imgc, _ = autocrop(img)
        work, _ = to_work(imgc)
        info = V.detect_view_region(H.smooth(work), None, work=work, use_model=True)
        key = {"chest_frontal": "frontal", "chest_lateral": "lateral"}.get(info.get("kind"))
        if key and len(res[key]) < n:
            res[key].append({"id": r["id"], "path": str(DATASETS / "iu_xray" / r["path"]),
                             "meta_view": r.get("view"), "pred": info.get("kind")})
    out.mkdir(parents=True, exist_ok=True)
    (out / "picked.json").write_text(json.dumps(res, indent=1))
    for k, v in res.items():
        (out / f"{k}.txt").write_text("\n".join(x["path"] for x in v))
    return res


def _outline(rgb: np.ndarray, m: np.ndarray, color, thick: int = 2) -> None:
    from scipy import ndimage as ndi
    if m is None or not m.any():
        return
    edge = m & ~ndi.binary_erosion(m, iterations=thick)
    rgb[edge] = color


def _panel(img: np.ndarray, masks: dict, keys: list[str], h: int, title: str) -> Image.Image:
    base = np.stack([img] * 3, -1).astype(np.uint8)
    for k in keys:
        m = masks.get(k)
        if m is not None:
            if m.shape != img.shape:
                m = np.asarray(Image.fromarray(m.astype(np.uint8) * 255).resize((img.shape[1], img.shape[0]))) > 127
            _outline(base, m, COLORS.get(k, (255, 0, 255)), thick=max(2, img.shape[0] // 300))
    im = Image.fromarray(base)
    w = int(im.width * h / im.height)
    im = im.resize((w, h), Image.BILINEAR)
    ImageDraw.Draw(im).rectangle([0, 0, w, 14], fill=(0, 0, 0))
    ImageDraw.Draw(im).text((3, 1), title, fill=(255, 255, 255))
    return im


def current_masks(path: str, view: str) -> dict:
    """Caminho atual do app (analyze_image com modelo, sem CXAS)."""
    from app.rx import analyze_image
    from bench.rx_bench import decode_struct_mask
    os.environ.pop("MEDLENS_RX_CXAS", None)
    img = np.asarray(Image.open(path).convert("L"))
    a = analyze_image(img, Path(path).stem, None, use_model=True)
    out = {}
    for st in a.structures:
        m = decode_struct_mask(st, img.shape)
        if m is not None:
            out[st.key] = m
    return out


def overlay(out: Path, per_sheet: int = 4, h: int = 360) -> list[Path]:
    picked = json.loads((out / "picked.json").read_text())
    for v in picked.values():
        for it in v:
            if not Path(it["path"]).is_absolute():
                it["path"] = str(DATASETS / "iu_xray" / it["path"])
    sheets = []
    for view, d in (("lateral", "cx_lat"), ("frontal", "cx_fro")):
        res = json.loads((out / ("lat.json" if view == "lateral" else "fro.json")).read_text())
        assert res.get("ok"), res
        rows = []
        for item, r in zip(picked[view], res["results"]):
            img = np.asarray(Image.open(item["path"]).convert("L"))
            cx = {k: np.asarray(Image.open(p).convert("L")) > 127 for k, p in r["masks"].items()}
            try:
                cur = current_masks(item["path"], view)
            except Exception as e:  # pragma: no cover
                print("current failed", item["id"], e)
                cur = {}
            keys = SHOW_LATERAL if view == "lateral" else SHOW_FRONTAL
            p0 = _panel(img, {}, [], h, f"{item['id']} ({view}) t={r['t']:.1f}s")
            p1 = _panel(img, cur, keys, h, "caminho atual")
            p2 = _panel(img, cx, keys, h, "CXAS")
            rows.append((p0, p1, p2))
        for s in range(0, len(rows), per_sheet):
            chunk = rows[s:s + per_sheet]
            W = max(sum(p.width for p in r) for r in chunk)
            sheet = Image.new("RGB", (W, h * len(chunk)))
            for i, r in enumerate(chunk):
                x = 0
                for p in r:
                    sheet.paste(p, (x, i * h))
                    x += p.width
            fp = out / f"sheet_{view}_{s // per_sheet + 1}.png"
            sheet.save(fp)
            sheets.append(fp)
    return sheets


def sanity(out: Path) -> dict:
    """Sanidade anatomica automatica sobre as mascaras CXAS (lateral: posterior = lado da coluna)."""
    picked = json.loads((out / "picked.json").read_text())
    rep = {}
    for view, jf in (("lateral", "lat.json"), ("frontal", "fro.json")):
        res = json.loads((out / jf).read_text())
        for item, r in zip(picked[view], res["results"]):
            M = {k: np.asarray(Image.open(p).convert("L")) > 127 for k, p in r["masks"].items()}
            H, W = next(iter(M.values())).shape
            area = H * W

            def cen(k):
                m = M.get(k)
                if m is None or not m.any():
                    return None
                ys, xs = np.nonzero(m)
                return float(ys.mean()) / H, float(xs.mean()) / W

            c = {k: cen(k) for k in ("heart", "spine", "sternum", "trachea", "aorta")}
            f = {k: (float(M[k].sum()) / area if k in M else 0.0) for k in
                 ("heart", "spine", "sternum", "trachea", "aorta", "left_lung", "right_lung")}
            chk = {}
            chk["heart_area"] = 0.02 < f["heart"] < 0.35
            chk["spine_area"] = 0.01 < f["spine"] < 0.25
            if c["heart"] and c["spine"]:
                if view == "lateral":
                    chk["spine_posterior_to_heart"] = abs(c["spine"][1] - c["heart"][1]) > 0.08
                    if c["sternum"]:
                        chk["sternum_anterior_to_heart"] = (c["sternum"][1] - c["heart"][1]) * (c["heart"][1] - c["spine"][1]) > 0
                else:
                    chk["spine_midline_heart_lower"] = 0.3 < c["spine"][1] < 0.7 and c["heart"][0] > 0.35
            if c["trachea"] and c["heart"]:
                chk["trachea_above_heart"] = c["trachea"][0] < c["heart"][0]
            if view == "frontal":
                chk["two_lungs"] = f["left_lung"] > 0.02 and f["right_lung"] > 0.02
                chk["lungs_lateral_to_spine"] = bool(c["spine"] and (cen("left_lung") and cen("right_lung")) and
                                                     cen("right_lung")[1] < c["spine"][1] < cen("left_lung")[1]
                                                     or c["spine"] and cen("left_lung") and cen("right_lung") and
                                                     cen("left_lung")[1] < c["spine"][1] < cen("right_lung")[1])
            rep[item["id"]] = {"view": view, "t": r["t"], "areas": {k: round(v, 3) for k, v in f.items()}, "checks": chk}
    (out / "sanity.json").write_text(json.dumps(rep, indent=1))
    return rep


if __name__ == "__main__":  # pragma: no cover
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=["pick", "overlay", "sanity"])
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    o = Path(a.out)
    if a.stage == "pick":
        print({k: len(v) for k, v in pick(o).items()})
    elif a.stage == "overlay":
        print("\n".join(map(str, overlay(o))))
    else:
        rep = sanity(o)
        for k, v in rep.items():
            print(k, v["view"], v["checks"])
