"""Gancho do ONNX em analyze.py (patch docs/planning/patches/G_seg_onnx_hook.patch). Pula enquanto o patch nao foi aplicado.
Sem torch/modelos: PSPNet e ONNX sao substituidos por dubles; verifica caminho, rotulos, confianca e a guarda pediatrica."""
import numpy as np
import pytest

from app.rx import analyze as A

pytestmark = pytest.mark.skipif(not hasattr(A, "seg_onnx"), reason="patch do gancho ONNX (lote G) ainda nao aplicado")

from test_rx_phantoms import lateral_phantom, pa_phantom  # noqa: E402


@pytest.fixture(autouse=True)
def _no_torch(monkeypatch):
    monkeypatch.setattr(A.seg_model, "psp_probs", lambda *a, **k: None)
    monkeypatch.setattr(A.seg_model, "pathology_scores", lambda *a, **k: {})
    monkeypatch.setattr(A, "_model_prefers_inverted", lambda *a, **k: False)


def _fake_frontal(work, pediatric=False):
    h, w = work.shape
    m = {k: np.zeros((h, w), bool) for k in ("right_lung", "left_lung", "heart")}
    m["right_lung"][int(.2 * h):int(.8 * h), int(.12 * w):int(.42 * w)] = True
    m["left_lung"][int(.2 * h):int(.8 * h), int(.58 * w):int(.88 * w)] = True
    m["heart"][int(.5 * h):int(.8 * h), int(.42 * w):int(.7 * w)] = True
    return m


def test_frontal_onnx_path_is_labelled_and_off_by_default(monkeypatch):
    img = pa_phantom()[0]
    calls = []
    monkeypatch.setattr(A.seg_onnx, "segment_frontal", lambda w, pediatric=False: (calls.append(pediatric), _fake_frontal(w))[1])
    monkeypatch.setattr(A.seg_onnx, "info", lambda k: {"task": "frontal-open", "version": "v1", "sha256": "abc123def456"})
    a = A.analyze_image(img, "t", None, use_model=True)
    assert calls == [False]
    assert "ONNX MedLens" in a.quality["segmentação"] and "crianças" in a.quality["segmentação"]
    assert {s.key for s in a.structures} >= {"right_lung", "left_lung", "heart"}
    assert all(s.origin == "model" and abs(s.confidence - A.ONNX_CONF["frontal"]) < 1e-9 for s in a.structures)


def test_pediatric_style_call_never_reaches_onnx(monkeypatch):
    img = pa_phantom()[0]
    monkeypatch.setattr(A.seg_onnx, "segment_frontal", lambda *a, **k: pytest.fail("ONNX usado com use_model=False"))
    monkeypatch.setattr(A.seg_onnx, "segment_lateral", lambda *a, **k: pytest.fail("ONNX usado com use_model=False"))
    A.analyze_image(img, "t", None, use_model=False)                     # caminho do oneshot pediatrico
    A.analyze_image(lateral_phantom(), "t", None, use_model=False)


def test_flag_off_keeps_current_path(monkeypatch):
    monkeypatch.delenv("MEDLENS_RX_SEG_BACKEND", raising=False)
    a = A.analyze_image(pa_phantom()[0], "t", None, use_model=True)       # seg_onnx real: backend pspnet -> None
    assert "ONNX" not in a.quality.get("segmentação", "")


def test_lateral_onnx_drops_estimativa_mark(monkeypatch):
    img = lateral_phantom()

    def fake(work, posterior=None, pediatric=False):
        h, w = work.shape
        m = {k: np.zeros((h, w), bool) for k in ("heart", "spine", "sternum", "lung_field")}
        m["spine"][int(.1 * h):int(.9 * h), int(.77 * w):int(.88 * w)] = True
        m["heart"][int(.55 * h):int(.8 * h), int(.25 * w):int(.5 * w)] = True
        m["sternum"][int(.1 * h):int(.6 * h), int(.2 * w):int(.25 * w)] = True
        m["lung_field"][int(.2 * h):int(.7 * h), int(.3 * w):int(.7 * w)] = True
        m["_posterior"] = np.array([1])
        m["_estimativa"] = ()
        return m
    monkeypatch.setattr(A.seg_onnx, "segment_lateral", fake)
    monkeypatch.setattr(A.seg_onnx, "info", lambda k: {"task": "perfil", "version": "v1", "sha256": "abc123def456"})
    a = A.analyze_image(img, "t", None, use_model=True)
    assert "ONNX MedLens perfil" in a.quality["segmentação"]
    assert not any("estimativa" in s.label for s in a.structures)
    assert {"heart", "spine", "sternum"} <= {s.key for s in a.structures}
