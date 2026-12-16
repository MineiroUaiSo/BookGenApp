"""Aumentos (cv2 + numpy; semente por amostra). Geometricos, fotometricos, degradacao de impressao/foto e oclusoes.

Todos com probabilidade; `strength` escala probabilidades e intensidades (0 = nada). A imagem de entrada e a CRUA
(autocrop + resize, ainda sem normalizar); a normalizacao por percentis acontece DEPOIS, como na inferencia.
Flip horizontal: livre no perfil; no frontal desligado por padrao (se ligado, troca os canais D/E: config.FLIP_SWAP).
"""
from __future__ import annotations

import cv2
import numpy as np

from .config import FLIP_SWAP

cv2.setNumThreads(0)


def _affine(img, masks, rng, s):
    h, w = img.shape
    if rng.random() > 0.9 * min(1.0, s + 0.1):
        return img, masks
    ang = rng.uniform(-15, 15) * s
    if rng.random() < 0.02 * s:
        ang += rng.choice([90, 180, 270])
    sc = float(np.exp(rng.uniform(np.log(0.75), np.log(1.25)) * s))
    tx, ty = rng.uniform(-0.10, 0.10, 2) * s * np.array([w, h])
    M = cv2.getRotationMatrix2D((w / 2 + 0.0, h / 2 + 0.0), ang, sc)
    M[:, 2] += (tx, ty)
    bv = float(rng.choice([0.0, 1.0, img.mean()], p=[0.6, 0.1, 0.3]))   # padding preto, branco ou medio
    img = cv2.warpAffine(img, M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=bv)
    masks = np.stack([cv2.warpAffine(m, M, (w, h), flags=cv2.INTER_NEAREST, borderMode=cv2.BORDER_CONSTANT,
                                     borderValue=0) for m in masks]) if len(masks) else masks
    return img, masks


def _perspective(img, masks, rng, s):
    if rng.random() > 0.2 * s:
        return img, masks
    h, w = img.shape
    d = rng.uniform(0.02, 0.07) * s
    src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    dst = (src + rng.uniform(-d, d, (4, 2)) * np.array([w, h])).astype(np.float32)
    P = cv2.getPerspectiveTransform(src, dst)
    img = cv2.warpPerspective(img, P, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    masks = np.stack([cv2.warpPerspective(m, P, (w, h), flags=cv2.INTER_NEAREST, borderValue=0) for m in masks])
    return img, masks


def _crop_zoom(img, masks, rng, s):
    if rng.random() > 0.15 * s:
        return img, masks
    h, w = img.shape
    f = rng.uniform(0.75, 0.95)
    ch, cw = int(h * f), int(w * f)
    y0, x0 = rng.integers(0, h - ch + 1), rng.integers(0, w - cw + 1)
    img = cv2.resize(img[y0:y0 + ch, x0:x0 + cw], (w, h), interpolation=cv2.INTER_LINEAR)
    masks = np.stack([cv2.resize(m[y0:y0 + ch, x0:x0 + cw], (w, h), interpolation=cv2.INTER_NEAREST) for m in masks])
    return img, masks


def _flip(img, masks, channels, rng, view, frontal_flip=False):
    """Perfil: flip livre. Frontal: DESLIGADO por padrao (o flip cria pacientes 'espelhados', com coracao a direita da
    imagem, que contradizem a convencao do app); `frontal_flip=True` troca os canais D/E."""
    if view == "frontal" and not frontal_flip:
        return img, masks, channels
    if rng.random() > 0.5:
        return img, masks, channels
    img = img[:, ::-1]
    masks = masks[:, :, ::-1]
    if view == "frontal":            # D/E trocam: remapear os canais (nao ha flip "gratis" no frontal)
        order = [channels.index(FLIP_SWAP.get(c, c)) if FLIP_SWAP.get(c, c) in channels else i
                 for i, c in enumerate(channels)]
        masks = masks[order]
    return np.ascontiguousarray(img), np.ascontiguousarray(masks), channels


# ----------------------------------------------------------------------------- fotometricos
def _photometric(img, rng, s, p_invert, ref_pool):
    if rng.random() < 0.5 * s:
        img = np.clip(img, 0, 1) ** float(np.exp(rng.uniform(np.log(0.5), np.log(2.0))))
    if rng.random() < 0.6 * s:
        c, b = rng.uniform(0.6, 1.5), rng.uniform(-0.15, 0.15)
        img = np.clip((img - 0.5) * (1 + (c - 1) * s) + 0.5 + b * s, 0, 1)
    if rng.random() < 0.25 * s:
        u8 = (np.clip(img, 0, 1) * 255).astype(np.uint8)
        cl = cv2.createCLAHE(clipLimit=float(rng.uniform(1.5, 4.0)), tileGridSize=(8, 8))
        img = cl.apply(u8).astype(np.float32) / 255.0
    if rng.random() < 0.15 * s:     # equalizacao de histograma
        u8 = (np.clip(img, 0, 1) * 255).astype(np.uint8)
        img = cv2.equalizeHist(u8).astype(np.float32) / 255.0
    if rng.random() < 0.3 * s:      # janela aleatoria (simula wc/ww)
        lo = rng.uniform(0.0, 0.25)
        hi = rng.uniform(0.7, 1.0)
        img = np.clip((img - lo) / max(hi - lo, 0.2), 0, 1)
    if ref_pool is not None and len(ref_pool) and rng.random() < 0.3 * s:   # ponte sintetico->real
        img = _hist_match(img, ref_pool[int(rng.integers(0, len(ref_pool)))])
    if rng.random() < 0.2 * s:      # vinheta
        h, w = img.shape
        yy, xx = np.mgrid[:h, :w].astype(np.float32)
        d = np.sqrt(((yy - h / 2) / (h / 2)) ** 2 + ((xx - w / 2) / (w / 2)) ** 2)
        img = img * (1 - rng.uniform(0.1, 0.5) * np.clip(d - 0.3, 0, 1))
    if rng.random() < p_invert * max(s, 0.0):     # inversao de polaridade (MONOCHROME1)
        img = 1.0 - img
    return np.clip(img, 0, 1).astype(np.float32)


def _hist_match(img, ref):
    """Histogram matching (numpy) de `img` para a distribuicao de `ref` (ambos float [0,1])."""
    s_vals, s_idx, s_cnt = np.unique(img.ravel(), return_inverse=True, return_counts=True)
    r_vals, r_cnt = np.unique(ref.ravel(), return_counts=True)
    s_q = np.cumsum(s_cnt).astype(np.float64) / img.size
    r_q = np.cumsum(r_cnt).astype(np.float64) / ref.size
    return np.interp(s_q, r_q, r_vals)[s_idx].reshape(img.shape).astype(np.float32)


# ----------------------------------------------------------------------------- degradacao (impressao / foto / baixa res)
def _degrade(img, rng, s):
    h, w = img.shape
    if rng.random() < 0.25 * s:     # baixa resolucao / miniatura
        k = int(rng.choice([128, 192, 256]))
        small = cv2.resize(img, (k, k), interpolation=cv2.INTER_AREA)
        img = cv2.resize(small, (w, h), interpolation=cv2.INTER_LINEAR)
    if rng.random() < 0.3 * s:      # JPEG q 20-60
        q = int(rng.integers(20, 61))
        ok, buf = cv2.imencode(".jpg", (np.clip(img, 0, 1) * 255).astype(np.uint8), [cv2.IMWRITE_JPEG_QUALITY, q])
        if ok:
            img = cv2.imdecode(buf, cv2.IMREAD_GRAYSCALE).astype(np.float32) / 255.0
    if rng.random() < 0.25 * s:     # borrao gaussiano
        img = cv2.GaussianBlur(img, (0, 0), float(rng.uniform(0.6, 2.5)))
    if rng.random() < 0.1 * s:      # borrao de movimento
        k = int(rng.integers(5, 15))
        ker = np.zeros((k, k), np.float32)
        ker[k // 2, :] = 1.0 / k
        M = cv2.getRotationMatrix2D((k / 2 - 0.5, k / 2 - 0.5), float(rng.uniform(0, 180)), 1.0)
        ker = cv2.warpAffine(ker, M, (k, k))
        img = cv2.filter2D(img, -1, ker / max(ker.sum(), 1e-6))
    if rng.random() < 0.3 * s:      # ruido gaussiano / Poisson
        if rng.random() < 0.5:
            img = img + rng.normal(0, rng.uniform(0.01, 0.06), img.shape).astype(np.float32)
        else:
            lam = rng.uniform(80, 400)
            img = rng.poisson(np.clip(img, 0, 1) * lam).astype(np.float32) / lam
    if rng.random() < 0.12 * s:     # meio-tom / moire (impressao)
        yy, xx = np.mgrid[:h, :w].astype(np.float32)
        f = rng.uniform(0.15, 0.6)
        th = rng.uniform(0, np.pi)
        pat = np.sin(2 * np.pi * f * (xx * np.cos(th) + yy * np.sin(th)) / 4.0) * np.sin(
            2 * np.pi * f * (xx * np.sin(th) - yy * np.cos(th)) / 4.0)
        img = img + rng.uniform(0.03, 0.1) * pat
    if rng.random() < 0.2 * s:      # gradiente de iluminacao / reflexo (foto de filme)
        yy, xx = np.mgrid[:h, :w].astype(np.float32)
        th = rng.uniform(0, 2 * np.pi)
        g = (xx * np.cos(th) + yy * np.sin(th)) / max(h, w)
        img = img + rng.uniform(-0.25, 0.25) * g
        if rng.random() < 0.4:      # faixa de brilho
            c, wd = rng.uniform(0, 1), rng.uniform(0.03, 0.12)
            img = img + rng.uniform(0.1, 0.3) * np.exp(-(((g - c + 0.5) / wd) ** 2))
    if rng.random() < 0.1 * s:      # bandas
        rows = rng.integers(0, h, int(rng.integers(1, 4)))
        for y in rows:
            img[y:y + int(rng.integers(1, 4))] += rng.uniform(-0.15, 0.15)
    return np.clip(img, 0, 1).astype(np.float32)


# ----------------------------------------------------------------------------- oclusoes
def _occlude(img, rng, s):
    h, w = img.shape
    u = (np.clip(img, 0, 1) * 255).astype(np.uint8)
    val = int(rng.choice([0, 255]))
    if rng.random() < 0.35 * s:     # texto / marcadores D/E/L/R
        txt = str(rng.choice(["L", "R", "D", "E", "LT", "PA", "AP", "LAT"]))
        org = (int(rng.integers(0, max(w - 40, 1))), int(rng.integers(20, max(h // 4, 21))))
        cv2.putText(u, txt, org, cv2.FONT_HERSHEY_SIMPLEX, float(rng.uniform(0.6, 1.6)) * h / 512, val,
                    int(rng.integers(1, 4)))
    if rng.random() < 0.1 * s:      # seta
        p0 = (int(rng.integers(0, w)), int(rng.integers(0, h)))
        p1 = (int(np.clip(p0[0] + rng.integers(-60, 60), 0, w - 1)), int(np.clip(p0[1] + rng.integers(-60, 60), 0, h - 1)))
        cv2.arrowedLine(u, p0, p1, val, 2)
    if rng.random() < 0.1 * s:      # retangulo (tarja de anonimizacao), tamanhos relativos a imagem
        bw, bh = max(2, int(w * rng.uniform(0.07, 0.33))), max(2, int(h * rng.uniform(0.015, 0.07)))
        x0, y0 = int(rng.integers(0, max(w - bw, 1))), int(rng.integers(0, max(h // 6, 1)))
        cv2.rectangle(u, (x0, y0), (min(w - 1, x0 + bw), min(h - 1, y0 + bh)), 0, -1)
    if rng.random() < 0.08 * s:     # fios / eletrodos (linhas finas claras)
        for _ in range(int(rng.integers(1, 4))):
            p0 = (int(rng.integers(0, w)), 0)
            p1 = (int(np.clip(p0[0] + rng.integers(-w // 3, w // 3), 0, w - 1)), int(rng.integers(h // 3, h)))
            cv2.line(u, p0, p1, 255, int(rng.integers(1, 3)))
    if rng.random() < 0.12 * s:     # colimacao (bordas pretas/brancas)
        f = rng.uniform(0.02, 0.12)
        v = int(rng.choice([0, 255]))
        t = int(f * h)
        u[:t] = v if rng.random() < 0.5 else u[:t]
        u[-t:] = v if rng.random() < 0.5 else u[-t:]
        t = int(f * w)
        u[:, :t] = v if rng.random() < 0.5 else u[:, :t]
        u[:, -t:] = v if rng.random() < 0.5 else u[:, -t:]
    return u.astype(np.float32) / 255.0


def augment(img: np.ndarray, masks: np.ndarray, channels: list[str], rng: np.random.Generator, *,
            view: str = "frontal", strength: float = 1.0, p_invert: float = 0.1, ref_pool=None,
            frontal_flip: bool = False):
    """img (H,W) float32 [0,1] crua; masks (C,H,W) uint8. Devolve (img, masks) com o mesmo formato."""
    s = float(strength)
    if s <= 0:
        return img, masks
    img, masks, _ = _flip(img, masks, channels, rng, view, frontal_flip)
    img, masks = _affine(img, masks, rng, s)
    img, masks = _perspective(img, masks, rng, s)
    img, masks = _crop_zoom(img, masks, rng, s)
    img = _photometric(img, rng, s, p_invert, ref_pool)
    img = _degrade(img, rng, s)
    img = _occlude(img, rng, s)
    return np.clip(img, 0, 1).astype(np.float32), (masks > 0).astype(np.uint8)
