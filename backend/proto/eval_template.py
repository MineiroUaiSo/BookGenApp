"""Avaliação do protótipo de template vs recon3d atual no PAX-Ray++ (sintético, CC BY-NC: só avaliação local).

  python -m proto.eval_template A  <N>   # A: Dice de silhueta PA/perfil (malha reprojetada) proto vs recon3d
  python -m proto.eval_template B  <N>   # B: prior de profundidade AP a partir da PA só (teste fora da amostra)
Rodar a partir de backend/.
"""
from __future__ import annotations

import base64
import io
import json
import sys
import time

import numpy as np
import trimesh
from PIL import Image, ImageDraw
from scipy import ndimage as ndi

from app.recon3d import reconstruct
from app.recon3d.proto_template import COLORS, Template, fit, predict_depth_from_pa, to_glb, to_meshes, _intervals
from app.schemas import BodyRegion, RXImageAnalysis, RXView, Structure
from proto.pax_pairs import dice, load_masks, orient_lateral, pairs

CAT = {"left_lung": "lung", "right_lung": "lung", "heart": "heart_vessels", "aorta": "heart_vessels",
       "trachea": "airway", "spine": "bone", "sternum": "bone"}
KEYS = list(CAT)
F_ = 2


def _enc(m):
    b = io.BytesIO()
    Image.fromarray((m * 255).astype(np.uint8)).save(b, "PNG")
    return base64.b64encode(b.getvalue()).decode()


def _ana(M, view, sp):
    h, w = next(iter(M.values())).shape
    st = [Structure(key=k, label=k, category=CAT[k], color="#aaaaaa", mask_png_b64=_enc(M[k])) for k in M if k in CAT]
    return RXImageAnalysis(instance_id=view.value, view=view, region=list(BodyRegion)[0], image_png_b64=_enc(np.zeros((h, w))),
                           width=w, height=h, pixel_spacing_mm=sp, structures=st)


def raster(mesh, cols, rows, shape):
    im = Image.new("1", (shape[1], shape[0]), 0)
    d = ImageDraw.Draw(im)
    c, r = cols[mesh.faces], rows[mesh.faces]
    for i in range(len(mesh.faces)):
        d.polygon([(c[i, j], r[i, j]) for j in range(3)], fill=1)
    m = np.asarray(im, bool)
    return ndi.binary_fill_holes(ndi.binary_closing(m, iterations=1))


def run_A(P, out):
    res = {"recon3d": {}, "proto": {}, "proto_vol": {}, "t": {"recon3d": [], "proto": []}, "vol": {"recon3d": {}, "proto": {}}}
    def add(name, k, view, v):
        res[name].setdefault(k, {}).setdefault(view, []).append(v)
    for n, (gid, pa, la) in enumerate(P):
        Fm = load_masks(pa, F_)
        Lraw = load_masks(la, F_)
        Lo, flip = orient_lateral(Lraw)
        ps = pa["extra"]["pixel_spacing_mm"]
        sp = [ps[0] * F_, ps[1] * F_]
        shape = Fm["spine"].shape
        try:
            t = time.time()
            glb, ml, _ = reconstruct(_ana(Fm, RXView.PA, sp), _ana(Lraw, RXView.LATERAL, sp))
            res["t"]["recon3d"].append(time.time() - t)
            sc = trimesh.load(io.BytesIO(glb), file_type="glb", force="scene")
            tx = sc.metadata["medlens_texture"]
            for k, g in sc.geometry.items():
                v = np.asarray(g.vertices)
                fr = raster(g, tx["frontal"]["col"][0] + tx["frontal"]["col"][1] * v[:, 0], tx["frontal"]["row"][0] + tx["frontal"]["row"][1] * v[:, 1], shape)
                la_ = raster(g, tx["lateral"]["col"][0] + tx["lateral"]["col"][1] * v[:, 2], tx["lateral"]["row"][0] + tx["lateral"]["row"][1] * v[:, 1], shape)
                if k in Fm:
                    add("recon3d", k, "PA", dice(fr, Fm[k]))
                if k in Lraw:
                    add("recon3d", k, "LAT", dice(la_, Lraw[k]))
            for m_ in ml:
                res["vol"]["recon3d"].setdefault(m_.key, []).append(m_.volume_ml)
        except Exception as e:
            print(gid, "recon3d falhou", e)
        try:
            t = time.time()
            tpl = TPL
            vols = fit(tpl, Fm, Lo, sp[0], sp[1], sp[1], keys=KEYS)
            ms = to_meshes(vols, sp[0], sp[1], sp[1], xmid_px=0.0)
            res["t"]["proto"].append(time.time() - t)
            for k, v in vols.items():
                if k in Fm:
                    add("proto_vol", k, "PA", dice(v.project("pa", shape), Fm[k]))
                if k in Lo:
                    add("proto_vol", k, "LAT", dice(v.project("lat", shape), Lo[k]))
                res["vol"]["proto"].setdefault(k, []).append(float(v.arr.sum() * sp[0] * sp[1] * sp[1] / 1000))
            for k, g in ms.items():
                v = np.asarray(g.vertices)
                fr = raster(g, v[:, 0] / sp[1], -v[:, 1] / sp[0], shape)
                la_ = raster(g, v[:, 2] / sp[1], -v[:, 1] / sp[0], shape)
                if k in Fm:
                    add("proto", k, "PA", dice(fr, Fm[k]))
                if k in Lo:
                    add("proto", k, "LAT", dice(la_, Lo[k]))
        except Exception as e:
            import traceback; traceback.print_exc()
            print(gid, "proto falhou", e)
        if n % 10 == 0:
            print(n, flush=True)
    json.dump(res, open(out, "w"))
    summarize_A(res)


def summarize_A(res):
    print(f"tempo médio: recon3d {np.mean(res['t']['recon3d']):.2f}s  proto {np.mean(res['t']['proto']):.2f}s")
    print("%-12s %-4s | %-18s | %-18s | %-18s" % ("estrutura", "vista", "recon3d Dice (N)", "proto malha (N)", "proto voxel (N)"))
    for k in KEYS:
        for view in ("PA", "LAT"):
            row = []
            for name in ("recon3d", "proto", "proto_vol"):
                v = res[name].get(k, {}).get(view, [])
                v = [x for x in v if x == x]
                row.append(f"{np.mean(v):.3f}±{np.std(v):.3f} ({len(v)})" if v else "-")
            print("%-12s %-4s | %-18s | %-18s | %-18s" % (k, view, *row))
    print("volumes médios mL:", {n: {k: round(float(np.mean(v)), 0) for k, v in d.items()} for n, d in res["vol"].items()})


def run_B(P):
    modes = ["prior_recon3d", "iso", "iso_med", "size", "blend"]
    FAC = {"heart": 0.8, "aorta": 0.8, "trachea": 1.0, "spine": 1.0, "sternum": 1.0}
    acc = {k: {m: [] for m in modes} for k in FAC}
    rel = {k: {m: [] for m in modes} for k in FAC}
    for n, (gid, pa, la) in enumerate(P):
        Fm = load_masks(pa, F_)
        Lo, _ = orient_lateral(load_masks(la, F_))
        ps = pa["extra"]["pixel_spacing_mm"]
        vr, vx, va = ps[0] * F_, ps[1] * F_, ps[1] * F_
        for k in FAC:
            if k not in Fm or k not in Lo or not Fm[k].any() or not Lo[k].any():
                continue
            lo, hi, v = _intervals(Fm[k])
            llo, lhi, lv = _intervals(Lo[k])
            true = {r: (lhi[r] - llo[r]) * va for r in np.where(lv)[0]}
            preds = {"prior_recon3d": {r: FAC[k] * (hi[r] - lo[r]) * vx for r in np.where(v)[0]}}
            for m in modes[1:]:
                preds[m] = predict_depth_from_pa(TPL, Fm, k, vr, vx, m)
            for m in modes:
                rows = [r for r in true if r in preds[m] and true[r] > 4]
                if len(rows) < 5:
                    continue
                e = np.array([abs(preds[m][r] - true[r]) for r in rows])
                rel_e = np.array([abs(preds[m][r] - true[r]) / true[r] for r in rows])
                acc[k][m].append(e.mean())
                rel[k][m].append(rel_e.mean())
    print("Erro absoluto médio da profundidade AP por corte (mm) / erro relativo médio; N = pares")
    print("%-10s" % "estrutura", *["%-26s" % m for m in modes])
    for k in FAC:
        print("%-10s" % k, *["%5.1f mm / %4.0f%% (N=%d)    " % (np.mean(acc[k][m]), 100 * np.mean(rel[k][m]), len(acc[k][m])) if acc[k][m] else "-" for m in modes])
    json.dump({"abs": acc, "rel": rel}, open("/tmp/evalB.json", "w"))


TPL = Template()

if __name__ == "__main__":
    which, N = sys.argv[1], int(sys.argv[2])
    P = pairs()
    rng = np.random.default_rng(0)
    idx = rng.permutation(len(P))[:N]
    P = [P[i] for i in sorted(idx)]
    if which == "A":
        run_A(P, "/tmp/evalA.json")
    else:
        run_B(P)
