"""Pediatria: >= 60 meses + PA declarada + MEDLENS_RX_CXAS=1 -> ICT com coração do CXAS e pulmões da PSPNet
(docs/research/rx_pediatria_modelos_eval.md §6.3). Tudo com stubs: sem PSPNet nem CXAS reais."""
from __future__ import annotations

import numpy as np
import pytest

from app.rx import seg_cxas, seg_model, seg_onnx
from app.rx.analyze import analyze_image, pediatric_cxas_heart_gate
from app.schemas import RXView
from test_rx_phantoms import pa_phantom


def _psp_masks(work, prob=None, use_model=None):
    h, w = work.shape
    m = {k: np.zeros((h, w), bool) for k in ("right_lung", "left_lung", "heart")}
    m["right_lung"][int(.2 * h):int(.8 * h), int(.15 * w):int(.45 * w)] = True
    m["left_lung"][int(.2 * h):int(.8 * h), int(.55 * w):int(.85 * w)] = True
    m["heart"][int(.5 * h):int(.75 * h), int(.40 * w):int(.60 * w)] = True    # 0.20 w / 0.70 w -> ICT ~0.29
    return m


CX_HEART = (0.45, 0.75, 0.33, 0.68)   # fração (y0, y1, x0, x1): largura 0.35 w -> ICT ~0.50


@pytest.fixture
def stubs(monkeypatch):
    calls = []
    monkeypatch.setattr(seg_model, "psp_probs", lambda *a, **k: None)
    monkeypatch.setattr(seg_model, "segment_chest_model", _psp_masks)
    monkeypatch.setattr(seg_model, "pathology_scores", lambda *a, **k: {})

    def onnx_front(work, *, pediatric=False):
        calls.append(("onnx", pediatric))
        return None
    monkeypatch.setattr(seg_onnx, "segment_frontal", onnx_front)

    def cx(img, view):
        calls.append(("cxas", view))
        h, w = img.shape
        y0, y1, x0, x1 = CX_HEART
        hm = np.zeros((h, w), bool)
        hm[int(y0 * h):int(y1 * h), int(x0 * w):int(x1 * w)] = True
        st = np.zeros((h, w), bool)
        st[10:40, w // 2 - 5:w // 2 + 5] = True
        return {"heart": hm, "left_lung": np.ones((h, w), bool), "sternum": st}
    monkeypatch.setattr(seg_cxas, "segment", cx)
    monkeypatch.setattr(seg_cxas, "enabled", lambda: True)
    return calls


def _ctr(res):
    return next(m.value for m in res.measurements if m.key == "cardiothoracic_ratio")


def _heart(res):
    return next(s for s in res.structures if s.key == "heart")


def test_gate():
    assert not pediatric_cxas_heart_gate(None, RXView.PA)
    assert not pediatric_cxas_heart_gate(59, RXView.PA)
    assert not pediatric_cxas_heart_gate(120, RXView.AP)
    assert not pediatric_cxas_heart_gate(120, None)      # incidência estimada não basta: tem de ser declarada


def test_gate_needs_cxas_flag(monkeypatch):
    monkeypatch.setattr(seg_cxas, "enabled", lambda: False)
    assert not pediatric_cxas_heart_gate(120, RXView.PA)
    monkeypatch.setattr(seg_cxas, "enabled", lambda: True)
    assert pediatric_cxas_heart_gate(60, RXView.PA)


def test_crianca_5a_pa_declarada_usa_coracao_do_cxas(stubs):
    img, _ = pa_phantom()
    adulto = analyze_image(img, "i", None, use_model=True)
    ped = analyze_image(img, "i", None, use_model=True, age_months=96, declared_view=RXView.PA)
    assert _heart(adulto).origin == "model" and _heart(ped).origin == "cxas"
    assert _ctr(ped) > _ctr(adulto) + 0.1                       # largura do coração do CXAS
    lungs = lambda r: [s.mask_png_b64 for s in r.structures if s.key in ("right_lung", "left_lung")]
    assert lungs(ped) == lungs(adulto)                         # pulmões continuam da PSPNet
    assert "coração do CXAS" in ped.quality["observações"]
    assert ped.age_months == 96
    assert sum(1 for c in stubs if c[0] == "cxas") == 2         # 1 (adulto, só preenche) + 1 (ped, reaproveitado)
    assert "sternum" in {s.key for s in ped.structures if s.origin == "cxas"}


@pytest.mark.parametrize("age,view", [(59, RXView.PA), (96, RXView.AP), (96, None), (None, RXView.PA)])
def test_fora_do_portao_nada_muda(stubs, age, view):
    img, _ = pa_phantom()
    base = analyze_image(img, "i", None, use_model=True)
    res = analyze_image(img, "i", None, use_model=True, age_months=age, declared_view=view)
    assert _heart(res).origin == "model"
    assert _ctr(res) == _ctr(base)
    assert "coração do CXAS" not in res.quality.get("observações", "")


def test_modo_pediatrico_nunca_pede_onnx(stubs):
    img, _ = pa_phantom()
    analyze_image(img, "i", None, use_model=True, age_months=24)
    analyze_image(img, "i", None, use_model=True)
    assert [c for c in stubs if c[0] == "onnx"] == [("onnx", True), ("onnx", False)]


def test_cxas_sem_coracao_mantem_pspnet(stubs, monkeypatch):
    monkeypatch.setattr(seg_cxas, "segment", lambda img, view: None)
    img, _ = pa_phantom()
    res = analyze_image(img, "i", None, use_model=True, age_months=96, declared_view=RXView.PA)
    assert _heart(res).origin == "model"
