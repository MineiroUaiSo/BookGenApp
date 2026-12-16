"""Pre-processamento UNICO (treino == inferencia): numpy + PIL, sem torch/skimage.

Importado tambem por app/rx/seg_onnx.py. Fluxo: cinza -> autocrop de bordas planas (igual a app.rx._common.autocrop)
-> redimensionar para SxS SEM preservar proporcao (como o PSPNet) -> normalizar por percentis 0,5-99,5 para [0,1].
Convencao de lado: esquerda da imagem = direita do paciente (igual ao app).
"""
from __future__ import annotations

import numpy as np
from PIL import Image

P_LO, P_HI = 0.5, 99.5


def autocrop(img_u8: np.ndarray, min_trim: float = 0.06):
    """Copia fiel de app.rx._common.autocrop (um teste confere a igualdade). Devolve (recorte, (y0, x0))."""
    a = img_u8.astype(np.int16)
    H, W = a.shape
    if H < 32 or W < 32:
        return img_u8, (0, 0)
    rflat = (a.max(axis=1) - a.min(axis=1)) <= 3
    cflat = (a.max(axis=0) - a.min(axis=0)) <= 3

    def span(flat):
        n = len(flat)
        idx = np.nonzero(~flat)[0]
        if len(idx) == 0:
            return 0, n
        return int(idx[0]), int(idx[-1]) + 1

    y0, y1 = span(rflat)
    x0, x1 = span(cflat)
    sub = a[y0:y1]
    x0b, x1b = span((sub.max(axis=0) - sub.min(axis=0)) <= 3)
    x0, x1 = max(x0, x0b), min(x1, x1b)
    if (y1 - y0) < 0.4 * H or (x1 - x0) < 0.4 * W or x1 <= x0 or y1 <= y0:
        return img_u8, (0, 0)
    if (H - (y1 - y0)) < min_trim * H and (W - (x1 - x0)) < min_trim * W:
        return img_u8, (0, 0)
    return img_u8[y0:y1, x0:x1], (y0, x0)


def to_gray_u8(img) -> np.ndarray:
    """Qualquer array (HxW, HxWx3, float 0..1 ou uint8) -> uint8 HxW."""
    a = np.asarray(img)
    if a.ndim == 3:
        a = a[..., :3].mean(-1) if a.shape[-1] >= 3 else a[..., 0]
    if a.dtype != np.uint8:
        a = a.astype(np.float32)
        if a.max() <= 1.0 + 1e-6:
            a = a * 255.0
        a = np.clip(a, 0, 255).astype(np.uint8)
    return a


def resize_f32(a: np.ndarray, size: int, resample=Image.BILINEAR) -> np.ndarray:
    """float32 HxW -> float32 size x size (PIL modo F; reducao com suporte ampliado = anti-alias)."""
    return np.asarray(Image.fromarray(np.ascontiguousarray(a, dtype=np.float32), mode="F").resize(
        (size, size), resample), dtype=np.float32)


def resize_mask(m: np.ndarray, shape: tuple[int, int]) -> np.ndarray:
    """mascara bool/uint8 -> bool com `shape` (H, W), vizinho mais proximo."""
    if m.shape == tuple(shape):
        return m.astype(bool)
    return np.asarray(Image.fromarray((m > 0).astype(np.uint8) * 255).resize((shape[1], shape[0]), Image.NEAREST)) > 127


def normalize_percentile(x: np.ndarray, p_lo: float = P_LO, p_hi: float = P_HI) -> np.ndarray:
    lo, hi = np.percentile(x, [p_lo, p_hi])
    if hi - lo < 1e-6:
        return np.zeros_like(x, dtype=np.float32)
    return np.clip((x - lo) / (hi - lo), 0.0, 1.0).astype(np.float32)


def preprocess(img, size: int = 512, crop: bool = True) -> tuple[np.ndarray, dict]:
    """Imagem -> (float32 size x size em [0,1], meta). `crop=False` quando o chamador ja recortou (app: analyze.py)."""
    g = to_gray_u8(img)
    meta = {"orig_shape": list(g.shape), "crop": [0, 0, g.shape[0], g.shape[1]]}
    if crop:
        g, (y0, x0) = autocrop(g)
        meta["crop"] = [y0, x0, g.shape[0], g.shape[1]]
    x = resize_f32(g.astype(np.float32) / 255.0, size)
    return normalize_percentile(x), meta


def to_input(x: np.ndarray) -> np.ndarray:
    """(S,S) -> (1,1,S,S) float32 contiguo (entrada do ONNX)."""
    return np.ascontiguousarray(x[None, None], dtype=np.float32)


def probs_to_masks(prob: np.ndarray, shape: tuple[int, int], channels: list[str], thr: float = 0.5,
                   largest: bool = True, keep_all: tuple[str, ...] = ("diaphragm",)) -> dict[str, np.ndarray]:
    """(C,S,S) probabilidades -> {canal: mascara bool `shape`} (limiar, maior componente exceto `keep_all`)."""
    from scipy import ndimage as ndi
    out: dict[str, np.ndarray] = {}
    for i, name in enumerate(channels):
        m = prob[i] > thr
        if not m.any():
            continue
        if largest and name not in keep_all:
            lab, n = ndi.label(m)
            if n > 1:
                cnt = np.bincount(lab.ravel())
                cnt[0] = 0
                m = lab == cnt.argmax()
        out[name] = resize_mask(m, shape)
    return out
