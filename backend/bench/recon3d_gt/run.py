"""C4: bancada de verdade 3D sintética do recon3d.

Para cada TC (TotalSegmentator v2, CC BY 4.0; ver fetch.py), um caso por vez:
  1. DRR PA + perfil por projeção paralela (drr.py) e máscaras 2D ideais (projeção dos rótulos 3D);
  2. condições de entrada:
       ideal        - máscaras ideais em todas as estruturas, nas duas incidências (pulmões D/E separados no perfil);
       ideal_real   - ideais, mas o perfil como um leitor veria: pulmões fundidos em `lung_field`, sem costelas;
       pipeline_pa  - PA do pipeline real + perfil ideal_real (isola o erro da PA do erro do perfil);
       pipeline     - nosso pipeline 2D real (app.rx.analyze_image) sobre os DRR, com DICOM sintético
                      (ViewPosition PA/LL, BodyPartExamined CHEST, PixelSpacing = voxel/UPSAMPLE);
  3. métodos: hull (app.recon3d.reconstruct, sem a flag) e template (proto_adapter.reconstruct_template);
  4. malhas -> voxels (1,5 mm) -> translação rígida única por caso (centróide da união dos pulmões) ->
     Dice/IoU, HD95, MSD (mm) e erro de volume contra os rótulos 3D da TC (recortados às linhas da imagem).
     Também Dice "só forma" (cada estrutura transladada ao próprio centróide da verdade).

    MEDLENS_RX_THREADS=2 OMP_NUM_THREADS=2 python -m bench.recon3d_gt.run            # todos os casos baixados
    python -m bench.recon3d_gt.run --cases s0029 --save-vol                           # guarda volumes p/ figuras

Saída: data/bench/recon3d_gt/results.jsonl (uma linha por caso x condição x método; retomável).
Ressalva: sintético (DRR de TC, adultos), não RX clínico; aproximação, nunca TC.
"""
from __future__ import annotations

import argparse
import base64
import gc
import io
import json
import math
import os
import time
from pathlib import Path

import numpy as np
from PIL import Image

from bench.recon3d_gt.drr import EVAL_KEYS, Case, load_case
from bench.recon3d_gt.metrics import all_metrics, overlap, shift_to_centroid

DATA = Path(__file__).resolve().parents[3] / "data" / "bench" / "recon3d_gt"
CONDITIONS = ("ideal", "ideal_real", "pipeline_pa", "pipeline")
METHODS = ("hull", "template")
LUNGS = ("right_lung", "left_lung")


# ------------------------------------------------------------------ entradas
def _enc(m: np.ndarray) -> str:
    b = io.BytesIO()
    Image.fromarray(m if m.dtype == np.uint8 else (m.astype(np.uint8) * 255)).save(b, "PNG")
    return base64.b64encode(b.getvalue()).decode()


def _struct(key: str, m: np.ndarray):
    from app.rx._common import PALETTE
    from app.schemas import Structure
    lab, cat, color = PALETTE.get(key, (key, "other", "#9ca3af"))
    return Structure(key=key, label=lab, category=cat, color=color, mask_png_b64=_enc(m), origin="model")


def _analysis(iid: str, view, img: np.ndarray, structs: list, px_mm: float):
    from app.schemas import BodyRegion, RXImageAnalysis
    h, w = img.shape
    return RXImageAnalysis(instance_id=iid, view=view, region=BodyRegion.CHEST, width=w, height=h,
                           pixel_spacing_mm=[px_mm, px_mm], structures=structs, image_png_b64=_enc(img))


def ideal_inputs(case: Case, realistic: bool = False):
    from app.schemas import RXView
    fs, ls = [], []
    lat_lung = None
    for k in EVAL_KEYS:
        f, l = case.masks2d(k)
        if f.any():
            fs.append(_struct(k, f))
        if not l.any():
            continue
        if realistic and k in LUNGS:
            lat_lung = l if lat_lung is None else (lat_lung | l)
        elif realistic and k.startswith("ribs"):
            continue
        else:
            ls.append(_struct(k, l))
    if lat_lung is not None:
        ls.append(_struct("lung_field", lat_lung))
    return (_analysis(f"{case.cid}_pa", RXView.PA, case.drr_pa, fs, case.px_mm),
            _analysis(f"{case.cid}_lat", RXView.LATERAL, case.drr_lat, ls, case.px_mm))


def _fake_ds(img: np.ndarray, view: str, px_mm: float):
    from pydicom.dataset import Dataset
    ds = Dataset()
    ds.Modality = "DX"
    ds.ViewPosition = view
    ds.BodyPartExamined = "CHEST"
    ds.PhotometricInterpretation = "MONOCHROME2"
    ds.Rows, ds.Columns = int(img.shape[0]), int(img.shape[1])
    ds.PixelSpacing = [px_mm, px_mm]
    ds.PatientOrientation = ["L", "F"] if view == "PA" else ["P", "F"]
    ds.BurnedInAnnotation = "NO"
    return ds


def pipeline_inputs(case: Case, cache: Path):
    from app.rx import analyze_image
    from app.schemas import RXImageAnalysis, RXView
    out, timing = [], {}
    for view, tag, img in (("pa", "PA", case.drr_pa), ("lat", "LL", case.drr_lat)):
        p = cache / f"{case.cid}_{view}.json"
        if p.exists():
            a = RXImageAnalysis.model_validate_json(p.read_text())
        else:
            t = time.time()
            a = analyze_image(img, f"{case.cid}_{view}", _fake_ds(img, tag, case.px_mm),
                              declared_view=RXView.PA if view == "pa" else RXView.LATERAL)
            timing[view] = round(time.time() - t, 1)
            if not a.pixel_spacing_mm:
                a.pixel_spacing_mm = [case.px_mm * img.shape[0] / a.height, case.px_mm * img.shape[1] / a.width]
            p.write_text(a.model_dump_json())
        out.append(a)
    return out[0], out[1], timing


# ------------------------------------------------------------------ reconstrução -> voxels
def run_method(method: str, F, L):
    from app.recon3d import reconstruct
    from app.recon3d.proto_adapter import reconstruct_template
    os.environ.pop("MEDLENS_RECON3D_TEMPLATE", None)
    # "hull" = visual hull puro (o app agora troca a aorta pelo template por padrão: MEDLENS_RECON3D_HYBRID);
    # "hybrid_app" = reconstruct() do app com o híbrido padrão (aorta)
    os.environ["MEDLENS_RECON3D_HYBRID"] = "aorta" if method == "hybrid_app" else "off"
    t = time.time()
    glb, meshes, _ = (reconstruct_template if method == "template" else reconstruct)(F, L)
    return glb, {m.key: m.volume_ml for m in meshes}, time.time() - t


def glb_voxels(glb: bytes, vox: float) -> dict[str, np.ndarray]:
    """Pontos (centros de voxel cheios, mm) por estrutura, no referencial V (s, l, p) do caso, ainda sem translação.
    Malhas do recon3d: x = esquerda do paciente (coluna da PA), y = cranial, z = anterior."""
    import trimesh
    sc = trimesh.load(io.BytesIO(glb), file_type="glb", force="scene")
    out = {}
    for node in sc.graph.nodes_geometry:
        T, gname = sc.graph[node]
        m = sc.geometry[gname].copy()
        m.apply_transform(T)
        try:
            pts = m.voxelized(pitch=vox).fill().points
        except Exception:
            continue
        if len(pts):
            out[node] = np.column_stack([-pts[:, 1], pts[:, 0], -pts[:, 2]])
    return out


def rasterize(points: dict[str, np.ndarray], shift_mm: np.ndarray, shape, vox: float, pad: int) -> dict[str, np.ndarray]:
    out = {}
    for k, p in points.items():
        idx = np.floor((p + shift_mm) / vox).astype(int) + pad
        ok = np.all((idx >= 0) & (idx < np.array(shape)), axis=1)
        m = np.zeros(shape, bool)
        m[tuple(idx[ok].T)] = True
        out[k] = m
    return out


def evaluate(case: Case, glb: bytes, vols_ml: dict, save: Path | None = None) -> dict:
    vox, pad = case.vox, 30
    pts = glb_voxels(glb, vox)
    shape = tuple(np.array(case.labels.shape) + 2 * pad)
    gt = {k: np.pad(case.gt(k), pad) for k in EVAL_KEYS}
    # translação rígida única: centróide da união dos pulmões (ou de todas as estruturas comuns)
    ref = [k for k in LUNGS if k in pts] or [k for k in EVAL_KEYS if k in pts]
    if not ref:
        return {k: {"present": False} for k in EVAL_KEYS}
    pc = np.concatenate([pts[k] for k in ref]).mean(0)
    g = np.argwhere(np.any([gt[k] for k in ref], axis=0))
    gc_mm = (g.mean(0) - pad + 0.5) * vox
    pred = rasterize(pts, gc_mm - pc, shape, vox, pad)
    res = {}
    for k in EVAL_KEYS:
        gv = float(gt[k].sum() * vox ** 3 / 1000)
        if k not in pred or not pred[k].any():
            res[k] = {"present": False, "vol_gt_ml": round(gv, 1)}
            continue
        r = all_metrics(pred[k], gt[k], vox)
        r["dice_shape"] = overlap(shift_to_centroid(pred[k], gt[k]), gt[k])["dice"]
        r["present"] = True
        r["vol_gt_ml"] = round(gv, 1)
        r["vol_pred_ml"] = vols_ml.get(k)
        r["vol_err_pct"] = (100.0 * (vols_ml[k] - gv) / gv) if vols_ml.get(k) is not None and gv > 0 else math.nan
        res[k] = {a: (round(b, 4) if isinstance(b, float) else b) for a, b in r.items()}
    if save is not None:
        np.savez_compressed(save, **{k: v[pad:-pad, pad:-pad, pad:-pad] for k, v in pred.items() if k in EVAL_KEYS})
    return res


# ------------------------------------------------------------------ laço principal
def run_case(cid: str, out_f, done: set, save_vol: bool):
    case = load_case(str(DATA / f"{cid}_ct.nii.gz"), str(DATA / f"{cid}_mask.nii.gz"), cid)
    (DATA / "drr").mkdir(exist_ok=True)
    Image.fromarray(case.drr_pa).save(DATA / "drr" / f"{cid}_pa.png")
    Image.fromarray(case.drr_lat).save(DATA / "drr" / f"{cid}_lat.png")
    cache = DATA / "pipeline"
    cache.mkdir(exist_ok=True)
    for cond in CONDITIONS:
        if all((cid, cond, m) in done for m in METHODS):
            continue
        timing = {}
        if cond == "pipeline":
            F, L, timing = pipeline_inputs(case, cache)
        elif cond == "pipeline_pa":
            F, _, timing = pipeline_inputs(case, cache)
            _, L = ideal_inputs(case, realistic=True)
        else:
            F, L = ideal_inputs(case, realistic=(cond == "ideal_real"))
        inputs = {"pa": sorted(s.key for s in F.structures if s.mask_png_b64),
                  "lat": sorted(s.key for s in L.structures if s.mask_png_b64)}
        for meth in METHODS:
            if (cid, cond, meth) in done:
                continue
            rec = {"case": cid, "condition": cond, "method": meth, "inputs": inputs, "pipeline_s": timing,
                   "view_pa": getattr(F.view, "value", str(F.view)), "view_lat": getattr(L.view, "value", str(L.view))}
            try:
                glb, vols, dt = run_method(meth, F, L)
                rec["ok"], rec["recon_s"] = True, round(dt, 2)
                save = (DATA / "vol" / f"{cid}_{cond}_{meth}.npz") if save_vol else None
                if save is not None:
                    save.parent.mkdir(exist_ok=True)
                rec["metrics"] = evaluate(case, glb, vols, save)
            except Exception as e:   # falha do método = estrutura ausente; registrada
                rec["ok"], rec["error"] = False, f"{type(e).__name__}: {str(e)[:200]}"
            out_f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            out_f.flush()
            print(cid, cond, meth, "ok" if rec["ok"] else rec["error"],
                  {k: v.get("dice") for k, v in rec.get("metrics", {}).items()}, flush=True)
            gc.collect()
    if save_vol:
        (DATA / "vol").mkdir(exist_ok=True)
        np.savez_compressed(DATA / "vol" / f"{cid}_gt.npz", **{k: case.gt(k) for k in EVAL_KEYS})
    del case
    gc.collect()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", nargs="*")
    ap.add_argument("--save-vol", action="store_true")
    ap.add_argument("--out", default=str(DATA / "results.jsonl"))
    args = ap.parse_args()
    sel = json.loads((DATA / "selection.json").read_text())
    cases = args.cases or sorted(k for k, v in sel.items() if v["status"] == "ok")
    out = Path(args.out)
    done = set()
    if out.exists():
        for line in out.read_text().splitlines():
            r = json.loads(line)
            done.add((r["case"], r["condition"], r["method"]))
    with out.open("a") as f:
        for cid in cases:
            run_case(cid, f, done, args.save_vol)


if __name__ == "__main__":
    main()
