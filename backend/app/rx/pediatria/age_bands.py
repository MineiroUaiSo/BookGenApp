"""Regras de laudo por faixa etária para RX de tórax pediátrico (protótipo, PROVISÓRIO).

Valores de corte do ICT: ensino clássico de radiologia pediátrica (até ~0,60 em lactentes, ~0,55 em pré-escolares,
~0,50 depois), SEM citação primária verificada nesta sessão (PubMed sem retorno). Pendência P-CLIN-1 continua: o médico
dono precisa validar a tabela. Por isso todo veredito sai com `requires_physician_validation=True`.

Política de emissão baseada na MEDIDA (docs/research/rx_pediatria_validacao.md, n=35): a segmentação frontal já serve a
partir de ~5 anos (Dice coração 0,86-0,92; MAE do ICT 0,016) e não serve abaixo disso (pulmão 0,64-0,91; timo; sem
coração de referência < 4 anos). Logo: < 60 meses o ICT NÃO é emitido ("não avaliado nesta faixa").
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

ICT_MARGIN = 0.05   # incerteza do ICT de modelo (mesma de measure.ICT_INCERTEZA_VALOR)
MIN_MONTHS_FOR_ICT = 60

# (limite superior exclusivo em meses, nome, corte do ICT em PA/AP-erguido, acréscimo tolerado em AP/supino)
_BANDS = [
    (1, "neonato", 0.60, 0.05),
    (12, "lactente", 0.60, 0.05),
    (60, "pre-escolar", 0.55, 0.03),
    (144, "escolar", 0.50, 0.02),
    (216, "adolescente", 0.50, 0.0),
]


def band_of(age_months: float) -> str:
    if age_months is None or age_months < 0 or age_months >= 216:
        raise ValueError("idade fora de 0..215 meses")
    for hi, name, _, _ in _BANDS:
        if age_months < hi:
            return name
    raise AssertionError


def dataset_band(age_months: float) -> str:
    """Mesmas faixas de data/datasets/pediatria_rx (0-1a, 1-5a, 5-12a, 12-18a)."""
    if age_months < 12:
        return "0-1a"
    if age_months < 60:
        return "1-5a"
    if age_months < 144:
        return "5-12a"
    return "12-18a"


def ap_prior(age_months: float, declared_view: Optional[str] = None) -> tuple[str, str]:
    """Incidência provável. A declarada (DICOM/usuário) sempre vence. Sem ela: < 48 meses -> 'AP' (lactente deitado/no
    colo, quase sempre AP; no conjunto de 35, 11 de 12 imagens de 1-6 anos do Shenzhen (9 de 9 abaixo de 48 meses) trazem o marcador 'ap'
    gravado na imagem; os Montgomery de 4-5 anos são PA). Retorna (view, origem)."""
    if declared_view in ("PA", "AP"):
        return declared_view, "declarada"
    if age_months < 48:
        return "AP", "prior_idade"
    return "PA", "prior_idade"


@dataclass
class CtrVerdict:
    emit: bool                       # False = não mostrar ICT numérico/achado
    category: str                    # nao_avaliado | dentro_do_esperado | limitrofe | aumento_possivel
    threshold: Optional[float]
    view_used: Optional[str]
    view_origin: Optional[str]
    notes: list[str] = field(default_factory=list)
    requires_physician_validation: bool = True


def classify_ctr(ctr: Optional[float], age_months: float, declared_view: Optional[str] = None,
                 poor_inspiration: bool = False) -> CtrVerdict:
    band = band_of(age_months)
    view, vorig = ap_prior(age_months, declared_view)
    notes = [f"faixa etária: {band}; incidência considerada {view} ({vorig})"]
    if age_months < MIN_MONTHS_FOR_ICT:
        return CtrVerdict(False, "nao_avaliado", None, view, vorig,
                          notes + ["ICT não avaliado abaixo de 5 anos: segmentação sem validação (timo, AP supino)"])
    if ctr is None:
        return CtrVerdict(False, "nao_avaliado", None, view, vorig, notes + ["sem ICT medido"])
    _, _, base, ap_add = next(b for b in _BANDS if age_months < b[0])
    thr = base + (ap_add if view == "AP" else 0.0)
    if view == "AP":
        notes.append("AP magnifica a silhueta: corte elevado")
    if poor_inspiration:
        thr += 0.02
        notes.append("inspiração insuficiente: corte elevado em 0,02 e resultado só indicativo")
    if ctr > thr + ICT_MARGIN:
        cat = "aumento_possivel"
    elif ctr > thr - ICT_MARGIN:
        cat = "limitrofe"
    else:
        cat = "dentro_do_esperado"
    notes.append(f"ICT {ctr:.2f} vs corte {thr:.2f} ±{ICT_MARGIN:.2f} (incerteza do ICT de modelo)")
    return CtrVerdict(True, cat, round(thr, 3), view, vorig, notes)
