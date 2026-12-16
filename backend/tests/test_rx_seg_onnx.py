"""app/rx/seg_onnx.py com ONNX minusculo gerado no teste (sem torch): formas, canais, ordem D/E, sha, falha suave, pediatria."""
import json

import numpy as np
import pytest

pytest.importorskip("onnx")
pytest.importorskip("onnxruntime")

from app.rx import seg_onnx  # noqa: E402
from onnx_dummy import frontal_image, make_dummy, perfil_image  # noqa: E402
from train_rx.config import FRONTAL_OPEN, PERFIL  # noqa: E402

LV_F = [0.2, 0.4, 0.6, 0.8, 1.0]
LV_P = [0.15, 0.3, 0.45, 0.6, 0.75, 0.9, 1.0]


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    seg_onnx.reset_cache()
    for k in ("MEDLENS_RX_SEG_BACKEND", "MEDLENS_RX_ONNX_FRONTAL", "MEDLENS_RX_ONNX_PERFIL", "MEDLENS_RX_ONNX_LATERAL"):
        monkeypatch.delenv(k, raising=False)
    yield
    seg_onnx.reset_cache()


def _frontal(tmp_path, monkeypatch, **kw):
    p = make_dummy(tmp_path, "frontal-open", FRONTAL_OPEN, LV_F, **kw)
    monkeypatch.setenv("MEDLENS_RX_ONNX_FRONTAL", str(p))
    return p


def _perfil(tmp_path, monkeypatch, **kw):
    p = make_dummy(tmp_path, "perfil", PERFIL, LV_P, name="medlens_rx_perfil.onnx", **kw)
    monkeypatch.setenv("MEDLENS_RX_ONNX_PERFIL", str(p))
    return p


def test_default_off_even_with_weights(tmp_path, monkeypatch):
    _frontal(tmp_path, monkeypatch)
    assert seg_onnx.backend() == "pspnet" and not seg_onnx.backend_enabled()
    assert not seg_onnx.available("frontal")
    assert seg_onnx.segment_frontal(frontal_image()) is None


def test_no_weights_falls_back(monkeypatch):
    monkeypatch.setenv("MEDLENS_RX_SEG_BACKEND", "onnx")
    monkeypatch.setenv("MEDLENS_RX_ONNX_FRONTAL", "/nao/existe.onnx")
    assert not seg_onnx.available("frontal")
    assert seg_onnx.segment_frontal(frontal_image()) is None
    assert seg_onnx.segment_lateral(perfil_image()) is None
    assert seg_onnx.info("frontal")["loaded"] is False


@pytest.mark.parametrize("mode", ["onnx", "auto"])
def test_frontal_shapes_channels_and_lr_order(tmp_path, monkeypatch, mode):
    _frontal(tmp_path, monkeypatch)
    monkeypatch.setenv("MEDLENS_RX_SEG_BACKEND", mode)
    assert seg_onnx.available("frontal")
    w = frontal_image()
    m = seg_onnx.segment_frontal(w)
    assert m is not None and set(m) == set(FRONTAL_OPEN)
    assert all(v.shape == w.shape and v.dtype == bool for v in m.values())
    cx = lambda k: np.nonzero(m[k].any(0))[0].mean()  # noqa: E731
    assert cx("right_lung") < cx("left_lung")          # direita do paciente = esquerda da imagem
    assert cx("right_clavicle") < cx("left_clavicle")
    assert m["heart"].sum() > 0 and not (m["heart"] & m["left_lung"]).any()
    info = seg_onnx.info("frontal")
    assert info["loaded"] and info["adult_only"] and info["task"] == "frontal-open"


def test_frontal_other_resolution_returns_work_shape(tmp_path, monkeypatch):
    _frontal(tmp_path, monkeypatch)
    monkeypatch.setenv("MEDLENS_RX_SEG_BACKEND", "onnx")
    w = frontal_image(256)[:, :200]                      # work de outro tamanho e proporcao
    m = seg_onnx.segment_frontal(w)
    assert m is not None and all(v.shape == w.shape for v in m.values())


def test_sha_mismatch_refused(tmp_path, monkeypatch):
    _frontal(tmp_path, monkeypatch, sha_override="0" * 64)
    monkeypatch.setenv("MEDLENS_RX_SEG_BACKEND", "onnx")
    assert not seg_onnx.available("frontal")
    assert seg_onnx.segment_frontal(frontal_image()) is None


def test_missing_card_refused(tmp_path, monkeypatch):
    _frontal(tmp_path, monkeypatch, write_card=False)
    monkeypatch.setenv("MEDLENS_RX_SEG_BACKEND", "onnx")
    assert seg_onnx.segment_frontal(frontal_image()) is None


def test_card_shape_mismatch_refused(tmp_path, monkeypatch):
    p = _frontal(tmp_path, monkeypatch)
    card = p.with_name(p.stem + ".model_card.json")
    d = json.loads(card.read_text())
    d["img_size"] = 64
    card.write_text(json.dumps(d))
    monkeypatch.setenv("MEDLENS_RX_SEG_BACKEND", "onnx")
    assert seg_onnx.segment_frontal(frontal_image()) is None


def test_pediatric_never_uses_onnx(tmp_path, monkeypatch):
    _frontal(tmp_path, monkeypatch)
    _perfil(tmp_path, monkeypatch)
    monkeypatch.setenv("MEDLENS_RX_SEG_BACKEND", "onnx")
    assert seg_onnx.segment_frontal(frontal_image()) is not None      # adulto: usa
    assert seg_onnx.segment_frontal(frontal_image(), pediatric=True) is None
    assert seg_onnx.segment_lateral(perfil_image(), pediatric=True) is None


def test_implausible_frontal_is_rejected(tmp_path, monkeypatch):
    _frontal(tmp_path, monkeypatch)
    monkeypatch.setenv("MEDLENS_RX_SEG_BACKEND", "onnx")
    flat = np.zeros((128, 128), np.float32)
    assert seg_onnx.segment_frontal(flat) is None


@pytest.mark.parametrize("spine_right", [True, False])
def test_perfil_contract(tmp_path, monkeypatch, spine_right):
    _perfil(tmp_path, monkeypatch)
    monkeypatch.setenv("MEDLENS_RX_SEG_BACKEND", "auto")
    w = perfil_image(spine_right=spine_right)
    m = seg_onnx.segment_lateral(w)
    assert m is not None
    assert {"heart", "spine", "sternum", "trachea", "aorta", "lung_field", "diaphragm"} <= set(m)
    assert int(m["_posterior"][0]) == (1 if spine_right else 0)
    assert tuple(m["_estimativa"]) == ()
    assert m["spine"].shape == w.shape


def test_perfil_alias_lateral_env(tmp_path, monkeypatch):
    p = make_dummy(tmp_path, "perfil", PERFIL, LV_P, name="medlens_rx_perfil.onnx")
    monkeypatch.setenv("MEDLENS_RX_ONNX_LATERAL", str(p))
    monkeypatch.setenv("MEDLENS_RX_SEG_BACKEND", "onnx")
    assert seg_onnx.segment_lateral(perfil_image()) is not None


def test_session_is_cached(tmp_path, monkeypatch):
    _frontal(tmp_path, monkeypatch)
    monkeypatch.setenv("MEDLENS_RX_SEG_BACKEND", "onnx")
    seg_onnx.segment_frontal(frontal_image())
    a = next(iter(seg_onnx._state.values()))
    seg_onnx.segment_frontal(frontal_image())
    assert next(iter(seg_onnx._state.values())) is a and len(seg_onnx._state) == 1


def test_unreliable_structures_hidden_by_default(tmp_path, monkeypatch):
    p = _frontal(tmp_path, monkeypatch)
    card = p.with_name(p.stem + ".model_card.json")
    d = json.loads(card.read_text())
    d["default_hidden"] = ["right_clavicle", "left_clavicle"]
    card.write_text(json.dumps(d))
    monkeypatch.setenv("MEDLENS_RX_SEG_BACKEND", "onnx")
    m = seg_onnx.segment_frontal(frontal_image())
    assert m is not None and "right_clavicle" not in m and "heart" in m
    assert seg_onnx.info("frontal")["hidden_unreliable"] == ["right_clavicle", "left_clavicle"]
    monkeypatch.setenv("MEDLENS_RX_ONNX_SHOW_UNRELIABLE", "1")
    assert "right_clavicle" in seg_onnx.segment_frontal(frontal_image())
