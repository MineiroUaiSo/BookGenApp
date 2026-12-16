"""Fantomas sinteticos com mascaras de referencia: SO para o modo fumaca/testes (nao tem valor clinico)."""
from __future__ import annotations

import zlib

import numpy as np

from .config import FRONTAL_NC, PERFIL


def _ell(shape, cy, cx, ry, rx):
    yy, xx = np.ogrid[:shape[0], :shape[1]]
    return ((yy - cy) / max(ry, 1e-3)) ** 2 + ((xx - cx) / max(rx, 1e-3)) ** 2 <= 1.0


def _rect(shape, y0, y1, x0, x1):
    m = np.zeros(shape, bool)
    m[int(y0):int(y1), int(x0):int(x1)] = True
    return m


def frontal_phantom(size: int = 128, seed: int = 0) -> tuple[np.ndarray, dict[str, np.ndarray]]:
    r = np.random.default_rng(seed)
    S = (size, size)
    j = lambda a, s=0.03: a + r.normal(0, s)  # noqa: E731
    cx = size * j(0.5, 0.02)
    lung_ry, lung_rx = size * j(0.30), size * j(0.14, 0.015)
    ly = size * j(0.42)
    rl = _ell(S, ly, cx - size * 0.22, lung_ry, lung_rx)     # direita do paciente = esquerda da imagem
    ll = _ell(S, ly, cx + size * 0.22, lung_ry, lung_rx)
    heart = _ell(S, size * j(0.58), cx + size * 0.06, size * j(0.12, 0.015), size * j(0.13, 0.015))
    spine = _rect(S, size * 0.1, size * 0.92, cx - size * 0.035, cx + size * 0.035)
    trachea = _rect(S, size * 0.1, size * 0.34, cx - size * 0.018, cx + size * 0.018)
    aorta = _ell(S, size * 0.40, cx + size * 0.05, size * 0.07, size * 0.045)
    diaph = _rect(S, size * 0.70, size * 0.76, cx - size * 0.36, cx + size * 0.36) & (rl | ll | _ell(S, size * .78, cx, size * .10, size * .38))
    rcl = _rect(S, size * 0.12, size * 0.15, cx - size * 0.38, cx - size * 0.06)
    lcl = _rect(S, size * 0.12, size * 0.15, cx + size * 0.06, cx + size * 0.38)
    masks = {"right_lung": rl, "left_lung": ll, "heart": heart, "right_clavicle": rcl, "left_clavicle": lcl,
             "trachea": trachea, "aorta": aorta, "spine": spine, "diaphragm": diaph}
    img = np.full(S, 0.55, np.float32)
    img[_ell(S, size * 0.5, cx, size * 0.46, size * 0.44) == False] = 0.15  # noqa: E712 (corpo)
    for k, v in (("right_lung", -0.28), ("left_lung", -0.28), ("heart", 0.22), ("spine", 0.18), ("trachea", -0.2),
                 ("aorta", 0.15), ("right_clavicle", 0.2), ("left_clavicle", 0.2)):
        img[masks[k]] += v
    img += r.normal(0, 0.02, S).astype(np.float32)
    return np.clip(img, 0, 1), masks


def perfil_phantom(size: int = 128, seed: int = 0) -> tuple[np.ndarray, dict[str, np.ndarray]]:
    r = np.random.default_rng(seed)
    S = (size, size)
    j = lambda a, s=0.03: a + r.normal(0, s)  # noqa: E731
    post_right = bool(r.integers(0, 2))
    lung = _ell(S, size * j(0.42), size * 0.5, size * j(0.30), size * j(0.20, 0.02))
    heart = _ell(S, size * j(0.60), size * j(0.40, 0.02), size * 0.13, size * 0.12)
    spine = _rect(S, size * 0.08, size * 0.92, size * 0.80, size * 0.88)
    sternum = _rect(S, size * 0.20, size * 0.62, size * 0.14, size * 0.19)
    trachea = _rect(S, size * 0.08, size * 0.36, size * 0.52, size * 0.58)
    aorta = _ell(S, size * 0.42, size * 0.60, size * 0.20, size * 0.06)
    diaph = _rect(S, size * 0.74, size * 0.80, size * 0.2, size * 0.8)
    masks = {"heart": heart, "spine": spine, "sternum": sternum, "trachea": trachea, "aorta": aorta,
             "lung_field": lung, "diaphragm": diaph}
    img = np.full(S, 0.6, np.float32)
    img[lung] -= 0.3
    for k, v in (("heart", 0.2), ("spine", 0.2), ("sternum", 0.15), ("trachea", -0.2), ("aorta", 0.1)):
        img[masks[k]] += v
    img += r.normal(0, 0.02, S).astype(np.float32)
    if not post_right:
        img = img[:, ::-1].copy()
        masks = {k: v[:, ::-1].copy() for k, v in masks.items()}
    return np.clip(img, 0, 1), masks


def make_samples(task: str, n: int, size: int = 128, seed: int = 0, channels=None):
    """Lista de (id, img float32 [0,1], {canal: bool}). Canais fora do fantoma (preset estendido) viram elipses
    deterministicas por nome (so para exercitar o pipeline)."""
    ch = list(channels) if channels else (PERFIL if task == "perfil" else (FRONTAL_NC if task == "frontal-nc" else FRONTAL_NC[:5]))
    gen = perfil_phantom if task == "perfil" else frontal_phantom
    out = []
    for i in range(n):
        img, m = gen(size, seed * 10_000 + i)
        mm = {}
        for k in ch:
            if k in m:
                mm[k] = m[k]
            else:
                h = zlib.crc32(k.encode())
                mm[k] = _ell((size, size), size * (0.2 + 0.6 * ((h >> 3) % 100) / 100), size * (0.2 + 0.6 * ((h >> 11) % 100) / 100),
                             size * 0.05, size * 0.05)
        out.append((f"synthetic_{task}_{i:04d}", img, mm))
    return out
