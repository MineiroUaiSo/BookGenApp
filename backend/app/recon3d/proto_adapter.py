"""PROTÓTIPO: adaptador do recon3d por template (proto_template) ao contrato de `reconstruct`.

Devolve (glb_bytes, [Recon3DMesh], método_pt) como `app.recon3d.reconstruct` e grava a mesma
`scene.metadata["medlens_texture"]` (projeção das imagens reais) para o visualizador. Uso previsto (patch em
docs/planning/patches/recon3d_template_flag.patch): `MEDLENS_RECON3D_TEMPLATE=1` tenta este caminho e, se falhar,
cai no visual hull atual. Registro vertical perfil->frontal e orientação AP seguem as mesmas regras do recon3d.
"""
from __future__ import annotations

import numpy as np
from PIL import Image
from scipy import ndimage as ndi

from app.recon3d import (Recon3DUnavailable, _decode, _is_lung, _masks, _texture_png, DEFAULT_THORAX_HEIGHT_MM)
from app.recon3d.proto_template import COLORS, KEYS, Template, fit, to_glb, to_meshes
from app.schemas import RXImageAnalysis, Recon3DMesh

_LABEL = {"right_lung": "Pulmão direito", "left_lung": "Pulmão esquerdo", "heart": "Coração", "trachea": "Traqueia",
          "aorta": "Aorta", "spine": "Coluna", "sternum": "Esterno", "ribs_right": "Costelas direitas (modelo)",
          "ribs_left": "Costelas esquerdas (modelo)", "right_clavicle": "Clavícula direita (modelo)",
          "left_clavicle": "Clavícula esquerda (modelo)", "right_scapula": "Escápula direita (modelo)",
          "left_scapula": "Escápula esquerda (modelo)"}
_TPL = None
GRID_PX = 256


def _tpl() -> Template:
    global _TPL
    if _TPL is None:
        _TPL = Template()
    return _TPL


def _down(m: np.ndarray, shape) -> np.ndarray:
    return np.asarray(Image.fromarray((m * 255).astype(np.uint8)).resize((shape[1], shape[0]), Image.BILINEAR)) > 127


def reconstruct_template(frontal: RXImageAnalysis, lateral: RXImageAnalysis):
    F0, L0 = _masks(frontal), _masks(lateral)
    if not F0 or not L0:
        raise Recon3DUnavailable("Reconstrução por template precisa de estruturas segmentadas na PA e no perfil.")
    # quais estruturas da PA o template conhece; costelas/escápulas/clavículas da PA entram como são
    Fm = {k: m for k, (s, m) in F0.items() if k in KEYS}
    if not any("lung" in k for k in Fm):
        raise Recon3DUnavailable("Sem pulmões na PA: o template não tem como ser registrado em altura.")
    # escala frontal (mm/px) e registro vertical, como o recon3d
    ext = lambda ms: (min(np.where(m.any(1))[0].min() for m in ms), max(np.where(m.any(1))[0].max() for m in ms))
    fl = [m for k, m in Fm.items() if _is_lung(k)]
    ll = [m for k, (s, m) in L0.items() if _is_lung(k)] or [m for s, m in L0.values()]
    f0, f1 = ext(fl)
    l0, l1 = ext(ll)
    ps = frontal.pixel_spacing_mm
    if ps and len(ps) >= 2 and ps[0] > 0:
        sy, sx, src = float(ps[0]), float(ps[1]), "pixel spacing do DICOM"
    else:
        sy = DEFAULT_THORAX_HEIGHT_MM / max(f1 - f0 + 1, 1)
        sx, src = sy, f"altura torácica assumida de {DEFAULT_THORAX_HEIGHT_MM:.0f} mm"
    a = (l1 - l0) / max(f1 - f0, 1)
    b = l0 - a * f0
    sl = sy / a
    f = max(1, int(round(max(frontal.width, frontal.height) / GRID_PX)))
    Rg, Wg = frontal.height // f, frontal.width // f
    vr, vx, va = sy * f, sx * f, sl * f
    Fg = {k: _down(m, (Rg, Wg)) for k, m in Fm.items()}
    # perfil -> grid frontal em linhas (row_l = a*row_f + b) e colunas do perfil reduzidas por f
    Hl, Wl = lateral.height, lateral.width
    spine = L0.get("spine") or L0.get("heart")
    cs = np.where(spine[1].any(0))[0].mean() if spine else Wl / 2
    sternum = L0.get("sternum")
    if "spine" in L0 and sternum:
        post_right = cs > np.where(sternum[1].any(0))[0].mean()
    elif "heart" in L0:
        post_right = np.where(L0["heart"][1].any(0))[0].mean() < Wl / 2
    else:
        post_right = False
    rows = (a * ((np.arange(Rg) + 0.5) * f - 0.5) + b)
    Lg = {}
    Wlg = Wl // f
    for k, (s, m) in L0.items():
        mm = m[:, ::-1] if post_right else m
        mm = _down(mm, (Hl // f, Wlg)) if f > 1 else mm
        rr, cc = np.meshgrid(rows / f, np.arange(Wlg), indexing="ij")
        Lg[k] = ndi.map_coordinates(mm.astype(np.float32), [rr, cc], order=1, cval=0) > 0.5
    if "lung_field" in Lg:
        for k in ("right_lung", "left_lung"):
            Lg.setdefault(k, Lg["lung_field"])
    pad = Wg - Wlg
    if pad > 0:   # mesma largura de grid nas duas vistas (o fit usa uma forma só)
        Lg = {k: np.pad(v, ((0, 0), (0, pad))) for k, v in Lg.items()}
    elif pad < 0:
        Fg = {k: np.pad(v, ((0, 0), (0, -pad))) for k, v in Fg.items()}
    tpl = _tpl()
    vols = fit(tpl, Fg, Lg, vr, vx, va)
    xmid = Fg[next(iter(Fg))].shape[1] / 2.0
    ms = to_meshes(vols, vr, vx, va, xmid_px=xmid)
    if not ms:
        raise ValueError("Nenhuma estrutura pôde ser reconstruída pelo template.")
    import trimesh
    out, scene_meshes = [], {}
    for k, m in ms.items():
        both = k in Lg and k in Fg
        lab = _LABEL.get(k, k) + ("" if both else " (estimativa: forma do template, sem máscara no perfil)")
        vol_ml = abs(float(m.volume)) / 1000.0 if m.is_volume else float(vols[k].arr.sum() * vr * vx * va / 1000)
        out.append(Recon3DMesh(key=k, label=lab, color=COLORS.get(k, "#cccccc"), volume_ml=round(vol_ml, 1)))
        scene_meshes[k] = m
    alpha = {"right_lung": 0.35, "left_lung": 0.35}
    for k in scene_meshes:
        if k not in Lg:
            alpha[k] = min(alpha.get(k, 1.0), 0.6)
    glb = to_glb(scene_meshes, alpha)
    # textura: imagens reais com os coeficientes de projeção (mesmo formato do recon3d)
    sc = trimesh.load(__import__("io").BytesIO(glb), file_type="glb", force="scene")
    tf, tl = _texture_png(frontal), _texture_png(lateral)
    if tf:
        meta = {"frontal": {"png_b64": tf, "w": frontal.width, "h": frontal.height,
                            "col": [f * xmid - 0.5, f / vx], "row": [-0.5, -f / vr]}}
        if tl:
            # coluna do perfil original = (W - 0.5) - Z/va' se coluna à direita, senão Z/va' - 0.5 (va' = mm por px original)
            vo = sl
            lc = [Wl - 0.5, -1.0 / vo] if post_right else [-0.5, 1.0 / vo]
            meta["lateral"] = {"png_b64": tl, "w": lateral.width, "h": lateral.height, "col": lc,
                               "row": [a * (-0.5) + b, -a / vr * f / f * f / f]}
            meta["lateral"]["row"] = [a * (-0.5) + b, -a * f / vr]
        meta["fonte"] = "pixels da radiografia já presente no estudo (projeção planar; nada é inventado)"
        sc.metadata["medlens_texture"] = meta
        glb = sc.export(file_type="glb")
    method = (f"Reconstrução aproximada por DEFORMAÇÃO DE TEMPLATE anatômico (BodyParts3D, adulto masculino, "
              f"CC BY-SA 2.1 JP): a seção transversal real de cada estrutura do template é reescalada corte a corte "
              f"para caber nas caixas das máscaras da PA (largura) e do perfil (profundidade); registro vertical "
              f"por âncoras (pulmões, coração, esterno, traqueia); escala em mm de {src}. Pulmões, costelas, "
              f"clavículas e escápulas sem máscara no perfil usam a profundidade do quadro coluna-esterno do "
              f"perfil. Costelas/clavículas/escápulas são do template (afins ao tórax, não medidas). Aproximação "
              f"para ensino, não TC; forma e volumes são estimativas (template adulto; não corrigido para criança).")
    return glb, out, method
