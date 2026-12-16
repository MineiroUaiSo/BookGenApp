"""Protótipos pediátricos (app/rx/pediatria): faixas etárias/ICT, incidência por idade e recuo mediastinal."""
import numpy as np
import pytest

from app.rx.pediatria import age_bands as AB
from app.rx.pediatria import thymus as T


def _lungs(gap=10, h=100, w=100):
    m = np.zeros((h, w), bool)
    c = w // 2
    m[5:95, 5:c - gap // 2] = True
    m[5:95, c + gap // 2:w - 5] = True
    return m


@pytest.mark.parametrize("months,band", [(0, "neonato"), (6, "lactente"), (30, "pre-escolar"), (100, "escolar"), (200, "adolescente")])
def test_band_of(months, band):
    assert AB.band_of(months) == band


def test_band_of_fora_de_faixa():
    with pytest.raises(ValueError):
        AB.band_of(216)


def test_ict_nao_emitido_abaixo_de_5_anos():
    v = AB.classify_ctr(0.45, 24, "PA")
    assert not v.emit and v.category == "nao_avaliado" and v.requires_physician_validation


def test_ict_ap_eleva_corte_e_declarada_vence():
    pa = AB.classify_ctr(0.55, 100, "PA")
    ap = AB.classify_ctr(0.55, 100, "AP")
    assert ap.threshold > pa.threshold and ap.view_origin == "declarada"


def test_ict_categorias():
    assert AB.classify_ctr(0.40, 200, "PA").category == "dentro_do_esperado"
    assert AB.classify_ctr(0.50, 200, "PA").category == "limitrofe"
    assert AB.classify_ctr(0.60, 200, "PA").category == "aumento_possivel"
    assert AB.classify_ctr(None, 200, "PA").category == "nao_avaliado"


def test_inspiracao_ruim_eleva_corte():
    assert AB.classify_ctr(0.5, 200, "PA", poor_inspiration=True).threshold == pytest.approx(0.52)


def test_ap_prior():
    assert AB.ap_prior(12) == ("AP", "prior_idade")
    assert AB.ap_prior(100) == ("PA", "prior_idade")
    assert AB.ap_prior(12, "PA") == ("PA", "declarada")


def test_dataset_band():
    assert [AB.dataset_band(m) for m in (0, 12, 59, 60, 143, 144, 215)] == ["0-1a", "1-5a", "1-5a", "5-12a", "5-12a", "12-18a", "12-18a"]


def test_trim_so_em_menores_de_5_anos():
    m = _lungs()
    assert not T.trim_upper_mediastinum(m, 100).applied
    assert not T.trim_upper_mediastinum(m, None).applied
    assert (T.trim_upper_mediastinum(m, 100).mask == m).all()


def test_trim_alarga_vao_superior_e_preserva_inferior():
    m = _lungs()
    r = T.trim_upper_mediastinum(m, 12, [0.10] * 5)
    assert r.applied
    g0, g1 = T.gap_profile(m), T.gap_profile(r.mask)
    assert g1[1] > g0[1] + 0.1                 # vão superior cresceu
    assert g1[8] == pytest.approx(g0[8])       # faixa inferior intacta
    assert (r.mask & ~m).sum() == 0            # só remove pixels, nunca cria


def test_trim_simetrico_e_sem_efeito_com_shift_zero():
    m = _lungs()
    r = T.trim_upper_mediastinum(m, 12, [0.0] * 5).mask
    assert (r == m).all()
    r2 = T.trim_upper_mediastinum(m, 12, [0.1] * 5).mask
    assert abs(int(r2[:, :50].sum()) - int(r2[:, 50:].sum())) <= 1 * m.shape[0]


def test_fit_shifts_recupera_deficit():
    gt = _lungs(gap=40)
    pred = _lungs(gap=10)
    sh = T.fit_shifts([(pred, gt)] * 3)
    assert all(0.10 <= s <= 0.20 for s in sh[:3])   # (0,40-0,10)/2 = 0,15 em largura 90


def test_mascara_vazia():
    z = np.zeros((50, 50), bool)
    assert not T.trim_upper_mediastinum(z, 12).applied
    assert T.upper_mediastinal_widening(z) is None
