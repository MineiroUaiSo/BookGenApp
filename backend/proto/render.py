"""Renderizador ortográfico mínimo (PIL, só CPU) para inspecionar malhas: PA, perfil e oblíqua."""
from __future__ import annotations

import numpy as np
from PIL import Image, ImageDraw


def _rgb(c):
    c = c.lstrip("#")
    return np.array([int(c[i:i + 2], 16) for i in (0, 2, 4)], float)


def render(meshes: dict, colors: dict, az: float, el: float = 0.0, size: int = 480, translucent=("right_lung", "left_lung"),
           alpha: float = 0.35, bg=(14, 16, 22)) -> Image.Image:
    th, ph = np.deg2rad(az), np.deg2rad(el)
    allv = np.vstack([m.vertices for m in meshes.values()])
    ctr = (allv.max(0) + allv.min(0)) / 2
    ext = (allv.max(0) - allv.min(0)).max() * 1.05
    def tr(v):
        v = v - ctr
        sx = v[:, 0] * np.cos(th) - v[:, 2] * np.sin(th)
        d = v[:, 0] * np.sin(th) + v[:, 2] * np.cos(th)
        sy = v[:, 1] * np.cos(ph) - d * np.sin(ph)
        d2 = v[:, 1] * np.sin(ph) + d * np.cos(ph)
        return sx, sy, d2
    L = np.array([0.35, 0.5, 0.8]); L /= np.linalg.norm(L)
    img = Image.new("RGB", (size, size), bg)
    def layer(keys, a):
        tris = []
        for k in keys:
            m = meshes[k]
            sx, sy, d = tr(m.vertices)
            f = m.faces
            n = m.face_normals
            nx = n[:, 0] * np.cos(th) - n[:, 2] * np.sin(th)
            nd = n[:, 0] * np.sin(th) + n[:, 2] * np.cos(th)
            ny = n[:, 1] * np.cos(ph) - nd * np.sin(ph)
            nd2 = n[:, 1] * np.sin(ph) + nd * np.cos(ph)
            nv = np.column_stack([nx, ny, nd2])
            shade = 0.35 + 0.65 * np.clip(np.abs(nv @ L), 0, 1)
            col = _rgb(colors.get(k, "#cccccc"))
            for i in range(len(f)):
                tris.append((d[f[i]].mean(), k, i, sx[f[i]], sy[f[i]], shade[i], col))
        tris.sort(key=lambda t: t[0])
        return tris
    s = size / ext * 0.92
    def pt(sx, sy):
        return [(size / 2 + x * s, size / 2 - y * s) for x, y in zip(sx, sy)]
    solid = [k for k in meshes if k not in translucent]
    tl = [k for k in meshes if k in translucent]
    dr = ImageDraw.Draw(img)
    for _, k, i, sx, sy, sh, col in layer(solid, 1.0):
        dr.polygon(pt(sx, sy), fill=tuple(int(c) for c in col * sh))
    if tl:
        ov = img.convert("RGBA")
        lay = Image.new("RGBA", ov.size, (0, 0, 0, 0))
        dl = ImageDraw.Draw(lay)
        for _, k, i, sx, sy, sh, col in layer(tl, alpha):
            dl.polygon(pt(sx, sy), fill=(*[int(c) for c in col * sh], int(255 * alpha)))
        img = Image.alpha_composite(ov, lay).convert("RGB")
    return img


def sheet(meshes, colors, views=((0, 0, "PA"), (90, 0, "perfil"), (40, 12, "oblíqua")), size=420):
    ims = [render(meshes, colors, a, e, size) for a, e, _ in views]
    W = Image.new("RGB", (size * len(ims), size))
    for i, im in enumerate(ims):
        W.paste(im, (i * size, 0))
    return W
