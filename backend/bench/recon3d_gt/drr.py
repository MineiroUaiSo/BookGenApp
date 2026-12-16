"""TC rotulada (NIfTI, RAS) -> volume no referencial do RX, DRR PA e perfil por projeção paralela, máscaras 2D ideais.

Referencial V[s, l, p] (voxels isotrópicos da TC): s = craniocaudal (linha da imagem, cresce para baixo),
l = da direita para a esquerda do paciente (coluna da PA: o lado direito do paciente fica à esquerda do observador),
p = de anterior para posterior (coluna do perfil: frente à esquerda, coluna vertebral à direita, convenção usual).
Projeção paralela (sem magnificação): pixel spacing = voxel da TC / UPSAMPLE.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from scipy import ndimage as ndi

# rótulos TotalSegmentator v2 (CT-Lite) -> chaves do PALETTE (app/rx/_common.py)
GT_LABELS: dict[str, tuple[int, ...]] = {
    "right_lung": (12, 13, 14),
    "left_lung": (10, 11),
    "heart": (51,),
    "aorta": (52,),
    "trachea": (16,),
    "spine": tuple(range(26, 51)),          # S1..C1; recortado às linhas da imagem
    "sternum": (116,),
    "ribs_left": tuple(range(92, 104)),
    "ribs_right": tuple(range(104, 116)),
}
EVAL_KEYS = list(GT_LABELS)
UPSAMPLE = 2            # DRR em 0,75 mm/px (TC 1,5 mm): tamanho parecido com um RX reduzido
MARGIN_TOP_MM = 45.0    # acima do ápice pulmonar (pescoço baixo, como num RX)
MARGIN_BOT_MM = 30.0    # abaixo da base pulmonar
MARGIN_LR_MM = 40.0     # além da borda lateral dos pulmões (parede/costelas), como num RX colimado
MARGIN_AP_MM = 10.0     # além da pele, no perfil
MU_WATER = 0.02         # 1/mm, ~70 keV


@dataclass
class Case:
    cid: str
    vox: float                                   # mm (isotrópico)
    labels: np.ndarray                           # uint8 V[s,l,p] recortado (rótulos TotalSegmentator)
    drr_pa: np.ndarray = field(repr=False)       # uint8 (S*U, L*U)
    drr_lat: np.ndarray = field(repr=False)      # uint8 (S*U, P*U)

    @property
    def px_mm(self) -> float:
        return self.vox / UPSAMPLE

    def gt(self, key: str) -> np.ndarray:
        return np.isin(self.labels, GT_LABELS[key])

    def masks2d(self, key: str) -> tuple[np.ndarray, np.ndarray]:
        g = self.gt(key)
        return _up(g.any(2)), _up(g.any(1))


def _up(m: np.ndarray) -> np.ndarray:
    return np.repeat(np.repeat(m, UPSAMPLE, 0), UPSAMPLE, 1)


def to_view(arr: np.ndarray) -> np.ndarray:
    """RAS (i->direita, j->anterior, k->superior) -> V[s, l, p]."""
    return np.ascontiguousarray(arr[::-1, ::-1, ::-1].transpose(2, 0, 1))


def body_mask(hu: np.ndarray) -> np.ndarray:
    """Corpo = maior componente conexo de HU > -400 (remove a mesa e o ar), com buracos (pulmões) preenchidos por corte."""
    b = hu > -400
    b = ndi.binary_opening(b, iterations=2)
    lab, n = ndi.label(b)
    if n > 1:
        sz = np.bincount(lab.ravel())
        sz[0] = 0
        b = lab == sz.argmax()
    del lab
    for i in range(b.shape[0]):
        b[i] = ndi.binary_fill_holes(b[i])
    return b


def _drr(mu: np.ndarray, axis: int, vox: float) -> np.ndarray:
    L = mu.sum(axis, dtype=np.float32) * vox
    body = L > 0.05
    lo, hi = np.percentile(L[body], [0.5, 99.7]) if body.any() else (0.0, 1.0)
    im = np.clip((L - lo) / max(hi - lo, 1e-6), 0, 1) ** 0.85
    im[~body] = 0.0
    return _up((im * 255).astype(np.uint8))


def load_case(ct_path: str, mask_path: str, cid: str) -> Case:
    import nibabel as nib
    ci = nib.as_closest_canonical(nib.load(ct_path))
    mi = nib.as_closest_canonical(nib.load(mask_path))
    vox = float(np.mean(ci.header.get_zooms()[:3]))
    lab = to_view(np.asarray(mi.dataobj, dtype=np.uint8))
    lung = np.isin(lab, GT_LABELS["right_lung"] + GT_LABELS["left_lung"])
    ss = np.where(lung.any((1, 2)))[0]
    ll = np.where(lung.any((0, 2)))[0]
    del lung
    s0 = max(0, int(ss.min() - MARGIN_TOP_MM / vox))
    s1 = min(lab.shape[0], int(ss.max() + 1 + MARGIN_BOT_MM / vox))
    l0 = max(0, int(ll.min() - MARGIN_LR_MM / vox))
    l1 = min(lab.shape[1], int(ll.max() + 1 + MARGIN_LR_MM / vox))
    hu = to_view(np.asarray(ci.dataobj, dtype=np.int16))[s0:s1]
    body = body_mask(hu)
    pp = np.where(body.any((0, 1)))[0]
    p0 = max(0, int(pp.min() - MARGIN_AP_MM / vox))
    p1 = min(lab.shape[2], int(pp.max() + 1 + MARGIN_AP_MM / vox))
    lab = lab[s0:s1, l0:l1, p0:p1]
    hu, body = hu[:, l0:l1, p0:p1], body[:, l0:l1, p0:p1]
    huf = hu.astype(np.float32)
    del hu
    mu = MU_WATER * np.clip(1.0 + huf / 1000.0, 0, None)
    mu += MU_WATER * 0.6 * np.clip((huf - 150.0) / 1000.0, 0, None)   # realce ósseo (fotoelétrico em kV de RX)
    del huf
    mu[~body] = 0.0
    del body
    pa = _drr(mu, 2, vox)
    lat = _drr(mu, 1, vox)
    del mu
    return Case(cid=cid, vox=vox, labels=lab, drr_pa=pa, drr_lat=lat)
