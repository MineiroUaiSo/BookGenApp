"""Bancada C4 (verdade 3D sintética do recon3d): métricas, referencial do DRR e avaliação ponta a ponta sintética."""
import numpy as np
import pytest

from bench.recon3d_gt.drr import GT_LABELS, Case, to_view
from bench.recon3d_gt.metrics import all_metrics, bootstrap_ci, overlap, shift_to_centroid


def _ball(shape, c, r):
    g = np.indices(shape)
    return sum((g[i] - c[i]) ** 2 for i in range(3)) <= r * r


def test_overlap_identity_and_disjoint():
    a = _ball((30, 30, 30), (15, 15, 15), 8)
    assert overlap(a, a)["dice"] == pytest.approx(1.0)
    m = all_metrics(a, a, 1.5)
    assert m["hd95"] == 0 and m["msd"] == 0
    b = _ball((30, 30, 30), (5, 5, 5), 3)
    c = _ball((30, 30, 30), (25, 25, 25), 3)
    assert overlap(b, c)["dice"] == 0.0


def test_surface_distance_scales_with_voxel():
    a = _ball((40, 40, 40), (20, 20, 20), 10)
    b = _ball((40, 40, 40), (20, 20, 23), 10)     # deslocada 3 voxels
    m1, m2 = all_metrics(b, a, 1.0), all_metrics(b, a, 2.0)
    assert m1["hd95"] == pytest.approx(3.0, abs=0.6)
    assert m2["hd95"] == pytest.approx(2 * m1["hd95"], rel=1e-6)
    assert shift_to_centroid(b, a).sum() == b.sum()
    assert overlap(shift_to_centroid(b, a), a)["dice"] == pytest.approx(1.0)


def test_bootstrap_ci_contains_mean():
    m, lo, hi = bootstrap_ci([0.7, 0.8, 0.75, 0.9, float("nan")])
    assert lo <= m <= hi and m == pytest.approx(0.7875)


def test_to_view_orientation():
    # RAS: i -> direita, j -> anterior, k -> superior.  V[s, l, p]: s para baixo, l para a esquerda, p para trás.
    a = np.zeros((4, 5, 6), np.uint8)
    a[0, 4, 5] = 1                # i=0: extremo ESQUERDO do paciente; j máx: anterior; k máx: superior
    v = to_view(a)
    assert v.shape == (6, 4, 5)
    s, l, p = np.argwhere(v)[0]
    assert (s, l, p) == (0, 3, 0)  # topo da imagem; última coluna da PA (esquerda do paciente); frente do perfil


def _synthetic_case():
    """Tórax de elipsoides no referencial V (voxel 3 mm), DRR vazio: valida o caminho máscaras->recon->métrica."""
    S, Lw, P = 70, 80, 60
    lab = np.zeros((S, Lw, P), np.uint8)
    lab[_ball_e((S, Lw, P), (36, 22, 30), (24, 13, 18))] = GT_LABELS["right_lung"][0]
    lab[_ball_e((S, Lw, P), (36, 58, 30), (24, 13, 18))] = GT_LABELS["left_lung"][0]
    lab[_ball_e((S, Lw, P), (46, 44, 22), (10, 11, 10))] = GT_LABELS["heart"][0]
    lab[_ball_e((S, Lw, P), (36, 40, 46), (30, 4, 4))] = GT_LABELS["spine"][0]
    lab[_ball_e((S, Lw, P), (14, 40, 24), (10, 2, 2))] = GT_LABELS["trachea"][0]
    img = np.full((S * 2, Lw * 2), 100, np.uint8)
    return Case(cid="synth", vox=3.0, labels=lab, drr_pa=img, drr_lat=np.full((S * 2, P * 2), 100, np.uint8))


def _ball_e(shape, c, r):
    g = np.indices(shape)
    return sum(((g[i] - c[i]) / r[i]) ** 2 for i in range(3)) <= 1


def test_end_to_end_hull_on_ideal_masks():
    from bench.recon3d_gt.run import evaluate, ideal_inputs, run_method
    case = _synthetic_case()
    F, L = ideal_inputs(case)
    glb, vols, _ = run_method("hull", F, L)
    res = evaluate(case, glb, vols)
    for k in ("right_lung", "left_lung", "heart"):
        assert res[k]["present"], k
        assert res[k]["dice"] > 0.75, (k, res[k])
    # orientação: pulmão direito reconstruído do lado direito (Dice cruzado seria ~0)
    assert res["right_lung"]["dice"] > 0.75 and res["spine"]["present"]
    assert abs(res["heart"]["vol_err_pct"]) < 35


def test_realistic_lateral_merges_lungs():
    from bench.recon3d_gt.run import ideal_inputs
    F, L = ideal_inputs(_synthetic_case(), realistic=True)
    lk = {s.key for s in L.structures}
    assert "lung_field" in lk and "right_lung" not in lk
    assert {"right_lung", "left_lung"} <= {s.key for s in F.structures}
