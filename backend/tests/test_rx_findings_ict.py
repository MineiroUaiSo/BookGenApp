"""R1: ICT de segmentacao heuristica nao gera achado. R6: bandas aprovadas pelo dono (PA 0,45-0,55 limitrofe)."""
import pytest

from app.rx.findings import study_findings
from app.schemas import BodyRegion, RXImageAnalysis, RXMeasurement, RXView, Structure


def _img(ict, origin="model", view=RXView.PA):
    st = [Structure(key="heart", label="coracao", category="heart_vessels", color="#fff", origin=origin)]
    ms = [RXMeasurement(key="cardiothoracic_ratio", label="ICT", value=ict, unit="")]
    return RXImageAnalysis(instance_id="i1", view=view, region=BodyRegion.CHEST, image_png_b64="", width=8,
                           height=8, structures=st, measurements=ms)


def _ict_codes(img):
    return [f for f in study_findings([img]) if f.code in ("rx.cardiomegaly", "rx.cardiothoracic_ratio_normal",
                                                            "rx.cardiothoracic_ratio_borderline")]


@pytest.mark.parametrize("ict", [0.62, 0.40])
def test_ict_heuristico_nao_gera_achado(ict):
    assert _ict_codes(_img(ict, origin="heuristic")) == []


def test_ict_sem_estrutura_heart_nao_gera_achado():
    img = _img(0.62)
    img.structures = []
    assert _ict_codes(img) == []


def test_ict_modelo_alto_pa_usa_rotulo_com_intervalo():
    fs = _ict_codes(_img(0.58))
    assert len(fs) == 1 and fs[0].code == "rx.cardiomegaly" and fs[0].severity == "abnormal"
    assert fs[0].label == "Sugere aumento da silhueta cardíaca (ICT 0,58 (0,53–0,63), acima de 0,55 em PA)"


def test_ict_modelo_baixo_nao_gera_achado_normal():
    """H1: ICT de modelo <= 0,50 tem incerteza (±0,05) e tende a subestimar: nao afirma coracao normal."""
    assert _ict_codes(_img(0.40)) == []


def test_ict_cxas_conta_como_modelo():
    assert len(_ict_codes(_img(0.62, origin="cxas"))) == 1


def test_nenhum_rotulo_contem_cardiomegalia_com_parentese():
    for origin in ("model", "heuristic"):
        for ict in (0.40, 0.49, 0.52, 0.55, 0.62):
            for view in (RXView.PA, RXView.AP):
                for f in study_findings([_img(ict, origin, view)]):
                    assert "Cardiomegalia (" not in f.label


def test_ict_049_modelo_cai_na_faixa_limitrofe():
    """D-C aprovada (2026-12-16): 0,45-0,55 em PA e limitrofe, com intervalo; nunca 'normal' nem 'exclui'."""
    fs = _ict_codes(_img(0.49))
    assert [f.code for f in fs] == ["rx.cardiothoracic_ratio_borderline"] and fs[0].severity == "borderline"
    assert "0,44–0,54" in fs[0].label and "normal" not in fs[0].label.lower() and "exclui" not in fs[0].label


def test_ict_ap_bandas_proprias():
    assert [f.code for f in _ict_codes(_img(0.58, view=RXView.AP))] == ["rx.cardiothoracic_ratio_borderline"]
    fs = _ict_codes(_img(0.62, view=RXView.AP))
    assert fs[0].code == "rx.cardiomegaly" and fs[0].severity == "borderline" and "0,60 em AP" in fs[0].label
