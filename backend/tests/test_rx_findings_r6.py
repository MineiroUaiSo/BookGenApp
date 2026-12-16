"""R6 lote B: 'possível' alert zone, opacity-group merge, ICT bands behind a flag, B0 cache folds (no models)."""
import pytest

from app.rx import calibration as CAL
from app.rx import findings as F
from bench import rx_round2 as R2
from bench import rx_rules_eval as E

CURVE = {"Effusion": {"x": [0.0, 0.2, 0.3, 0.6, 1.0], "y": [0.0, 0.05, 0.1, 0.5, 1.0],
                      "raw_low": 0.2, "raw_possible": 0.45, "raw_high": 0.6, "p_low": 0.05, "p_high": 0.5},
         "Consolidation": {"x": [0.0, 1.0], "y": [0.0, 1.0], "raw_low": 0.2, "raw_possible": 0.4, "raw_high": 0.6},
         "Lung Opacity": {"x": [0.0, 1.0], "y": [0.0, 1.0], "raw_low": 0.2, "raw_possible": 0.4, "raw_high": 0.6}}


@pytest.fixture
def calib(monkeypatch):
    monkeypatch.setattr(CAL, "_CALIB", {k: dict(v) for k, v in CURVE.items()})
    monkeypatch.setattr(F, "_TUNING", {"default": 0.65, "thresholds": {}})


def _row(scores=None, ctr=None, view="PA", quality=None):
    meas = {"cardiothoracic_ratio": ctr} if ctr is not None else {}
    return {"view": view, "region": "chest", "meas": meas, "structs": {"right_lung": "model", "heart": "model"},
            "quality": quality or {}, "scores": scores or {}}


def _codes(row):
    return {f.code: f for f in F.study_findings([E.image_ns(row)])}


@pytest.mark.parametrize("score,z", [(0.1, "nao_sugerido"), (0.3, "indeterminado"), (0.5, "possivel"), (0.7, "sugestivo")])
def test_possible_zone_between_indeterminate_and_suggestive(calib, score, z):
    assert CAL.zone("Effusion", score) == z


def test_file_without_possible_cut_keeps_three_zones(monkeypatch):
    e = {k: v for k, v in CURVE["Effusion"].items() if k != "raw_possible"}
    monkeypatch.setattr(CAL, "_CALIB", {"Effusion": e})
    assert CAL.zone("Effusion", 0.5) == "indeterminado" and CAL.zone("Effusion", 0.7) == "sugestivo"


def test_possible_finding_label_and_probability(calib):
    fs = _codes(_row({"Effusion": 0.5}))
    assert "rx.model.effusion" not in fs                       # R6 (dono): 'possível' é observação, código próprio
    f = fs["rx.model_possible.effusion"]
    assert f.label.startswith("Possível derrame pleural") and "%" in f.label and f.severity == "borderline"
    assert "observação" in f.label and F.is_observation(f) and not F.is_alert(f)
    assert f.confidence <= 0.45
    g = _codes(_row({"Effusion": 0.7}))["rx.model.effusion"]
    assert g.label.startswith("Sugestivo de derrame pleural") and F.is_alert(g)


def test_opacity_group_shows_only_the_strongest(calib):
    fs = _codes(_row({"Consolidation": 0.7, "Lung Opacity": 0.5}))
    assert "rx.model.consolidation" in fs and "rx.model.lung_opacity" not in fs
    assert any("opacidade pulmonar" in e for e in fs["rx.model.consolidation"].evidence)


def test_ctr_bands_pa_ap_with_interval(calib):
    assert not _codes(_row(ctr=0.44))
    f = _codes(_row(ctr=0.47))["rx.cardiothoracic_ratio_borderline"]
    assert "ICT 0,47 (0,42–0,52)" in f.label and f.severity == "borderline"
    assert f.label.startswith("Observação") and not F.is_alert(f)          # R6 (dono): limítrofe = observação
    g = _codes(_row(ctr=0.56))["rx.cardiomegaly"]
    assert g.severity == "abnormal" and F.is_alert(g)
    ap = _codes(_row(ctr=0.58, view="AP"))
    assert "rx.cardiothoracic_ratio_borderline" in ap and "rx.cardiomegaly" not in ap
    assert _codes(_row(ctr=0.62, view="AP"))["rx.cardiomegaly"].severity == "borderline"


def test_ctr_interval_widens_with_technique_and_obscured_borders(calib):
    bad = {"rotação": "possível rotação (assimetria 0.4)"}
    f = _codes(_row(ctr=0.56, quality=bad))["rx.cardiomegaly"]
    assert f.severity == "borderline" and "(0,49–0,63)" in f.label          # h 0,05 + 0,02
    g = _codes(_row({"Effusion": 0.7}, ctr=0.56, quality=bad))              # técnica + bordas: alarga só uma vez
    assert "(0,49–0,63)" in g["rx.cardiomegaly"].label and g["rx.cardiomegaly"].severity == "borderline"
    h = _codes(_row({"Effusion": 0.7}, ctr=0.56))["rx.cardiomegaly"]       # derrame 'sugestivo' obscurece bordas
    assert "(0,49–0,63)" in h.label and h.severity == "borderline"


def test_ctr_texts_never_say_normal_or_exclui(calib):
    for v in (0.30, 0.47, 0.52, 0.58, 0.65):
        for view in ("PA", "AP"):
            for f in _codes(_row(ctr=v, view=view)).values():
                assert "normal" not in f.label.lower() and "exclui" not in f.label


def _ped(ctr, age, view="PA", declared=True):
    r = _row(ctr=ctr, view=view)
    r["quality"] = {"incidência": f"{view} (tag DICOM)" if declared else f"{view} (estimada)"}
    ns = E.image_ns(r)
    ns.age_months = age
    return {f.code: f for f in F.study_findings([ns])}


def test_pediatric_ctr_only_from_60_months_and_declared_pa(calib):
    for age, view, decl in ((30, "PA", True), (80, "AP", True), (80, "PA", False)):
        fs = _ped(0.62, age, view, decl)
        assert "rx.cardiomegaly" not in fs
        assert fs["rx.cardiothoracic_ratio_not_assessed"].label == "ICT não avaliado nesta faixa etária/incidência"
    f = _ped(0.52, 80)["rx.cardiothoracic_ratio_borderline"]                 # 5-8 anos: 0,50-0,55
    assert "0,50–0,55" in f.label and any("PROVISÓRIAS" in e for e in f.evidence)
    g = _ped(0.58, 80)["rx.cardiomegaly"]
    assert g.severity == "borderline" and any("requires_physician_validation" in e for e in g.evidence)
    assert not _ped(0.47, 80)                                                   # < 0,50 aos 5-8 anos
    assert "rx.cardiothoracic_ratio_borderline" in _ped(0.47, 150)              # > 8 anos: bandas de adulto PA
    r = _row(ctr=0.52)
    r["quality"] = {"incidência": "PA (declarada)"}                            # patch B_analyze_declared_view
    ns = E.image_ns(r)
    ns.age_months = 80
    assert "rx.cardiothoracic_ratio_borderline" in {f.code for f in F.study_findings([ns])}


def test_ficha_laudo_show_interval_and_band():
    from app.rx import ficha as FI, laudo as LA
    from app.schemas import BodyRegion, RXAnalysis, RXImageAnalysis, RXMeasurement, RXView, Structure
    st = [Structure(key="heart", label="c", category="heart_vessels", color="#fff", origin="model")]
    def an(v):
        img = RXImageAnalysis(instance_id="i", view=RXView.PA, region=BodyRegion.CHEST, image_png_b64="", width=8, height=8,
                              structures=st, measurements=[RXMeasurement(key="cardiothoracic_ratio", label="ICT", value=v, unit="")],
                              quality={"rotação": "adequada", "inspiração": "adequada"})
        return RXAnalysis(study_id="s", images=[img], findings=[])
    md = LA.render_markdown(LA.build_laudo(an(0.52)))
    assert "ICT 0,52 (0,47–0,57)" in md and "faixa limítrofe" in md and "exclui" not in md
    ict = next(x for x in FI.build_ficha(an(0.58)).fatos if x.chave == "ict")
    assert ict.nivel == FI.Nivel.REGRA and "ICT 0,58 (0,53–0,63)" in ict.ressalvas
    assert next(x for x in FI.build_ficha(an(0.52)).fatos if x.chave == "ict").nivel == FI.Nivel.MEDIDO


def test_ficha_and_laudo_carry_possible_zone():
    from app.rx import ficha
    from app.rx.laudo import _sinais
    assert CAL.ZONE_POSSIBLE in ficha.ZONAS_COM_FATO
    fato = ficha.Fato(id="F1", chave="modelo.effusion", valor=0.3, nivel=ficha.Nivel.SUGERIDO_MODELO, regiao="pleura",
                      origem="modelo", imagem=1, zona="possivel")
    fake = type("Fi", (), {"fatos": (fato,)})()
    txt = " ".join(fr.texto for fr in _sinais(fake))
    assert "possível" in txt and "indeterminado" not in txt


def test_claim_check_possible_zone_sustains_like_suggestive():
    from app.rx.claim_check import Fatos
    f = Fatos({}, (), {"Effusion": "possivel", "Edema": "indeterminado"}, {})
    assert f.escore_sustenta("Effusion") and not f.escore_sustenta("Edema")


def test_b0_folds_are_by_study_and_iu_is_dev_only():
    assert R2.cv_fold("CXR10") == R2.cv_fold("CXR10") and 0 <= R2.cv_fold("CXR10") < 5
    assert not hasattr(R2, "split_of")
    assert R2.split_for("iu_xray", "CXR1_IM-0001-1001") == ("dev", False)
    sp, _ = R2.split_for("europepmc_rx", "PMC123_fig1")
    assert sp in ("dev", "test")


def test_alert_definitions():
    assert not E.is_alert({"code": "rx.model_indeterminate.effusion", "severity": "borderline"})
    assert not E.is_alert({"code": "rx.technique_limitations", "severity": "borderline"})
    assert E.is_alert({"code": "rx.hemidiaphragm_elevation_left", "severity": "borderline"})
    # R6 (decisão do dono): ICT limítrofe e modelo 'possível' são observações; 'sugestivo' segue alerta
    assert not E.is_alert({"code": "rx.cardiothoracic_ratio_borderline", "severity": "borderline"})
    assert not E.is_alert({"code": "rx.model_possible.effusion", "severity": "borderline"})
    assert E.is_alert({"code": "rx.model.effusion", "severity": "borderline"})
    assert E.is_alert_legacy({"code": "rx.cardiothoracic_ratio_borderline", "severity": "borderline"})
    assert E.is_alert_plan({"code": "rx.model.effusion", "severity": "borderline"})
    assert not E.is_alert_plan({"code": "rx.hemidiaphragm_elevation_left", "severity": "borderline"})
    assert not E.is_alert_plan({"code": "rx.model.effusion", "severity": "borderline", "label": "Possível derrame pleural (≈ 30%)"})


def test_geometric_thresholds_default_and_override(monkeypatch, calib):
    row = _row()
    row["meas"] = {"tracheal_deviation_pct": 3.5, "tracheal_deviation": 10.0}
    row["structs"] = {"right_lung": "model", "trachea": "model"}
    assert "rx.tracheal_deviation" in _codes(row)                       # legacy 3.0 %
    monkeypatch.setattr(F, "_TUNING", {"geometric_rules": {"tracheal_deviation_pct_borderline": 4.3}})
    assert "rx.tracheal_deviation" not in _codes(row)
    assert F.geom_threshold("costophrenic_angle_deg") == 95.0


def test_observacoes_vem_depois_dos_alertas(calib):
    fs = F.study_findings([E.image_ns(_row({"Effusion": 0.5, "Consolidation": 0.7}, ctr=0.47))])
    obs = [F.is_observation(f) for f in fs]
    assert obs == sorted(obs)                                  # alertas primeiro, observações depois
    assert [f.code for f in fs if F.is_alert(f)] == ["rx.model.consolidation"]
