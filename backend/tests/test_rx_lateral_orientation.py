"""Orientação do perfil sem tag (lado da coluna na imagem): pistas combinadas + desfecho 'indeterminado'.
Fantomas sintéticos apenas (sem imagem real nem dado de paciente)."""
from __future__ import annotations

import numpy as np
from skimage.filters import gaussian

from app.rx import seg_heuristic as H
from tests.test_rx_seg_lateral import _phantom

HH, WW = 512, 420


def _anatomic(spine_left: bool = True, humerus: bool = False) -> np.ndarray:
    """Perfil com coluna à esquerda (ou espelhado): recesso costofrênico posterior mais baixo, coração indentando o
    campo pulmonar na parte ântero-inferior, coluna densa atrás. `humerus`: braço elevado, muito denso, ao lado
    ANTERIOR do campo (o que enganava a regra antiga de faixa clara)."""
    yy, xx = np.mgrid[0:HH, 0:WW]
    s = np.full((HH, WW), 0.03)
    s[(xx > 50) & (xx < 400)] = 0.62
    # diafragma inclinado: fundo do pulmão desce para trás (x pequeno = posterior)
    bottom = 330 + (335 - xx) * 0.25
    lung = (xx > 135) & (xx < 335) & (yy > 80) & (yy < bottom)
    s[lung] = 0.22
    heart = ((xx - 320) / 70.0) ** 2 + ((yy - 330) / 75.0) ** 2 <= 1.0
    s[heart & lung] = 0.62                      # o coração recorta o campo (fica fora da máscara de ar) ...
    s[lung & ~heart & (xx > 240) & (yy > 230)] = 0.33     # ... e adensa o terço ântero-inferior do campo
    s[(xx > 85) & (xx < 125) & (yy > 30)] = 0.85
    s[(xx > 345) & (xx < 358) & (yy > 100) & (yy < 330)] = 0.85
    if humerus:
        s[(xx > 340) & (xx < 410) & (yy > 40) & (yy < 300)] = 0.97
    s = gaussian(s, sigma=1.5).astype(np.float32)
    return s if spine_left else s[:, ::-1].copy()


def _old_strip_rule(s: np.ndarray) -> str:
    lung = H.find_single_dark(s)["mask"]
    ys, xs = np.nonzero(lung)
    r0, r1, c0, c1 = ys.min(), ys.max(), xs.min(), xs.max()
    sw = int(0.10 * s.shape[1])
    lm, rm = s[r0:r1 + 1, max(0, c0 - sw):c0].mean(), s[r0:r1 + 1, c1 + 1:c1 + 1 + sw].mean()
    return "left" if lm > rm else "right"


def test_pistas_anatomicas_concordam_e_decidem_com_confianca():
    for left in (True, False):
        o = H.lateral_orientation(_anatomic(spine_left=left))
        assert o["posterior"] == ("left" if left else "right")
        assert o["confident"]
        assert o["cues"]["notch"] * (-1 if left else 1) > 0          # coração anterior
        assert o["cues"]["recess"] * (-1 if left else 1) > 0         # recesso posterior mais baixo


def test_espelhar_inverte_o_escore():
    s = _anatomic()
    a, b = H.lateral_orientation(s), H.lateral_orientation(s[:, ::-1].copy())
    assert a["posterior"] != b["posterior"]
    assert abs(a["score"] + b["score"]) < 0.05 * max(1.0, abs(a["score"]))


def test_umero_elevado_anterior_nao_inverte_a_orientacao():
    s = _anatomic(humerus=True)
    assert _old_strip_rule(s) == "right"          # a regra antiga (só faixa clara) erra este caso
    o = H.lateral_orientation(s)
    assert o["posterior"] == "left"
    assert o["cues"]["bright"] > 0                # a pista de brilho discorda ...
    assert o["confident"]                         # ... mas coração (recorte + densidade) vence


def test_sem_pistas_fica_indeterminado_e_sem_priors_de_coluna_esterno():
    yy, xx = np.mgrid[0:HH, 0:WW]
    s = np.full((HH, WW), 0.03)
    s[(xx > 50) & (xx < 400)] = 0.62
    s[(xx > 135) & (xx < 335) & (yy > 80) & (yy < 360)] = 0.22
    s = gaussian(s, sigma=1.5).astype(np.float32)
    o = H.lateral_orientation(s)
    assert not o["confident"]
    m = H.segment_chest_lateral(s)
    assert m is not None
    assert int(m["_posterior_conf"][0]) == 0
    assert "spine" not in m and "sternum" not in m
    assert "lung_field" in m


def test_tag_dicom_e_sempre_confiavel():
    s, _ = _phantom()
    m = H.segment_chest_lateral(s, "right")
    assert int(m["_posterior"][0]) == 1 and int(m["_posterior_conf"][0]) == 1


def test_fantoma_legado_sem_tag_continua_com_coluna_a_esquerda():
    s, _ = _phantom()
    m = H.segment_chest_lateral(s)
    assert int(m["_posterior"][0]) == 0 and int(m["_posterior_conf"][0]) == 1
    assert "spine" in m
