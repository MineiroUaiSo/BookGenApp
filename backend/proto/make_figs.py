"""Figuras comparativas (recon3d atual vs template) para um par. Uso: python -m proto.make_figs <idx> <saida_dir>"""
import io, sys
import numpy as np
import trimesh
from PIL import Image
from app.recon3d import reconstruct
from app.recon3d.proto_template import COLORS, fit, to_meshes
from app.schemas import RXView
from proto.eval_template import _ana, KEYS, F_, TPL
from proto.pax_pairs import load_masks, orient_lateral, pairs
from proto.render import sheet

idx, outd = int(sys.argv[1]), sys.argv[2]
gid, pa, la = pairs()[idx]
Fm = load_masks(pa, F_); Lraw = load_masks(la, F_); Lo, _ = orient_lateral(Lraw)
ps = pa["extra"]["pixel_spacing_mm"]; sp = [ps[0] * F_, ps[1] * F_]
glb, _, _ = reconstruct(_ana(Fm, RXView.PA, sp), _ana(Lraw, RXView.LATERAL, sp))
sc = trimesh.load(io.BytesIO(glb), file_type="glb", force="scene")
base = {k: g for k, g in sc.geometry.items()}
col0 = {k: "#e05050" if k == "heart" else "#8fb8ff" if "lung" in k else "#e8e2d0" if k in ("spine", "sternum") else "#f0f0a0" if k == "trachea" else "#ff9a3c" for k in base}
vols = fit(TPL, Fm, Lo, sp[0], sp[1], sp[1], keys=KEYS)
ms = to_meshes(vols, sp[0], sp[1], sp[1])
full = fit(TPL, Fm, Lo, sp[0], sp[1], sp[1])
mf = to_meshes(full, sp[0], sp[1], sp[1])
views = ((0, 0, "PA"), (90, 0, "perfil"), (40, 12, "oblíqua"))
a = sheet(base, col0, views, 360); b = sheet(ms, COLORS, views, 360); c = sheet(mf, COLORS, views, 360)
W = Image.new("RGB", (a.width, a.height * 3)); W.paste(a, (0, 0)); W.paste(b, (0, a.height)); W.paste(c, (0, 2 * a.height))
W.save(f"{outd}/compare_{gid}.png"); print(gid)
