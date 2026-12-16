"""R6: com MEDLENS_RX_CXAS=1 o perfil usa coração/aorta/traqueia/coluna/esterno do CXAS (origem "cxas") no lugar dos
priors geométricos, mantém campo pulmonar e diafragma do MedLens, corta coluna/aorta no recesso posterior e deixa o
CXAS definir o lado da coluna. No frontal, aorta e traqueia do CXAS substituem as da PSPNet/heurística.
Tudo com stubs (sem CXAS/PSPNet reais)."""
from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from app.rx import seg_cxas, seg_model
from app.rx.analyze import analyze_image
from app.schemas import RXView
from test_rx_phantoms import lateral_phantom, pa_phantom

LAT_DS = SimpleNamespace(ViewPosition="LL", BodyPartExamined="CHEST")


def _box(h, w, y0, y1, x0, x1):
    m = np.zeros((h, w), bool)
    m[int(y0 * h):int(y1 * h), int(x0 * w):int(x1 * w)] = True
    return m


def _cx_lateral(h, w, spine_right=True, keys=("heart", "aorta", "trachea", "spine", "sternum", "left_lung",
                                                "left_hemidiaphragm")):
    """Anatomia de perfil sintética: coluna posterior até a região lombar (abaixo do recesso, y=0.80)."""
    sp, st, hx, ao = (0.77, 0.88), (0.20, 0.24), (0.30, 0.55), (0.60, 0.70)
    if not spine_right:
        sp, st, hx, ao = (1 - sp[1], 1 - sp[0]), (1 - st[1], 1 - st[0]), (1 - hx[1], 1 - hx[0]), (1 - ao[1], 1 - ao[0])
    full = {"spine": _box(h, w, 0.05, 0.97, *sp), "sternum": _box(h, w, 0.12, 0.55, *st),
            "heart": _box(h, w, 0.45, 0.72, *hx), "aorta": _box(h, w, 0.20, 0.95, *ao),
            "trachea": _box(h, w, 0.05, 0.35, 0.48, 0.52), "left_lung": _box(h, w, 0.10, 0.80, 0.22, 0.86),
            "left_hemidiaphragm": _box(h, w, 0.70, 0.82, 0.22, 0.86)}
    return {k: full[k] for k in keys}


@pytest.fixture
def cx_on(monkeypatch):
    calls = []
    state = {"spine_right": True, "keys": None, "none": False}

    def seg(img, view):
        calls.append(view)
        if state["none"]:
            return None
        h, w = img.shape
        if view == "lateral":
            kw = {"keys": state["keys"]} if state["keys"] else {}
            return _cx_lateral(h, w, state["spine_right"], **kw)
        return {"aorta": _box(h, w, 0.25, 0.45, 0.50, 0.58), "trachea": _box(h, w, 0.05, 0.30, 0.48, 0.52),
                "sternum": _box(h, w, 0.20, 0.40, 0.47, 0.53)}
    monkeypatch.setattr(seg_cxas, "segment", seg)
    monkeypatch.setattr(seg_cxas, "enabled", lambda: True)
    return calls, state


def _st(a, key):
    return next((s for s in a.structures if s.key == key), None)


# ------------------------------------------------------------------ funções puras
def test_lateral_posterior_por_coluna_x_esterno():
    assert seg_cxas.lateral_posterior(_cx_lateral(100, 100, True)) == "right"
    assert seg_cxas.lateral_posterior(_cx_lateral(100, 100, False)) == "left"
    assert seg_cxas.lateral_posterior(_cx_lateral(100, 100, True, keys=("spine", "heart"))) == "right"
    assert seg_cxas.lateral_posterior(_cx_lateral(100, 100, True, keys=("heart", "sternum"))) is None
    assert seg_cxas.lateral_posterior(None) is None


def test_lateral_posterior_discordante_ou_proximo_e_none():
    cx = _cx_lateral(100, 100, True)
    cx["sternum"] = _box(100, 100, 0.1, 0.5, 0.90, 0.95)          # "esterno" atrás da coluna, coração à frente
    assert seg_cxas.lateral_posterior(cx) is None
    cx = {"spine": _box(100, 100, 0, 1, 0.50, 0.55), "heart": _box(100, 100, 0.4, 0.7, 0.48, 0.58)}
    assert seg_cxas.lateral_posterior(cx) is None


def test_lateral_masks_corta_coluna_e_aorta_no_recesso():
    cx = _cx_lateral(100, 100, True)
    out = seg_cxas.lateral_masks(cx, (200, 200))
    assert set(out) == set(seg_cxas.LATERAL_REPLACE) | {"_thoracic_floor"}
    floor = 2 * 80 - 1                                            # base do pulmão do CXAS (y=0.80) na escala 200
    for k in ("spine", "aorta"):
        assert np.nonzero(out[k].any(axis=1))[0].max() <= floor + 0.02 * 200 + 1, k
    assert out["heart"].sum() == cx["heart"].sum() * 4            # sem corte nas demais (só redimensiona)
    # sem pulmão do CXAS: usa o campo pulmonar do MedLens
    cx.pop("left_lung")
    lf = _box(200, 200, 0.1, 0.6, 0.2, 0.8)
    out = seg_cxas.lateral_masks(cx, (200, 200), lf)
    assert np.nonzero(out["spine"].any(axis=1))[0].max() <= 120 + 5


def test_piso_toracico_ignora_vazamento_anterior_do_campo():
    """O campo do MedLens pode escorrer pela parede abdominal anterior: o piso é o recesso do lado da coluna."""
    cx = _cx_lateral(100, 100, True, keys=("heart", "spine"))      # coluna à direita (posterior)
    lf = _box(100, 100, 0.10, 0.70, 0.20, 0.80)
    lf[70:95, 20:30] = True                                       # vazamento anterior (esquerda da imagem)
    assert seg_cxas.thoracic_floor(cx, lf, (100, 100)) == 69
    out = seg_cxas.lateral_masks(cx, (100, 100), lf)
    assert np.nonzero(out["spine"].any(axis=1))[0].max() == 69 + 2


def test_sem_pulmao_nao_corta_e_declara(cx_on, monkeypatch):
    cx = _cx_lateral(100, 100, True, keys=("heart", "spine"))
    out = seg_cxas.lateral_masks(cx, (100, 100), None)
    assert "_thoracic_floor" not in out and out["spine"].sum() == cx["spine"].sum()


def test_lateral_masks_exige_coracao_e_coluna():
    assert seg_cxas.lateral_masks(_cx_lateral(50, 50, keys=("heart", "sternum")), (50, 50)) == {}
    assert seg_cxas.lateral_masks(None, (50, 50)) == {}


def test_fill_lateral_nao_duplica_diafragma():
    m = np.ones((4, 4), bool)
    cx = {"left_hemidiaphragm": m, "right_hemidiaphragm": m, "left_scapula": m}
    assert set(seg_cxas.fill_masks(cx, set(), "lateral")) == {"left_scapula"}
    assert "left_diaphragm" in seg_cxas.fill_masks(cx, set(), "frontal")


# ------------------------------------------------------------------ perfil no analyze
def test_perfil_cxas_substitui_priors(cx_on):
    calls, _ = cx_on
    a = analyze_image(lateral_phantom(spine_right=True), "l", LAT_DS, use_model=False)
    assert a.view == RXView.LATERAL
    for k in seg_cxas.LATERAL_REPLACE:
        st = _st(a, k)
        assert st is not None and st.origin == "cxas", k
        assert "estimativa" not in st.label
    assert sum(1 for s in a.structures if s.key == "heart") == 1  # substitui, não duplica
    assert _st(a, "lung_field").origin == "heuristic" and _st(a, "diaphragm").origin == "heuristic"
    assert _st(a, "left_diaphragm") is None                       # hemidiafragma do CXAS não entra no perfil
    assert calls == ["lateral"]                                   # uma execução só (reaproveitada no preenchimento)
    assert "CXAS" in a.quality["segmentação"]
    assert "coluna à direita" in a.quality["orientação"] and "CXAS" in a.quality["orientação"]
    sp = _st(a, "spine")
    assert sp.bbox[3] <= 0.85 * a.height                          # bbox = x0,y0,x1,y1; cortada no recesso (sem coluna lombar)


def test_perfil_cxas_define_orientacao(cx_on):
    _, state = cx_on
    state["spine_right"] = False
    img = lateral_phantom(spine_right=True)                       # sinal diz coluna à direita; CXAS diz esquerda
    a = analyze_image(img, "l", LAT_DS, use_model=False)
    assert "coluna à esquerda" in a.quality["orientação"]
    assert "INCERTA" not in a.quality["orientação"]


def test_perfil_tag_divergente_gera_nota(cx_on):
    _, state = cx_on
    state["spine_right"] = False
    ds = SimpleNamespace(ViewPosition="LL", BodyPartExamined="CHEST", PatientOrientation=["P", "F"])
    a = analyze_image(lateral_phantom(spine_right=True), "l", ds, use_model=False)
    assert "coluna à esquerda" in a.quality["orientação"]
    assert "diverge" in a.quality["observações"]


def test_perfil_sem_coracao_no_cxas_mantem_heuristica(cx_on):
    _, state = cx_on
    state["keys"] = ("spine", "sternum")
    a = analyze_image(lateral_phantom(spine_right=True), "l", LAT_DS, use_model=False)
    assert _st(a, "heart").origin == "heuristic"
    assert "CXAS" not in a.quality["segmentação"]


def test_perfil_cxas_falha_mantem_comportamento(cx_on, monkeypatch):
    _, state = cx_on
    img = lateral_phantom(spine_right=True)
    state["none"] = True
    a = analyze_image(img, "l", LAT_DS, use_model=False)
    monkeypatch.setattr(seg_cxas, "enabled", lambda: False)
    b = analyze_image(img, "l", LAT_DS, use_model=False)
    assert [(s.key, s.origin, s.label) for s in a.structures] == [(s.key, s.origin, s.label) for s in b.structures]
    assert a.quality["orientação"] == b.quality["orientação"]


def test_perfil_pediatrico_usa_cxas_com_ressalva(cx_on):
    a = analyze_image(lateral_phantom(spine_right=True), "l", LAT_DS, use_model=False, age_months=30)
    assert _st(a, "heart").origin == "cxas"
    assert "crianças" in a.quality["confiabilidade"]


# ------------------------------------------------------------------ frontal
def _psp_masks(work, prob=None, use_model=None):
    h, w = work.shape
    m = {k: np.zeros((h, w), bool) for k in ("right_lung", "left_lung", "heart", "aorta", "trachea")}
    m["right_lung"][int(.2 * h):int(.8 * h), int(.15 * w):int(.45 * w)] = True
    m["left_lung"][int(.2 * h):int(.8 * h), int(.55 * w):int(.85 * w)] = True
    m["heart"][int(.5 * h):int(.75 * h), int(.40 * w):int(.60 * w)] = True
    m["aorta"][int(.3 * h):int(.35 * h), int(.40 * w):int(.45 * w)] = True
    m["trachea"][int(.05 * h):int(.25 * h), int(.40 * w):int(.42 * w)] = True
    return m


@pytest.fixture
def psp(monkeypatch):
    monkeypatch.setattr(seg_model, "psp_probs", lambda *a, **k: None)
    monkeypatch.setattr(seg_model, "segment_chest_model", _psp_masks)
    monkeypatch.setattr(seg_model, "pathology_scores", lambda *a, **k: {})


def test_frontal_aorta_e_traqueia_do_cxas(cx_on, psp):
    calls, _ = cx_on
    a = analyze_image(pa_phantom()[0], "f", None, use_model=True)
    assert _st(a, "aorta").origin == "cxas" and _st(a, "trachea").origin == "cxas"
    assert _st(a, "heart").origin == "model" and _st(a, "left_lung").origin == "model"
    assert _st(a, "sternum").origin == "cxas"                     # preenchimento continua
    assert calls == ["frontal"]
    assert sum(1 for s in a.structures if s.key == "trachea") == 1
    # desvio traqueal medido na traqueia do CXAS (centrada) e não na da PSPNet (deslocada à esquerda da imagem)
    dev = next(m.value for m in a.measurements if m.key == "tracheal_deviation_pct")
    assert abs(dev) < 5


def test_frontal_crianca_fora_do_portao_mantem_pspnet(cx_on, psp):
    a = analyze_image(pa_phantom()[0], "f", None, use_model=True, age_months=24)
    assert _st(a, "aorta").origin == "model" and _st(a, "trachea").origin == "model"
    b = analyze_image(pa_phantom()[0], "f", None, use_model=True, age_months=96, declared_view=RXView.PA)
    assert _st(b, "aorta").origin == "cxas"


def test_frontal_sem_cxas_nada_muda(cx_on, psp, monkeypatch):
    monkeypatch.setattr(seg_cxas, "enabled", lambda: False)
    a = analyze_image(pa_phantom()[0], "f", None, use_model=True)
    assert {s.origin for s in a.structures} == {"model"}
