import base64
import io
import time

import numpy as np
import pytest
import trimesh
from scipy import ndimage as ndi
from PIL import Image

from app.recon3d import reconstruct
from app.schemas import BodyRegion, RXImageAnalysis, RXView, Structure

@pytest.fixture(autouse=True)
def _hibrido_off_por_padrao(monkeypatch):
    # o híbrido (aorta do template) é padrão no app; aqui só os testes dele o ligam
    monkeypatch.setenv("MEDLENS_RECON3D_HYBRID", "off")


MM = 1.0  # mm por pixel (frontal e lateral)
W = H = 300
# elipsoides: (cx, cy, cz, rx, ry, rz)  x esq-dir, y cranio-caudal (linhas), z antero-posterior
ELL = {
    "left_lung": (+55, 150, 120, 45, 100, 90, "lung", "#88aaff"),
    "right_lung": (-55, 150, 120, 45, 100, 90, "lung", "#88aaff"),
    "heart": (+15, 190, 140, 45, 45, 40, "heart_vessels", "#ff4444"),
    "spine": (0, 150, 40, 15, 110, 15, "bone", "#eeeeee"),
}
TRACHEA = (0, 100, 90, 9, 50, 9)  # cilindro vertical


def _grid():
    return np.mgrid[0:H, 0:W]


def _enc(m):
    b = io.BytesIO()
    Image.fromarray((m * 255).astype(np.uint8)).save(b, "PNG")
    return base64.b64encode(b.getvalue()).decode()


def _proj_ell(e, axis):
    cx, cy, cz, rx, ry, rz = e[:6]
    r, c = _grid()
    if axis == "f":   # linhas=y, colunas=x
        return (((c - 150 - cx) / rx) ** 2 + ((r - cy) / ry) ** 2) <= 1
    return (((c - cz) / rz) ** 2 + ((r - cy) / ry) ** 2) <= 1  # lateral: colunas=z


def _build():
    fs, ls, vols = [], [], {}
    for k, e in ELL.items():
        cat, col = e[6], e[7]
        fs.append(Structure(key=k, label=k, category=cat, color=col, mask_png_b64=_enc(_proj_ell(e, "f"))))
        ls.append(Structure(key=k, label=k, category=cat, color=col, mask_png_b64=_enc(_proj_ell(e, "l"))))
        vols[k] = 4 / 3 * np.pi * e[3] * e[4] * e[5] / 1000
    # traqueia
    _, cy, cz, rx, hy, rz = TRACHEA
    r, c = _grid()
    fm = (np.abs(c - 150) <= rx) & (np.abs(r - cy) <= hy)
    lm = (np.abs(c - cz) <= rz) & (np.abs(r - cy) <= hy)
    fs.append(Structure(key="trachea", label="trachea", category="airway", color="#ffffff", mask_png_b64=_enc(fm)))
    ls.append(Structure(key="trachea", label="trachea", category="airway", color="#ffffff", mask_png_b64=_enc(lm)))
    vols["trachea"] = np.pi * rx * rz * 2 * hy / 1000
    img = _enc(np.zeros((H, W)))
    mk = lambda v, s: RXImageAnalysis(instance_id=v, view=RXView.PA if v == "f" else RXView.LATERAL,
                                      region=BodyRegion.CHEST, image_png_b64=img, width=W, height=H,
                                      pixel_spacing_mm=[MM, MM], structures=s)
    return mk("f", fs), mk("l", ls), vols


def test_reconstruct_synthetic():
    f, l, vols = _build()
    t = time.time()
    glb, meshes, method = reconstruct(f, l)
    dt = time.time() - t
    assert dt < 20
    sc = trimesh.load(io.BytesIO(glb), file_type="glb")
    names = set(sc.geometry.keys()) | set(sc.graph.nodes_geometry)
    got = {m.key: m.volume_ml for m in meshes}
    for k, v in vols.items():
        assert k in got, k
        assert any(k in n for n in names), k
        err = (got[k] - v) / v
        print(f"{k}: true {v:.0f} ml, got {got[k]:.0f} ml, err {err:+.1%}")
        assert abs(err) < 0.35, (k, err)
    assert "visual hull" in method and "Limitações" in method


def test_single_view_structure_flagged():
    f, l, _ = _build()
    l.structures = [s for s in l.structures if s.key != "heart"]
    glb, meshes, method = reconstruct(f, l)
    heart = [m for m in meshes if m.key == "heart"]
    assert heart and "1 incidência" in heart[0].label


def test_costelas_e_hemidiafragmas_so_na_pa_nao_viram_blocos():
    f, l, vols = _build()
    r, c = _grid()
    ribs = np.zeros((H, W), bool)
    for y in range(80, 230, 20):   # arcos de costela atravessando os dois pulmões
        ribs |= (np.abs(r - y) <= 3) & (np.abs(c - 150) <= 100)
    band = (r >= 238) & (r <= 250)
    f.structures += [
        Structure(key="ribs", label="costelas", category="bone", color="#dddddd", mask_png_b64=_enc(ribs)),
        Structure(key="left_diaphragm", label="hemidiafragma esquerdo", category="diaphragm", color="#ffaa00",
                  mask_png_b64=_enc(band & (c >= 150))),
        Structure(key="right_diaphragm", label="hemidiafragma direito", category="diaphragm", color="#ffaa00",
                  mask_png_b64=_enc(band & (c < 150)))]
    l.structures.append(Structure(key="diaphragm", label="diafragma", category="diaphragm", color="#ffaa00",
                                  mask_png_b64=_enc(band & (c >= 40) & (c <= 200))))
    glb, meshes, method = reconstruct(f, l)
    got = {m.key: m for m in meshes}
    lung = got["left_lung"].volume_ml + got["right_lung"].volume_ml
    if "ribs" in got:
        assert got["ribs"].volume_ml < 0.15 * lung, (got["ribs"].volume_ml, lung)
        assert "estimativa" in got["ribs"].label
    for k in ("left_diaphragm", "right_diaphragm"):
        assert k in got and "estimativa" not in got[k].label   # tem profundidade real do perfil
        assert got[k].volume_ml < 0.15 * lung, (k, got[k].volume_ml)
    assert "diaphragm" not in got
    sc = trimesh.load(io.BytesIO(glb), file_type="glb")
    for n, g in sc.geometry.items():
        if "ribs" in n:
            assert g.visual.material.baseColorFactor[3] <= 0.4 * 255 + 1


def _label(s):
    return {"left_lung": "pulmão esquerdo", "right_lung": "pulmão direito", "heart": "coração",
            "spine": "coluna", "trachea": "traqueia"}[s]


def _pt(a):
    for s in a.structures:
        s.label = _label(s.key)
    return a


def test_lateral_so_pulmoes_monta_o_que_existe_e_rotula_ausentes():
    f, l, _ = _build()
    _pt(f)
    # perfil heurístico parcial: só campo pulmonar (coração/coluna/traqueia falharam)
    l.structures = [s for s in l.structures if "lung" in s.key]
    glb, meshes, method = reconstruct(f, l)
    got = {m.key: m for m in meshes}
    assert {"left_lung", "right_lung", "heart", "spine", "trachea"} <= set(got)
    for k in ("heart", "spine", "trachea"):
        assert "ausente no perfil" in got[k].label, got[k].label
        assert "1 incidência" in got[k].label
    for k in ("left_lung", "right_lung"):
        assert "estimativa" not in got[k].label
    assert "Estruturas ausentes no perfil: coração, coluna, traqueia." in method
    assert "orientação anteroposterior assumida" in method.lower()  # sem coluna/coração no perfil: assumida, não medida


def test_estrutura_estimada_nao_e_opaca_como_se_fosse_medida():
    f, l, _ = _build()
    l.structures = [s for s in l.structures if "lung" in s.key]
    glb, _, _ = reconstruct(f, l)
    sc = trimesh.load(io.BytesIO(glb), file_type="glb")
    heart = [g for n, g in sc.geometry.items() if "heart" in n][0]
    assert heart.visual.material.baseColorFactor[3] < 255
    lung = [g for n, g in sc.geometry.items() if "left_lung" in n][0]
    assert lung.visual.material.baseColorFactor[3] < 255  # pulmão já era translúcido


def test_orientacao_do_perfil_vem_do_quality_quando_ha_so_pulmao():
    f, l, _ = _build()
    l.structures = [s for s in l.structures if "lung" in s.key]
    l.quality = {"orientação": "coluna à direita da imagem (estimada)"}
    _, _, method = reconstruct(f, l)
    assert "assumida" not in method.split("Orientação", 1)[1].split(".")[0]
    assert "Orientação anteroposterior do perfil: coluna à direita da imagem" in method


def test_perfil_sem_mascaras_da_mensagem_util_e_422():
    from fastapi import HTTPException

    f, l, _ = _build()
    l.structures = []
    with pytest.raises(ValueError) as ei:
        reconstruct(f, l)
    msg = str(ei.value)
    assert "perfil" in msg and "PA" in msg and "incidência" in msg
    assert isinstance(ei.value, HTTPException) and ei.value.status_code == 422


def test_frontal_sem_mascaras_pede_pa():
    f, l, _ = _build()
    f.structures = []
    with pytest.raises(ValueError) as ei:
        reconstruct(f, l)
    assert "PA" in str(ei.value) and "incidência" in str(ei.value)


def test_sem_nenhuma_mascara_nas_duas():
    f, l, _ = _build()
    f.structures, l.structures = [], []
    with pytest.raises(ValueError) as ei:
        reconstruct(f, l)
    assert "nenhuma" in str(ei.value).lower()


def test_estrutura_segmentada_mas_nao_reconstruida_e_declarada():
    """Máscara real fina demais para o voxel some do 3D: o método deve dizer, não omitir em silêncio."""
    f, l, _ = _build()
    _pt(f)
    thin = np.zeros((H, W))
    thin[60:140, 150] = 1                      # traqueia de 1 px de largura (< voxel de 2 mm)
    for s in f.structures:
        if s.key == "trachea":
            s.mask_png_b64 = _enc(thin)
    _, meshes, method = reconstruct(f, l)
    assert "trachea" not in {m.key for m in meshes}
    assert "Estruturas segmentadas que não puderam ser reconstruídas: traqueia." in method


def _tex(glb):
    import json
    import struct

    n = struct.unpack("<I", glb[12:16])[0]
    return json.loads(glb[20:20 + n])["scenes"][0]["extras"]["medlens_texture"]


def _mask_of(a, key):
    from app.recon3d import _decode

    s = [x for x in a.structures if x.key == key][0]
    return _decode(s, a.width, a.height)


def test_textura_expoe_projecao_pa_e_perfil_que_cai_dentro_das_mascaras():
    """Vértices das malhas, projetados pelos coeficientes exportados, caem sobre pixels da máscara de origem."""
    f, l, _ = _build()
    glb, meshes, _ = reconstruct(f, l)
    tex = _tex(glb)
    assert tex["frontal"]["w"] == W and tex["lateral"]["w"] == W
    assert tex["frontal"]["png_b64"] and tex["lateral"]["png_b64"]
    sc = trimesh.load(io.BytesIO(glb), file_type="glb")
    for key in ("left_lung", "heart", "spine"):
        g = [g for n, g in sc.geometry.items() if key in n][0]
        v = np.asarray(g.vertices)
        fm, lm = _mask_of(f, key), _mask_of(l, key)
        fx, fy = tex["frontal"], tex["lateral"]
        cf = fx["col"][0] + fx["col"][1] * v[:, 0]
        rf = fx["row"][0] + fx["row"][1] * v[:, 1]
        cl = fy["col"][0] + fy["col"][1] * v[:, 2]
        rl = fy["row"][0] + fy["row"][1] * v[:, 1]

        def inside(m, r, c):
            m = ndi.binary_dilation(m, iterations=2)  # a malha suavizada pode passar ~1-2 px do contorno
            ri, ci = np.round(r).astype(int), np.round(c).astype(int)
            ok = (ri >= 0) & (ri < H) & (ci >= 0) & (ci < W)
            hit = np.zeros(len(r), bool)
            hit[ok] = m[ri[ok], ci[ok]]
            return hit.mean()

        assert inside(fm, rf, cf) > 0.9, (key, "frontal")
        assert inside(lm, rl, cl) > 0.9, (key, "lateral")


def test_textura_so_pa_quando_nao_ha_perfil_com_imagem():
    f, l, _ = _build()
    l.image_png_b64 = ""
    glb, _, method = reconstruct(f, l)
    tex = _tex(glb)
    assert "lateral" not in tex and "frontal" in tex
    assert "imagem real só da PA" in method


# ---------------------------------------------------------------- template BodyParts3D atrás de flag (padrão off)
def test_template_flag_off_nao_chama_o_template(monkeypatch):
    from app.recon3d import proto_adapter

    monkeypatch.delenv("MEDLENS_RECON3D_TEMPLATE", raising=False)
    monkeypatch.setattr(proto_adapter, "reconstruct_template", lambda f, l: pytest.fail("template chamado sem flag"))
    f, l, _ = _build()
    assert "visual hull" in reconstruct(f, l)[2]


def test_template_flag_on_usa_o_template(monkeypatch):
    from app.recon3d import proto_adapter

    monkeypatch.setenv("MEDLENS_RECON3D_TEMPLATE", "1")
    monkeypatch.setattr(proto_adapter, "reconstruct_template", lambda f, l: (b"glb", [], "template"))
    f, l, _ = _build()
    assert reconstruct(f, l) == (b"glb", [], "template")


def test_template_flag_on_falha_cai_no_visual_hull(monkeypatch):
    from app.recon3d import proto_adapter

    def _boom(f, l):
        raise FileNotFoundError("bp3d_thorax_template.npz")
    monkeypatch.setenv("MEDLENS_RECON3D_TEMPLATE", "1")
    monkeypatch.setattr(proto_adapter, "reconstruct_template", _boom)
    f, l, _ = _build()
    assert "visual hull" in reconstruct(f, l)[2]


# ---------------------------------------------------------------- híbrido: aorta do template (MEDLENS_RECON3D_HYBRID)
def _fake_template(shift=(7.0, 3.0, -5.0), with_aorta=True):
    """Template falso: pulmões iguais aos do hull deslocados por `shift`, mais uma aorta (cilindro)."""
    def _fn(f, l):
        base = reconstruct_hull_scene(f, l)
        sc = trimesh.Scene()
        for k, g in base.geometry.items():
            if "lung" in k:
                m = g.copy()
                m.apply_translation(shift)
                sc.add_geometry(m, node_name=k, geom_name=k)
        meshes = []
        if with_aorta:
            a = trimesh.creation.cylinder(radius=8, height=120, transform=trimesh.transformations.rotation_matrix(np.pi / 2, [1, 0, 0]))
            a.apply_translation(np.array(shift) + np.array([0.0, 30.0, 0.0]))
            sc.add_geometry(a, node_name="aorta", geom_name="aorta")
            from app.schemas import Recon3DMesh
            meshes.append(Recon3DMesh(key="aorta", label="Aorta", color="#cc0000", volume_ml=1.0))
        return sc.export(file_type="glb"), meshes, "template"
    return _fn


def reconstruct_hull_scene(f, l):
    import os
    old = os.environ.get("MEDLENS_RECON3D_HYBRID")
    os.environ["MEDLENS_RECON3D_HYBRID"] = "off"   # senão o híbrido chamaria o template falso recursivamente
    try:
        glb, _, _ = reconstruct(f, l)
    finally:
        os.environ["MEDLENS_RECON3D_HYBRID"] = old
    return trimesh.load(io.BytesIO(glb), file_type="glb", force="scene")


def _aorta_synthetic():
    f, l, vols = _build()
    k = "aorta"
    ell = (-10, 120, 70, 12, 80, 12)
    for a, ax in ((f, "f"), (l, "l")):
        a.structures.append(Structure(key=k, label="Aorta", category="heart_vessels", color="#cc0000",
                                      mask_png_b64=_enc(_proj_ell(ell, ax))))
    return f, l


def test_hibrido_troca_aorta_pelo_template_alinhado_aos_pulmoes(monkeypatch):
    from app.recon3d import proto_adapter
    f, l = _aorta_synthetic()
    glb_h, out_h, _ = reconstruct(f, l)                     # hull puro (fixture: off)
    sc_h = trimesh.load(io.BytesIO(glb_h), file_type="glb", force="scene")
    monkeypatch.setenv("MEDLENS_RECON3D_HYBRID", "aorta")
    monkeypatch.setattr(proto_adapter, "reconstruct_template", _fake_template())
    glb, out, method = reconstruct(f, l)
    sc = trimesh.load(io.BytesIO(glb), file_type="glb", force="scene")
    assert set(sc.geometry) == set(sc_h.geometry)
    # aorta virou o cilindro do template, alinhado: o deslocamento do template (shift) foi desfeito
    ao = sc.geometry["aorta"]
    assert abs(ao.bounds[1][1] - ao.bounds[0][1] - 120) < 3     # o cilindro do template (eixo y) veio intacto
    ch = np.average([g.center_mass for k, g in sc_h.geometry.items() if "lung" in k], axis=0)
    assert np.allclose(ao.center_mass, [0.0, 30.0, 0.0], atol=1)  # shift do template desfeito
    # pulmões idênticos ao hull
    assert np.allclose(sc.geometry["left_lung"].vertices, sc_h.geometry["left_lung"].vertices)
    lab = {m.key: m.label for m in out}["aorta"]
    assert "atlas BodyParts3D (CC BY-SA)" in lab
    assert "Híbrido: aorta" in method and "visual hull" in method
    assert {m.key: m.label for m in out_h}["aorta"] == "Aorta"


def test_hibrido_mantem_textura(monkeypatch):
    from app.recon3d import proto_adapter
    f, l = _aorta_synthetic()
    monkeypatch.setenv("MEDLENS_RECON3D_HYBRID", "aorta")
    monkeypatch.setattr(proto_adapter, "reconstruct_template", _fake_template())
    glb, _, _ = reconstruct(f, l)
    assert "frontal" in _tex(glb)


@pytest.mark.parametrize("modo", ["aorta", "aorta,spine", "1"])
def test_hibrido_falha_do_template_cai_no_hull_puro(monkeypatch, modo):
    from app.recon3d import proto_adapter
    f, l = _aorta_synthetic()
    ref = reconstruct(f, l)
    def _boom(f, l):
        raise FileNotFoundError("bp3d_thorax_template.npz")
    monkeypatch.setenv("MEDLENS_RECON3D_HYBRID", modo)
    monkeypatch.setattr(proto_adapter, "reconstruct_template", _boom)
    glb, out, method = reconstruct(f, l)
    assert [m.model_dump() for m in out] == [m.model_dump() for m in ref[1]]
    assert method == ref[2] and "Híbrido" not in method


def test_hibrido_off_nao_chama_o_template(monkeypatch):
    from app.recon3d import proto_adapter
    monkeypatch.setattr(proto_adapter, "reconstruct_template", lambda f, l: pytest.fail("template chamado"))
    for v in ("off", "0", "false"):
        monkeypatch.setenv("MEDLENS_RECON3D_HYBRID", v)
        f, l = _aorta_synthetic()
        assert "Híbrido" not in reconstruct(f, l)[2]


def test_hibrido_padrao_e_aorta(monkeypatch):
    from app.recon3d import _hybrid_keys
    monkeypatch.delenv("MEDLENS_RECON3D_HYBRID", raising=False)
    assert _hybrid_keys() == ["aorta"]
    monkeypatch.setenv("MEDLENS_RECON3D_HYBRID", "spine, aorta")
    assert _hybrid_keys() == ["aorta", "spine"]
    monkeypatch.setenv("MEDLENS_RECON3D_HYBRID", "lixo")
    assert _hybrid_keys() == []


def test_hibrido_sem_npz_nao_quebra(monkeypatch, tmp_path):
    from app.recon3d import proto_adapter, proto_template
    monkeypatch.setattr(proto_adapter, "_TPL", None)
    monkeypatch.setattr(proto_template, "DEFAULT_TEMPLATE", tmp_path / "nao_existe.npz")
    monkeypatch.setattr(proto_template.Template.__init__, "__defaults__", (tmp_path / "nao_existe.npz",))
    monkeypatch.setenv("MEDLENS_RECON3D_HYBRID", "aorta")
    f, l = _aorta_synthetic()
    assert "Híbrido" not in reconstruct(f, l)[2]


# ---------------------------------------------------------------- híbrido: escala, corte no diafragma e portão de sanidade
def _box(lo, hi):
    lo, hi = np.asarray(lo, float), np.asarray(hi, float)
    m = trimesh.creation.box(extents=hi - lo)
    m.apply_translation((lo + hi) / 2)
    return m


def _scene(**boxes):
    sc = trimesh.Scene()
    for k, (lo, hi) in boxes.items():
        sc.add_geometry(_box(lo, hi), node_name=k, geom_name=k)
    return sc


def test_escala_do_template_e_anisotropica_pela_razao_dos_pulmoes():
    from app.recon3d import _template_scale
    hull = _scene(left_lung=((0, 0, 0), (100, 200, 60)), right_lung=((-100, 0, 0), (0, 200, 60)))
    tpl = _scene(left_lung=((0, 0, 0), (200, 400, 60)), right_lung=((-200, 0, 0), (0, 400, 60)))
    assert np.allclose(_template_scale(hull, tpl), [0.5, 0.5, 1.0])
    assert _template_scale(hull, trimesh.Scene()) is None


def test_corte_no_diafragma_remove_o_que_esta_abaixo_e_fecha_a_malha():
    from app.recon3d import _clip_below
    cyl = trimesh.creation.cylinder(radius=8, height=400, transform=trimesh.transformations.rotation_matrix(np.pi / 2, [1, 0, 0]))  # eixo y, -200..200
    c = _clip_below(cyl, 0.0)
    assert c.bounds[0][1] >= -1e-6 and abs(c.bounds[1][1] - 200) < 1e-6
    assert c.is_volume and abs(c.volume - np.pi * 64 * 200) / (np.pi * 64 * 200) < 0.05
    assert _clip_below(cyl, 500.0) is None
    assert _clip_below(cyl, -500.0) is cyl


def _ctx():
    hull = _scene(left_lung=((0, 0, 0), (100, 200, 60)), right_lung=((-100, 0, 0), (0, 200, 60)),
                  spine=((-10, -20, -40), (10, 260, -10)), trachea=((-8, 150, 0), (8, 240, 20)))
    return hull, np.ones(3)


def test_portao_aceita_aorta_plausivel_e_rejeita_as_implausiveis():
    from app.recon3d import _aorta_plausible
    hull, sc1 = _ctx()
    assert _aorta_plausible(_box((-5, 10, 0), (30, 190, 40)), hull, sc1) is None
    assert "linha média" in _aorta_plausible(_box((60, 10, 0), (95, 190, 40)), hull, sc1)
    assert "traqueia" in _aorta_plausible(_box((-5, 10, 0), (30, 300, 40)), hull, sc1)
    assert "abaixo" in _aorta_plausible(_box((-5, -200, 0), (30, 190, 40)), hull, sc1)
    assert "curta" in _aorta_plausible(_box((-5, 10, 0), (30, 40, 40)), hull, sc1)
    assert "escala" in _aorta_plausible(_box((-5, 10, 0), (30, 190, 40)), hull, np.array([1.0, 0.2, 1.0]))


def test_portao_pediatrico_exige_escala_adulta():
    from app.recon3d import _aorta_plausible
    hull, sc1 = _ctx()
    ao = _box((-5, 10, 0), (30, 190, 40))
    assert "pediátrico" in _aorta_plausible(ao, hull, np.array([0.6, 0.6, 0.6]), age_months=96)
    assert _aorta_plausible(ao, hull, sc1, age_months=96) is None      # escala ~adulta passa
    assert _aorta_plausible(ao, hull, np.array([0.6, 0.6, 0.6]), age_months=240) is None  # adulto: só a faixa geral


def _fake_big_template(aorta_box, scale=1.0):
    def _fn(f, l):
        base = reconstruct_hull_scene(f, l)
        sc = trimesh.Scene()
        for k, g in base.geometry.items():
            if "lung" in k:
                m = g.copy()
                m.apply_scale(scale)
                sc.add_geometry(m, node_name=k, geom_name=k)
        sc.add_geometry(_box(*aorta_box), node_name="aorta", geom_name="aorta")
        from app.schemas import Recon3DMesh
        return sc.export(file_type="glb"), [Recon3DMesh(key="aorta", label="Aorta", color="#cc0000", volume_ml=1.0)], "t"
    return _fn


def test_hibrido_corta_aorta_no_diafragma_no_app(monkeypatch):
    from app.recon3d import proto_adapter
    f, l = _aorta_synthetic()
    lb = reconstruct_hull_scene(f, l)
    lung_lo = min(g.bounds[0][1] for k, g in lb.geometry.items() if "lung" in k)
    c = np.mean([g.center_mass for k, g in lb.geometry.items() if "lung" in k], axis=0)
    # aorta do template desce 300 mm abaixo dos pulmões (descendente/abdominal)
    box = (c + [-8, -300, -8], c + [8, 80, 8])
    monkeypatch.setenv("MEDLENS_RECON3D_HYBRID", "aorta")
    monkeypatch.setattr(proto_adapter, "reconstruct_template", _fake_big_template(box))
    glb, out, method = reconstruct(f, l)
    ao = trimesh.load(io.BytesIO(glb), file_type="glb", force="scene").geometry["aorta"]
    assert "Híbrido: aorta" in method
    assert ao.bounds[0][1] >= lung_lo - 1e-3


def test_hibrido_aorta_implausivel_cai_no_hull(monkeypatch):
    from app.recon3d import proto_adapter
    f, l = _aorta_synthetic()
    ref = reconstruct(f, l)                                           # hull puro
    c = np.mean([g.center_mass for k, g in reconstruct_hull_scene(f, l).geometry.items() if "lung" in k], axis=0)
    box = (c + [400, -10, -8], c + [420, 60, 8])                       # muito fora da linha média
    monkeypatch.setenv("MEDLENS_RECON3D_HYBRID", "aorta")
    monkeypatch.setattr(proto_adapter, "reconstruct_template", _fake_big_template(box))
    glb, out, method = reconstruct(f, l)
    assert "Híbrido" not in method
    assert [m.model_dump() for m in out] == [m.model_dump() for m in ref[1]]
