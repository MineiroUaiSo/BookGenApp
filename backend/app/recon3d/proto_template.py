"""PROTÓTIPO (não integrado): reconstrução 3D por deformação de template anatômico (BodyParts3D).

Ideia (Jolivet 2010, "objeto pré-personalizado deformado" sobre biplanar): em vez de inscrever uma superelipse em cada
corte craniocaudal, usa-se a seção transversal REAL de um template (pulmões, coração, traqueia, aorta, coluna, esterno,
costelas, clavículas, escápulas), reescalada corte a corte para caber nas caixas (PA: látero-lateral; perfil:
antero-posterior) das máscaras do paciente. O registro vertical template->imagem é linear global (âncoras: topo/base
de pulmões, coração, esterno, traqueia) ou por estrutura. O que não tem máscara numa vista usa a razão de aspecto do
template (escala isotrópica) ou um quadro antero-posterior ancorado em coluna/esterno (pulmões e costelas).

Licença do template: BodyParts3D CC BY-SA 2.1 JP (ver backend/proto/build_bp3d_template.py). Só ensino/pesquisa;
aproximação, nunca TC. Nenhum arquivo compartilhado (analyze.py, recon3d/__init__.py ...) é alterado.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import numpy as np
from scipy import ndimage as ndi

DEFAULT_TEMPLATE = Path(__file__).resolve().parents[2] / "proto" / "data" / "bp3d_thorax_template.npz"
KEYS = ["right_lung", "left_lung", "heart", "trachea", "aorta", "spine", "sternum", "ribs_right", "ribs_left",
        "right_clavicle", "left_clavicle", "right_scapula", "left_scapula"]
COLORS = {"right_lung": "#8fb8ff", "left_lung": "#7aa6f5", "heart": "#e05050", "trachea": "#f0f0a0",
          "aorta": "#ff9a3c", "spine": "#e8e2d0", "sternum": "#d8d2c0", "ribs_right": "#cfc8b4", "ribs_left": "#cfc8b4",
          "right_clavicle": "#d8d2c0", "left_clavicle": "#d8d2c0", "right_scapula": "#bfb8a4", "left_scapula": "#bfb8a4"}
TV = 2.0  # mm do voxel do template
RIGID = {"ribs_right", "ribs_left", "right_clavicle", "left_clavicle", "right_scapula", "left_scapula"}
# estruturas finas/oblíquas/em treliça: escala x ÚNICA (afim global) em vez de por corte, sem snap à máscara


@dataclass
class Vol:
    arr: np.ndarray        # bool (nr, nx, na) recortado
    r0: int
    c0: int
    a0: int

    def project(self, axis: str, shape: tuple[int, int]) -> np.ndarray:
        """axis 'pa' -> (R, W) colapsando a; 'lat' -> (R, W) colapsando x (colunas = a)."""
        out = np.zeros(shape, bool)
        if axis == "pa":
            p = self.arr.any(2)
            out[self.r0:self.r0 + p.shape[0], self.c0:self.c0 + p.shape[1]] = p
        else:
            p = self.arr.any(1)
            out[self.r0:self.r0 + p.shape[0], self.a0:self.a0 + p.shape[1]] = p
        return out


class Template:
    def __init__(self, path: Path | str = DEFAULT_TEMPLATE):
        z = np.load(path)
        self.vol = {k: z[k] for k in KEYS if k in z.files}
        self.info = {}
        for k, v in self.vol.items():
            rows = np.where(v.any((1, 2)))[0]
            self.info[k] = (int(rows.min()), int(rows.max()) + 1)
        sp = self.vol["spine"]
        xs = np.where(sp.any((0, 2)))[0]
        self.xmid = (xs.min() + xs.max() + 1) / 2.0          # linha média do template (índice)
        # quadro AP do template por linha: borda posterior da coluna e anterior do esterno
        nz = sp.shape[0]
        self.post = np.full(nz, np.nan)
        for i in range(nz):
            a = np.where(sp[i].any(0))[0]
            if a.size:
                self.post[i] = a.min()
        self.ant = np.full(nz, np.nan)
        st = self.vol["sternum"]
        for i in range(nz):
            a = np.where(st[i].any(0))[0]
            if a.size:
                self.ant[i] = a.max() + 1
        self.post = _fill(self.post)
        self.ant = _fill(self.ant)


def _fill(a: np.ndarray) -> np.ndarray:
    """Preenche NaN com o valor válido mais próximo."""
    v = ~np.isnan(a)
    if not v.any():
        return a
    idx = np.where(v, np.arange(len(a)), 0)
    np.maximum.accumulate(idx, out=idx)
    out = a[idx]
    first = np.argmax(v)
    out[:first] = a[first]
    return out


def _intervals(m: np.ndarray, smooth: int = 5):
    """lo, hi (hi exclusivo) por linha e máscara de linhas válidas; suavizados por mediana."""
    W = m.shape[1]
    valid = m.any(1)
    lo = np.where(valid, np.argmax(m, 1), 0).astype(float)
    hi = np.where(valid, W - np.argmax(m[:, ::-1], 1), 0).astype(float)
    if valid.sum() > smooth:
        lo_s, hi_s = ndi.median_filter(_fill(np.where(valid, lo, np.nan)), smooth), \
            ndi.median_filter(_fill(np.where(valid, hi, np.nan)), smooth)
        lo, hi = np.where(valid, lo_s, lo), np.where(valid, hi_s, hi)
    return lo, hi, valid


def fit_global_rowmap(tpl: Template, F, L, R):
    """row = alpha*i + beta a partir das âncoras (topo/base) das estruturas não truncadas."""
    pairs = []
    for k in KEYS:
        if k not in tpl.info or k in ("spine", "aorta", "ribs_right", "ribs_left", "right_scapula", "left_scapula",
                                      "right_clavicle", "left_clavicle"):
            continue
        rows = []
        for M in (F, L):
            if k in M and M[k].any():
                ys = np.where(M[k].any(1))[0]
                rows += [ys.min(), ys.max() + 1]
        if not rows:
            continue
        r0, r1 = min(rows[0::2]), max(rows[1::2])
        t0, t1 = tpl.info[k]
        if r0 > 0:
            pairs.append((t0, r0))
        if r1 < R:
            pairs.append((t1, r1))
    if len(pairs) < 2:
        return None
    p = np.array(pairs, float)
    for _ in range(2):
        A = np.column_stack([p[:, 0], np.ones(len(p))])
        sol = np.linalg.lstsq(A, p[:, 1], rcond=None)[0]
        res = np.abs(A @ sol - p[:, 1])
        if res.max() > 20 and len(p) > 3:
            p = p[res < res.max()]
        else:
            break
    return float(sol[0]), float(sol[1])


def fit(tpl: Template, F: dict, L: dict, vr: float, vx: float, va: float, vmap: str = "struct",
        frame: bool = True, snap: bool = True, keys: Optional[list] = None) -> dict[str, Vol]:
    """F, L: dict chave->máscara bool (R, W), no MESMO grid (voxel vr/vx mm); L com a frente = colunas crescentes.
    Devolve volumes por estrutura. vr = mm por linha; vx = mm por coluna da PA; va = mm por coluna do perfil."""
    R, W = next(iter(F.values())).shape
    gm = fit_global_rowmap(tpl, F, L, R)
    if gm is None:
        raise ValueError("âncoras insuficientes para registrar o template")
    alpha, beta = gm
    # linha média do paciente (PA): centro da coluna se existir, senão da união
    if "spine" in F and F["spine"].any():
        xs = np.where(F["spine"].any(0))[0]
    else:
        xs = np.where(np.any(list(F.values()), axis=0).any(0))[0]
    xmid_p = (xs.min() + xs.max() + 1) / 2.0
    # quadro AP do paciente
    have_frame = frame and "spine" in L and "sternum" in L and L["spine"].any() and L["sternum"].any()
    if have_frame:
        sp_lo, _, sp_v = _intervals(L["spine"], 9)
        _, st_hi, st_v = _intervals(L["sternum"], 9)
        post_p = _fill(np.where(sp_v, sp_lo, np.nan))
        ant_p = _fill(np.where(st_v, st_hi, np.nan))
    out: dict[str, Vol] = {}
    for k in (keys or KEYS):
        if k not in tpl.vol:
            continue
        pa, la = F.get(k), L.get(k)
        pa = pa if pa is not None and pa.any() else None
        la = la if la is not None and la.any() else None
        if pa is None and la is None:
            continue
        T = tpl.vol[k]
        t0, t1 = tpl.info[k]
        rigid = k in RIGID
        if rigid and (pa is None or not have_frame):
            continue
        if rigid:
            gx = np.where(T.any((0, 2)))[0]
            gxlo_t, gxhi_t = gx.min(), gx.max() + 1
            ysx = np.where(pa.any(0))[0]
            gXlo, gXhi = ysx.min() * vx, (ysx.max() + 1) * vx
        rows_all = np.where((pa.any(1) if pa is not None else False) | (la.any(1) if la is not None else False))[0]
        r0, r1 = int(rows_all.min()), int(rows_all.max()) + 1
        if vmap == "struct" and not rigid and r0 > 0 and r1 < R and r1 - r0 > 6:
            rowmap = lambda r, r0=r0, r1=r1, t0=t0, t1=t1: t0 + (r + 0.5 - r0) * (t1 - t0) / (r1 - r0)
        else:
            rowmap = lambda r: (r + 0.5 - beta) / alpha
        plo, phi, pv = _intervals(pa) if pa is not None else (None, None, np.zeros(R, bool))
        llo, lhi, lv = _intervals(la) if la is not None else (None, None, np.zeros(R, bool))
        x_c = ia = None
        rr = np.where(pv | lv)[0]
        # recorte de x e a
        cx0 = int(plo[pv].min()) if pa is not None else 0
        cx1 = int(phi[pv].max()) if pa is not None else W
        ca0 = int(llo[lv].min()) if la is not None else 0
        ca1 = int(lhi[lv].max()) if la is not None else W
        if pa is None:
            cx0, cx1 = 0, W
        if la is None:
            ca0, ca1 = 0, W
        vol = np.zeros((rr.max() - rr.min() + 1, cx1 - cx0, ca1 - ca0), bool)
        for r in rr:
            ti = rowmap(r)
            i0 = int(np.floor(ti - 0.5))
            w = ti - 0.5 - i0
            i0c, i1c = np.clip([i0, i0 + 1], 0, T.shape[0] - 1)
            S = (T[i0c] if w < 0.5 else T[i1c]).astype(np.float32)   # linha mais próxima: mistura apagaria costelas finas
            xr = np.where(S.any(1) if False else (S > 0.5).any(1))[0]
            ar = np.where((S > 0.5).any(0))[0]
            if xr.size == 0:
                continue
            xlo_t, xhi_t = xr.min(), xr.max() + 1
            alo_t, ahi_t = ar.min(), ar.max() + 1
            wt_x = (xhi_t - xlo_t) * TV
            wt_a = (ahi_t - alo_t) * TV
            # --- intervalo alvo em mm
            xc_t = (xlo_t + xhi_t) / 2.0
            if rigid:
                xlo_t, xhi_t = gxlo_t, gxhi_t
                wt_x = (xhi_t - xlo_t) * TV
                xc_t = (xlo_t + xhi_t) / 2.0
                Xlo, Xhi = gXlo, gXhi
            elif pv[r]:
                Xlo, Xhi = plo[r] * vx, phi[r] * vx
            else:
                Xlo = Xhi = None
            if lv[r]:
                Alo, Ahi = llo[r] * va, lhi[r] * va
            else:
                Alo = Ahi = None
            if Xlo is None and Alo is None:
                continue
            if Xlo is not None and Alo is None:
                if have_frame:
                    ij = int(np.clip(round(ti), 0, len(tpl.post) - 1))
                    sc = (ant_p[r] - post_p[r]) * va / max((tpl.ant[ij] - tpl.post[ij]) * TV, 1.0)
                    Alo = post_p[r] * va + (alo_t - tpl.post[ij]) * TV * sc
                    Ahi = post_p[r] * va + (ahi_t - tpl.post[ij]) * TV * sc
                else:
                    kk = (Xhi - Xlo) / wt_x
                    Alo, Ahi = 0.0, wt_a * kk
                    Alo = Ahi = None
            if Xlo is None:
                kk = (Ahi - Alo) / wt_a
                cx = xmid_p * vx + kk * (xc_t - tpl.xmid) * TV
                Xlo, Xhi = cx - kk * wt_x / 2, cx + kk * wt_x / 2
            if Alo is None:   # sem quadro: escala isotrópica a partir de x, centrada no meio do perfil conhecido
                continue
            # --- mapeamento grid -> índice no template
            cols = (np.arange(cx0, cx1) + 0.5) * vx
            aas = (np.arange(ca0, ca1) + 0.5) * va
            ux = (cols - Xlo) / max(Xhi - Xlo, 1e-6)
            ua = (aas - Alo) / max(Ahi - Alo, 1e-6)
            xt = xlo_t + ux * (xhi_t - xlo_t) - 0.5
            at = alo_t + ua * (ahi_t - alo_t) - 0.5
            samp = ndi.map_coordinates(S, np.meshgrid(xt, at, indexing="ij"), order=1, cval=0.0) > (0.35 if rigid else 0.5)
            if snap and not rigid:
                if pv[r]:
                    samp &= pa[r, cx0:cx1][:, None]
                if lv[r]:
                    samp &= la[r, ca0:ca1][None, :]
            vol[r - rr.min()] = samp
        if vol.any():
            out[k] = Vol(vol, int(rr.min()), cx0, ca0)
    return out


# ------------------------------------------------------------------ malhas e GLB
def to_meshes(vols: dict[str, Vol], vr: float, vx: float, va: float, xmid_px: float = 0.0, decimate: int = 20000):
    import trimesh
    from skimage import measure
    meshes = {}
    for k, v in vols.items():
        a = np.pad(ndi.gaussian_filter(v.arr.astype(np.float32), 0.8), 2)
        if a.max() < 0.5:
            continue
        try:
            verts, faces, _, _ = measure.marching_cubes(a, 0.5, spacing=(vr, vx, va))
            if len(faces) > decimate:   # sem fast_simplification: passo 2 (voxels já são ~1 mm)
                verts, faces, _, _ = measure.marching_cubes(a, 0.5, spacing=(vr, vx, va), step_size=2)
        except Exception:
            continue
        verts = verts - 2 * np.array([vr, vx, va]) + np.array([v.r0 * vr, v.c0 * vx, v.a0 * va]) + 0.5 * np.array([vr, vx, va])
        pts = np.column_stack([verts[:, 1] - xmid_px * vx, -verts[:, 0], verts[:, 2]])   # x, y(cima), z(frente)
        faces = faces[:, ::-1]
        m = trimesh.Trimesh(pts, faces, process=True)
        try:
            trimesh.smoothing.filter_taubin(m, iterations=6)
            if len(m.faces) > decimate:
                m = m.simplify_quadric_decimation(face_count=decimate)
        except Exception:
            pass
        m.fix_normals()
        meshes[k] = m
    return meshes


def to_glb(meshes: dict, alpha: Optional[dict] = None) -> bytes:
    import trimesh
    sc = trimesh.Scene()
    alpha = alpha or {"right_lung": 0.35, "left_lung": 0.35}
    for k, m in meshes.items():
        c = COLORS.get(k, "#cccccc").lstrip("#")
        rgb = [int(c[i:i + 2], 16) for i in (0, 2, 4)]
        a = alpha.get(k, 1.0)
        m.visual = trimesh.visual.TextureVisuals(material=trimesh.visual.material.PBRMaterial(
            baseColorFactor=[*rgb, int(255 * a)], metallicFactor=0.0, roughnessFactor=0.6,
            alphaMode="BLEND" if a < 1 else "OPAQUE", doubleSided=True))
        sc.add_geometry(m, node_name=k, geom_name=k)
    return sc.export(file_type="glb")


# ------------------------------------------------------------------ previsão de profundidade (PA -> AP), para avaliação do prior
def predict_depth_from_pa(tpl: Template, F: dict, key: str, vr: float, vx: float, mode: str = "iso"):
    """Profundidade AP (mm) por linha prevista só com a PA. mode: 'iso' (k = largura PA / largura do template na linha),
    'iso_med' (k mediano da estrutura), 'size' (k = escala vertical global), 'blend' (média geométrica iso_med x size).
    Devolve dict linha -> profundidade em mm."""
    R = next(iter(F.values())).shape[0]
    gm = fit_global_rowmap(tpl, F, {}, R)
    if gm is None or key not in tpl.vol or key not in F or not F[key].any():
        return {}
    alpha, beta = gm
    ksize = alpha * vr / TV          # mm do paciente por mm do template na vertical
    T = tpl.vol[key]
    lo, hi, v = _intervals(F[key])
    rows, ks, dt = [], [], []
    for r in np.where(v)[0]:
        i = int(np.clip(round((r + 0.5 - beta) / alpha - 0.5), 0, T.shape[0] - 1))
        sl = T[i]
        xr = np.where(sl.any(1))[0]
        ar = np.where(sl.any(0))[0]
        if xr.size == 0:
            continue
        wt = (xr.max() + 1 - xr.min()) * TV
        at = (ar.max() + 1 - ar.min()) * TV
        rows.append(r)
        ks.append((hi[r] - lo[r]) * vx / wt)
        dt.append(at)
    if not rows:
        return {}
    ks, dt = np.array(ks), np.array(dt)
    kmed = float(np.median(ks))
    out = {}
    for r, k, d in zip(rows, ks, dt):
        if mode == "iso":
            out[r] = d * k
        elif mode == "iso_med":
            out[r] = d * kmed
        elif mode == "size":
            out[r] = d * ksize
        else:
            out[r] = d * np.sqrt(kmed * ksize)
    return out
