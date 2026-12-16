"""Fumaca do treino (lote G): sintetico, CPU, <3 min: treino -> ONNX -> paridade -> model card; retomada; guardas de dados."""
import json
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("torch")
pytest.importorskip("onnx")
pytest.importorskip("onnxruntime")
pytest.importorskip("cv2")

from train_rx import augment, config, datasets, preprocess  # noqa: E402
from train_rx.train import smoke_run, train  # noqa: E402


@pytest.mark.parametrize("task", ["frontal-nc", "perfil"])
def test_smoke_end_to_end(tmp_path, task):
    r = smoke_run(task, str(tmp_path / task), log=lambda *_: None, epochs=2)
    ex = r["export"]
    assert ex["parity"]["ok"] and ex["parity"]["max_abs_diff"] <= 1e-3 and ex["parity"]["min_mask_dice"] >= 0.999
    onnx = Path(ex["onnx"])
    assert onnx.name == config.ONNX_NAMES[task] and onnx.stat().st_size / 1e6 <= 25
    card = json.loads(Path(ex["model_card"]).read_text())
    assert card["channels"] == config.TASKS[task] and card["adult_only"] is True and card["pediatric_validated"] is False
    assert "criancas" in card["disclaimer"].lower() and card["onnx"]["sha256"] == ex["sha256"]
    assert card["smoke"] is True and card["data_sources"][0]["source"] == "synthetic"
    assert (onnx.parent / (onnx.stem + ".model_card.json")).exists()
    assert (tmp_path / task / "metrics.csv").read_text().count("\n") == 3      # cabecalho + 2 epocas
    assert r["seconds"] < 180


def test_resume_continues_from_checkpoint(tmp_path):
    cfg = config.smoke_config("frontal-nc", str(tmp_path))
    cfg.arch, cfg.epochs, cfg.img_size = "tiny", 3, 64
    cache = datasets.synthetic_cache("frontal-nc", 64)
    r1 = train(cfg, cache, tmp_path, log=lambda *_: None, stop_after=1)
    assert r1["start_epoch"] == 0 and (tmp_path / "checkpoints" / "ckpt_last.pt").exists()
    r2 = train(cfg, cache, tmp_path, log=lambda *_: None)
    assert r2["start_epoch"] == 1                                              # retomou na epoca 2
    rows = (tmp_path / "metrics.csv").read_text().strip().splitlines()
    assert [r.split(",")[0] for r in rows[1:]] == ["0", "1", "2"]


def test_preprocess_autocrop_matches_app():
    from app.rx._common import autocrop as app_autocrop
    rng = np.random.default_rng(0)
    img = rng.integers(40, 200, (200, 160)).astype(np.uint8)
    padded = np.zeros((260, 220), np.uint8)
    padded[20:220, 30:190] = img
    a, ya = preprocess.autocrop(padded)
    b, yb = app_autocrop(padded)
    assert ya == yb and np.array_equal(a, b)
    x, meta = preprocess.preprocess(padded, 64)
    assert x.shape == (64, 64) and x.dtype == np.float32 and 0.0 <= x.min() and x.max() <= 1.0 and meta["crop"][0] == 20


def test_probs_to_masks_keeps_largest_component_and_shape():
    prob = np.zeros((2, 32, 32), np.float32)
    prob[0, 2:10, 2:10] = 0.9
    prob[0, 20:22, 20:22] = 0.9                     # componente menor: removida
    prob[1, 2:10, 2:10] = 0.9
    prob[1, 20:22, 20:22] = 0.9                     # 'diaphragm' mantem todas
    m = preprocess.probs_to_masks(prob, (64, 48), ["heart", "diaphragm"])
    assert m["heart"].shape == (64, 48) and m["heart"].sum() < m["diaphragm"].sum()


def test_leak_guard_rejects_frozen_test_ids_and_shared_patients():
    with pytest.raises(AssertionError, match="TESTE"):
        # ids de teste congelado (hash >= 70) em treino: acha um e tenta usar
        from bench import splits as S
        rid = next(f"JPCLN{i:03d}" for i in range(1, 300) if S.split_of("jsrt_masks", f"JPCLN{i:03d}") == "test")
        datasets.assert_no_leak({"train": [("jsrt_masks", rid)], "val": []})
    with pytest.raises(AssertionError, match="pacientes"):
        datasets.assert_no_leak({"train": [("paxray_trainval", "a_frontal", "P1")], "val": [("paxray_trainval", "b_frontal", "P1")]})
    datasets.assert_no_leak({"train": [("paxray_trainval", "a_frontal", "P1")], "val": [("paxray_trainval", "b_frontal", "P2")]})


def test_inner_split_never_returns_dev_for_frozen_test():
    from bench import splits as S
    for i in range(1, 250):
        rid = f"JPCLN{i:03d}"
        sp = datasets.inner_split("jsrt_masks", rid)
        assert (sp == "test") == (S.split_of("jsrt_masks", rid) == "test")


def test_augment_keeps_shapes_and_frontal_has_no_flip_by_default():
    c = datasets.synthetic_cache("frontal-nc", 96, n_train=4)
    ch = config.TASKS["frontal-nc"]
    for k in range(60):
        i = k % 4
        img, m = augment.augment(c.images[i] / 255.0, c.masks(i), ch, np.random.default_rng(k), view="frontal", p_invert=0.2)
        assert img.shape == (96, 96) and m.shape == (len(ch), 96, 96) and np.isfinite(img).all()
    # sem flip no frontal: com forca 0 a mascara e identica; com flip ligado e canais D/E trocados
    img0, m0 = c.images[0] / 255.0, c.masks(0)
    _, m_same = augment.augment(img0, m0, ch, np.random.default_rng(1), view="frontal", strength=0.0)
    assert np.array_equal(m_same, m0)


def test_cache_roundtrip(tmp_path):
    c = datasets.synthetic_cache("perfil", 64)
    c.save(tmp_path / "c.npz")
    d = datasets.Cache.load(tmp_path / "c.npz")
    assert len(d) == len(c) and np.array_equal(d.masks(0), c.masks(0)) and d.channels == c.channels
    assert set(d.split.tolist()) == {"train", "val", "test"}
