"""Correção de mediastino superior para crianças pequenas (timo) sobre máscaras de pulmão.

Problema medido em data/datasets/pediatria_rx (docs/research/repos_rx_pediatria.md): a PSPNet (treinada em adultos)
deixa o vão entre os pulmões estreito em todas as idades (~0,06-0,12 da largura torácica na metade superior), mas em
lactentes/pré-escolares o mediastino superior é largo (timo; referência ~0,20-0,45), e a máscara invade a sombra tímica.

Ideia adaptada (pTB_LungRegionExtractor, CC BY-NC-SA, só a ideia de regionalizar o tórax por modelo/template; nenhum
código copiado): recuar a borda MEDIAL de cada pulmão, só nas linhas do terço superior-médio, por uma fração da
largura torácica que depende da idade. Só a região superior é corrigida: abaixo dela a diferença contra as máscaras de
referência é convenção (referência exclui o pulmão retrocárdico) e não é erro do modelo.

Puro numpy, sem modelo. Não está ligado ao pipeline (ver docs/planning/patches/pediatria_hooks.patch).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import numpy as np

N_BANDS = 10          # faixas de altura do pulmão (0 = ápice)
TRIM_BANDS = 5        # só as 5 faixas superiores recebem correção; o resto fica intacto
YOUNG_MAX_MONTHS = 60  # abaixo de 5 anos (mesma fronteira da validação: 1-5 a)


def _bbox(m: np.ndarray):
    ys, xs = np.nonzero(m)
    return ys.min(), ys.max(), xs.min(), xs.max()


def _central_split(row: np.ndarray, x0: int, x1: int) -> float:
    """Coluna que separa os dois pulmões numa linha: centro do maior vão perto do meio, senão o meio do bbox."""
    mid = (x0 + x1) / 2.0
    W = x1 - x0 + 1
    c = row[x0:x1 + 1]
    best, best_c = 0, mid
    i = 0
    while i < len(c):
        if not c[i]:
            j = i
            while j < len(c) and not c[j]:
                j += 1
            cen = x0 + (i + j - 1) / 2.0
            if (j - i) > best and abs(cen - mid) < 0.25 * W:
                best, best_c = j - i, cen
            i = j
        else:
            i += 1
    return best_c


def gap_profile(lungs: np.ndarray, n_bands: int = N_BANDS) -> list[float]:
    """Vão mediastinal (fração da largura do bbox pulmonar) por faixa de altura. 0 quando os pulmões se tocam."""
    if not lungs.any():
        return [0.0] * n_bands
    y0, y1, x0, x1 = _bbox(lungs)
    W = x1 - x0 + 1
    out = []
    for b in range(n_bands):
        ya = int(y0 + (y1 - y0) * b / n_bands)
        yb = int(y0 + (y1 - y0) * (b + 1) / n_bands)
        col = lungs[ya:yb + 1].any(axis=0)
        c = col[x0:x1 + 1]
        g, i = 0, 0
        while i < len(c):
            if not c[i]:
                j = i
                while j < len(c) and not c[j]:
                    j += 1
                if abs(i + (j - i) / 2 - W / 2) < 0.25 * W:
                    g = max(g, j - i)
                i = j
            else:
                i += 1
        out.append(g / W)
    return out


@dataclass
class TrimResult:
    mask: np.ndarray
    applied: bool
    shifts: list[float] = field(default_factory=list)   # recuo por pulmão, fração da largura, por faixa
    reason: str = ""


def trim_upper_mediastinum(lungs: np.ndarray, age_months: Optional[float], shifts: Optional[list[float]] = None) -> TrimResult:
    """Recua a borda medial de cada pulmão nas faixas superiores. `shifts` = recuo por pulmão (fração da largura) por
    faixa 0..TRIM_BANDS-1; default = DEFAULT_SHIFTS. Fora da faixa etária (>= 60 meses ou idade desconhecida) devolve a
    máscara intacta: o ajuste foi feito só em < 5 anos."""
    lungs = lungs.astype(bool)
    if age_months is None or age_months >= YOUNG_MAX_MONTHS or not lungs.any():
        return TrimResult(lungs, False, [], "fora da faixa etária (>= 5 anos) ou sem idade/máscara: sem correção")
    sh = list(DEFAULT_SHIFTS if shifts is None else shifts)
    y0, y1, x0, x1 = _bbox(lungs)
    W = x1 - x0 + 1
    Hh = y1 - y0 + 1
    centers = (np.arange(TRIM_BANDS) + 0.5) / N_BANDS            # posição relativa do centro de cada faixa
    out = lungs.copy()
    for y in range(y0, y1 + 1):
        rel = (y - y0 + 0.5) / Hh
        if rel >= TRIM_BANDS / N_BANDS:
            continue
        s = float(np.interp(rel, centers, sh[:TRIM_BANDS], right=0.0))   # taper até 0 no fim da região
        px = int(round(s * W))
        if px <= 0:
            continue
        row = lungs[y]
        if not row.any():
            continue
        cx = _central_split(row, x0, x1)
        left = np.nonzero(row[:int(np.ceil(cx))])[0]
        right = np.nonzero(row[int(np.ceil(cx)):])[0] + int(np.ceil(cx))
        if len(left):
            out[y, max(left.max() - px + 1, 0):left.max() + 1] = False
        if len(right):
            out[y, right.min():right.min() + px] = False
    return TrimResult(out, True, sh[:TRIM_BANDS])


def fit_shifts(pairs: list[tuple[np.ndarray, np.ndarray]]) -> list[float]:
    """Ajuste: mediana, por faixa superior, do déficit de vão (referência - previsto)/2, truncado em [0, 0.2].
    `pairs` = [(máscara_prevista_união, máscara_referência_união), ...]. Sem otimização de Dice: só uma estatística."""
    d = []
    for pred, gt in pairs:
        gp, pp = gap_profile(gt), gap_profile(pred)
        d.append([(gp[b] - pp[b]) / 2.0 for b in range(TRIM_BANDS)])
    med = np.median(np.array(d), axis=0) if d else np.zeros(TRIM_BANDS)
    return [float(np.clip(x, 0.0, 0.2)) for x in med]


def upper_mediastinal_widening(lungs: np.ndarray) -> Optional[float]:
    """Índice de alargamento mediastinal superior: vão médio das 3 faixas superiores. ATENÇÃO: sobre máscara de modelo
    quase não varia com a idade (medido), então serve só com máscara melhor (ex.: CXAS) ou corrigida; não usar como
    achado isolado."""
    if not lungs.any():
        return None
    g = gap_profile(lungs)
    return float(np.mean(g[:3]))


# Mediana do déficit de vão/2 em 10 crianças < 5 anos (proto/ped_eval.py, "shifts_all_young"). N minúsculo: provisório.
DEFAULT_SHIFTS: list[float] = [0.037, 0.045, 0.062, 0.104, 0.125]
