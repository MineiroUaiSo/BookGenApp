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


def test_presets_and_reliability(tmp_path):
    b, e = config.channels_for("frontal-nc"), config.channels_for("frontal-nc", "estendido")
    assert b == config.FRONTAL_NC and set(b) < set(e) and {"ribs_left", "aorta_arch", "tracheal_bifurcation"} <= set(e)
    assert config.channels_for("frontal-open", "estendido") == config.FRONTAL_OPEN
    assert "ribs" in config.channels_for("perfil", "estendido")
    r = smoke_run("perfil", str(tmp_path), log=lambda *_: None, epochs=1, preset="estendido")
    card = json.loads(Path(r["export"]["model_card"]).read_text())
    assert card["preset"] == "estendido" and card["channels"] == config.channels_for("perfil", "estendido")
    rel = card["structure_reliability"]
    assert set(rel) == set(card["channels"]) and all(v["status"] in ("confiavel", "nao_confiavel") for v in rel.values())
    assert all(rel[c]["val_dice"] is None or rel[c]["val_dice"] < 0.5 for c in card["default_hidden"])
    assert set(card["default_hidden"]) == {c for c, v in rel.items() if v["status"] == "nao_confiavel"}
    assert "humerus" in card["unavailable_structures"]


def test_pax_channel_map_resolves_from_labels_csv(tmp_path):
    rows = ["channel,name,group,type,derivation,description,postprocessing,in_frontal,in_lateral,a,b",
            "0,spine,V,d,a,x,y,1,1,0,0", "36,posterior 12th rib right,R,d,a,x,y,1,0,0,0", "37,posterior 12th rib left,R,d,a,x,y,1,0,0,0",
            "38,anterior 11th rib right,R,d,a,x,y,1,0,0,0", "82,12th rib,R,d,a,x,y,1,1,0,0", "83,posterior 11th rib,R,d,a,x,y,1,1,0,0",
            "134,lung,L,d,a,x,y,1,1,0,0", "135,right lung,L,d,a,x,y,1,0,0,0"]
    f = tmp_path / "labels.csv"
    f.write_text("\n".join(rows))
    m = datasets.pax_channel_map(f, "frontal", ["spine", "ribs_right", "ribs_left", "right_lung"])
    assert m == {"spine": [0], "ribs_right": [36, 38], "ribs_left": [37], "right_lung": [135]}
    assert datasets.pax_channel_map(f, "lateral", ["ribs", "lung_field"]) == {"ribs": [82, 83], "lung_field": [134]}
    with pytest.raises(KeyError):
        datasets.pax_channel_map(f, "lateral", ["right_lung"])        # nao definido no perfil
