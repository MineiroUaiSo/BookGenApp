"""Filtros de realce visual para radiografia (numpy/scipy/scikit-image; sem torch).

Inspiração (só ideia, sem dependência nem código copiado): robocorp/example-x-ray-image-processing, `xray.py`
(Apache-2.0), que demonstra com `scipy.ndimage` bordas "tipo Canny" (`fourier_gaussian` + `prewitt`),
`gaussian_gradient_magnitude`, `gaussian_laplace` e Sobel, a partir do tutorial de raio-X do NumPy.
Diferenças deliberadas: aqui a suavização de Fourier é aplicada no domínio de frequência de verdade (FFT com
borda refletida), as saídas de borda são reescaladas por percentis 1-99,5 (não pelo máximo) e o sigma é dado em
pixels de uma imagem de 1024 px (escala com o tamanho real).

Realce VISUAL para estudo: não altera medidas nem segmentação, pode criar artefatos (halo, ruído) e não é evidência
diagnóstica. Nenhuma dica promete detecção.
"""
from __future__ import annotations

from typing import Optional

import numpy as np
from scipy import ndimage as ndi

REF_SIDE = 1024      # sigma é dado em pixels de uma imagem com este lado maior
MAX_SIDE = 2048      # acima disso: reduz, filtra e reamplia (tempo previsível)

AVISO = "Realce visual para estudo — não altera as medidas; pode gerar artefatos."


def _p(label: str, lo: float, hi: float, default: float, step: float) -> dict:
    return {"label": label, "min": lo, "max": hi, "default": default, "step": step}


# id, rótulo, dica (tooltip pt-BR), parâmetros {nome: faixa/padrão}. Espelho: frontend/src/features/rx/filters.ts
FILTERS: list[dict] = [
    {"id": "none", "label": "Original", "hint": "Imagem original", "params": {}},
    {"id": "clahe", "label": "Contraste local (CLAHE)",
     "hint": "Realça regiões de baixo contraste: retrocardíaco, bases, partes moles",
     "params": {"strength": _p("Intensidade", 0.5, 4.0, 1.0, 0.1)}},
    {"id": "unsharp", "label": "Nitidez (unsharp)",
     "hint": "Acentua contornos finos: trama vascular, linhas, borda de nódulo",
     "params": {"sigma": _p("Raio", 1.0, 8.0, 2.0, 0.5), "strength": _p("Intensidade", 0.5, 3.0, 1.5, 0.1)}},
    {"id": "edges", "label": "Bordas",
     "hint": "Bordas: linha pleural (pneumotórax), contorno das costelas e do diafragma",
     "params": {"sigma": _p("Suavização", 1.0, 6.0, 2.0, 0.5)}},
    {"id": "gradient", "label": "Gradiente",
     "hint": "Transições de densidade: cortical das costelas, silhueta cardíaca",
     "params": {"sigma": _p("Suavização", 1.0, 6.0, 2.0, 0.5)}},
    {"id": "log", "label": "Laplaciano (LoG)",
     "hint": "Estruturas arredondadas pequenas (nódulo, granuloma) e linhas finas",
     "params": {"sigma": _p("Escala", 1.0, 8.0, 3.0, 0.5)}},
    {"id": "sobel", "label": "Sobel",
     "hint": "Bordas sem suavização (corticais, traços de fratura); mais ruidoso", "params": {}},
    {"id": "invert", "label": "Negativo",
     "hint": "Negativo: alguns nódulos e linhas ficam mais evidentes", "params": {}},
    {"id": "bone", "label": "Janela óssea",
     "hint": "\"Janela óssea\": costelas, clavículas, coluna",
     "params": {"strength": _p("Intensidade", 0.5, 2.0, 1.0, 0.1)}},
    {"id": "soft", "label": "Partes moles",
     "hint": "Partes moles/parênquima: opacidades tênues", "params": {}},
]
FILTER_IDS: tuple[str, ...] = tuple(f["id"] for f in FILTERS)
_BY_ID = {f["id"]: f for f in FILTERS}
_SMOOTH = {"edges", "gradient", "log"}


def filter_specs() -> dict:
    return {"filters": FILTERS, "aviso": AVISO}


# ----------------------------------------------------------------- utilidades
def _to_gray_f(img: np.ndarray) -> np.ndarray:
    a = np.asarray(img)
    if a.ndim == 3:
        if a.shape[2] == 4:  # RGBA (webp/png): descarta alfa
            a = a[..., :3]
        if a.shape[2] >= 3:
            a = 0.299 * a[..., 0].astype(np.float32) + 0.587 * a[..., 1] + 0.114 * a[..., 2]
        else:
            a = a[..., 0]
    if a.ndim != 2:
        raise ValueError(f"imagem deve ser HxW ou HxWxC (recebido {a.shape})")
    return a.astype(np.float32)


def _rescale_pct(x: np.ndarray, lo_p: float = 1.0, hi_p: float = 99.5) -> np.ndarray:
    x = np.nan_to_num(x, nan=0.0, posinf=0.0, neginf=0.0)
    step = 2 if x.size > 1_000_000 else 1  # percentis numa subamostra: mesmo resultado prático, metade do tempo
    lo, hi = np.percentile(x[::step, ::step], [lo_p, hi_p])
    if not np.isfinite(hi - lo) or hi - lo < 1e-6:
        lo, hi = float(x.min()), float(x.max())
    if hi - lo < 1e-6:
        return np.zeros(x.shape, np.float32)
    return np.clip((x - lo) / (hi - lo), 0.0, 1.0).astype(np.float32)


def _window(x255: np.ndarray, lo_p: float, hi_p: float) -> np.ndarray:
    step = 2 if x255.size > 1_000_000 else 1
    lo, hi = np.percentile(x255[::step, ::step], [lo_p, hi_p])
    if hi - lo < 1e-6:
        return np.clip(x255 / 255.0, 0, 1).astype(np.float32)
    return np.clip((x255 - lo) / (hi - lo), 0.0, 1.0).astype(np.float32)


def _fourier_smooth(x: np.ndarray, sigma: float) -> np.ndarray:
    """Suavização gaussiana no domínio de Fourier (como no exemplo robocorp), com borda refletida para não
    'embrulhar' a borda oposta da imagem na FFT."""
    pad = int(np.ceil(3 * sigma)) + 1
    xp = np.pad(x, pad, mode="reflect")
    f = ndi.fourier_gaussian(np.fft.rfft2(xp), sigma=sigma, n=xp.shape[1])
    out = np.fft.irfft2(f, s=xp.shape)
    return out[pad:-pad, pad:-pad].astype(np.float32)


def _check(spec: dict, name: str, value: Optional[float]) -> Optional[float]:
    p = spec["params"].get(name)
    if value is None:
        return p["default"] if p else None
    if p is None:  # parâmetro que o filtro não usa: ignorado (o cliente pode mandar sempre)
        return None
    v = float(value)
    if not np.isfinite(v) or v < p["min"] - 1e-9 or v > p["max"] + 1e-9:
        raise ValueError(f"{name}={value} fora da faixa {p['min']}–{p['max']} do filtro '{spec['id']}'")
    return v


def _resize(x: np.ndarray, shape: tuple[int, int]) -> np.ndarray:
    from skimage.transform import resize

    return resize(x, shape, order=1, mode="reflect", anti_aliasing=x.shape[0] > shape[0],
                  preserve_range=True).astype(np.float32)


# ----------------------------------------------------------------- núcleo
def _run(name: str, x: np.ndarray, strength: Optional[float], sigma: Optional[float]) -> np.ndarray:
    """x: float32 0..255 (HxW). Devolve float 0..1."""
    scale = max(x.shape) / REF_SIDE
    sg = (sigma or 1.0) * scale
    if name == "invert":
        return 1.0 - x / 255.0
    if name == "clahe":
        from skimage.exposure import equalize_adapthist

        return equalize_adapthist(x / 255.0, clip_limit=0.01 * strength).astype(np.float32)
    if name == "unsharp":
        from skimage.filters import unsharp_mask

        return unsharp_mask(x / 255.0, radius=sg, amount=strength, preserve_range=True)
    if name == "edges":
        s = _fourier_smooth(x, sg)
        return _rescale_pct(np.hypot(ndi.prewitt(s, axis=0), ndi.prewitt(s, axis=1)))
    if name == "gradient":
        return _rescale_pct(ndi.gaussian_gradient_magnitude(x, sigma=sg))
    if name == "log":
        return _rescale_pct(-ndi.gaussian_laplace(x, sigma=sg))
    if name == "sobel":
        return _rescale_pct(np.hypot(ndi.sobel(x, axis=0), ndi.sobel(x, axis=1)))
    if name == "bone":
        from skimage.filters import unsharp_mask

        w = _window(x, 55.0, 99.7) ** 0.8
        return unsharp_mask(w, radius=1.5 * scale, amount=0.6 * strength, preserve_range=True)
    if name == "soft":
        from skimage.exposure import equalize_adapthist

        return equalize_adapthist(_window(x, 1.0, 80.0), clip_limit=0.008).astype(np.float32)
    raise ValueError(name)  # pragma: no cover (validado antes)


def apply_filter(img_u8: np.ndarray, name: str, strength: Optional[float] = None,
                 sigma: Optional[float] = None) -> np.ndarray:
    """Aplica o filtro `name` e devolve uint8 HxW com a mesma altura/largura (entrada colorida vira cinza).

    `sigma` em pixels de uma imagem de 1024 px (escalado por max(H,W)/1024). ValueError para nome ou parâmetro
    inválido."""
    spec = _BY_ID.get(name)
    if spec is None:
        raise ValueError(f"filtro desconhecido '{name}'; válidos: {', '.join(FILTER_IDS)}")
    strength = _check(spec, "strength", strength)
    sigma = _check(spec, "sigma", sigma)
    x = _to_gray_f(img_u8)
    if name == "none":
        return np.clip(np.rint(x), 0, 255).astype(np.uint8)
    H, W = x.shape
    # filtros de derivada suavizada com sigma >= 2 (na escala de 1024 px) rodam com lado <= 1024: a gaussiana já
    # removeu o detalhe mais fino que essa amostragem, e o custo cai ~4x em imagens de 2048 px.
    limit = REF_SIDE if (name in _SMOOTH and sigma is not None and sigma >= 2.0) else MAX_SIDE
    big = max(H, W) > limit
    if big:
        k = limit / max(H, W)
        x = _resize(x, (max(1, round(H * k)), max(1, round(W * k))))
    y = _run(name, x, strength, sigma)
    y = np.nan_to_num(np.asarray(y, np.float32), nan=0.0, posinf=1.0, neginf=0.0)
    if big:
        y = _resize(y, (H, W))
    return np.clip(np.rint(y * 255.0), 0, 255).astype(np.uint8)
