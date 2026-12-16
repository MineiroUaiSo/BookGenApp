"""Testes do protótipo de deformação de template (app/recon3d/proto_template.py). Não tocam no recon3d de produção."""
import numpy as np
import pytest

from app.recon3d.proto_template import DEFAULT_TEMPLATE, Template, fit, to_meshes, to_glb, predict_depth_from_pa

pytestmark = pytest.mark.skipif(not DEFAULT_TEMPLATE.exists(), reason="template BP3D não gerado (proto/build_bp3d_template.py)")

KEYS = ["right_lung", "left_lung", "heart", "trachea", "spine", "sternum"]


def _dice(a, b):
    return 2 * (a & b).sum() / max(a.sum() + b.sum(), 1)


@pytest.fixture(scope="module")
def tpl():
    return Template()


def _synthetic(tpl, scale_x=1.0, shift=0):
    """Projeta o próprio template (ou uma versão alargada) em PA e perfil, no grid de 2 mm."""
    F, L = {}, {}
    nz, nx, na = next(iter(tpl.vol.values())).shape
    for k in KEYS:
        v = tpl.vol[k]
        pa = v.any(2)
        if scale_x != 1.0:
            from scipy import ndimage as ndi
            pa = ndi.zoom(pa.astype(np.float32), (1, scale_x), order=1) > 0.5
            pa = pa[:, :nx] if pa.shape[1] >= nx else np.pad(pa, ((0, 0), (0, nx - pa.shape[1])))
        F[k] = np.roll(pa, shift, 0)
        if k not in ("right_lung", "left_lung"):
            L[k] = np.roll(v.any(1), shift, 0)
    return F, L


def test_template_loads_and_is_oriented(tpl):
    from scipy import ndimage as ndi
    assert tpl.vol["right_lung"].shape == tpl.vol["heart"].shape
    cr = ndi.center_of_mass(tpl.vol["right_lung"])[1]
    cl = ndi.center_of_mass(tpl.vol["left_lung"])[1]
    assert cr < tpl.xmid < cl                      # pulmão direito à esquerda da imagem PA
    assert ndi.center_of_mass(tpl.vol["sternum"])[2] > ndi.center_of_mass(tpl.vol["spine"])[2]   # esterno à frente


def test_fit_recovers_silhouettes(tpl):
    F, L = _synthetic(tpl, shift=7)                # patient = template deslocado 14 mm na vertical
    vols = fit(tpl, F, L, 2.0, 2.0, 2.0, keys=KEYS)
    assert set(KEYS) <= set(vols)
    for k in KEYS:
        assert _dice(vols[k].project("pa", F[k].shape), F[k]) > 0.93, k
        if k in L:
            assert _dice(vols[k].project("lat", L[k].shape), L[k]) > 0.93, k


def test_lungs_get_depth_from_template_when_lateral_has_no_lung(tpl):
    F, L = _synthetic(tpl)
    vols = fit(tpl, F, L, 2.0, 2.0, 2.0, keys=KEYS)
    true = tpl.vol["right_lung"].sum()
    got = vols["right_lung"].arr.sum()
    assert 0.8 < got / true < 1.2                  # profundidade vem do quadro coluna-esterno, não de um prior fixo


def test_wider_patient_scales_x_only(tpl):
    F, L = _synthetic(tpl, scale_x=1.2)
    vols = fit(tpl, F, L, 2.0, 2.0, 2.0, keys=KEYS)
    w = np.where(vols["heart"].arr.any((0, 2)))[0]
    w0 = np.where(tpl.vol["heart"].any((0, 2)))[0]
    assert 1.1 < (w.max() - w.min() + 1) / (w0.max() - w0.min() + 1) < 1.3
    d = np.where(vols["heart"].arr.any((0, 1)))[0]
    d0 = np.where(tpl.vol["heart"].any((0, 1)))[0]
    assert abs((d.max() - d.min() + 1) / (d0.max() - d0.min() + 1) - 1) < 0.1   # AP veio do perfil


def test_mesh_and_glb(tpl):
    F, L = _synthetic(tpl)
    vols = fit(tpl, F, L, 2.0, 2.0, 2.0, keys=["heart", "left_lung", "spine", "sternum", "right_lung", "trachea"])
    ms = to_meshes(vols, 2.0, 2.0, 2.0)
    assert "heart" in ms and ms["heart"].is_volume
    assert 150 < abs(ms["heart"].volume) / 1000 < 600
    assert len(to_glb(ms)) > 1000


def test_pa_only_depth_prediction(tpl):
    F, L = _synthetic(tpl)
    d = predict_depth_from_pa(tpl, F, "heart", 2.0, 2.0, "iso")
    true = tpl.vol["heart"].any(1)
    rows = [r for r in d if true[r].any()]
    assert rows
    r = rows[len(rows) // 2]
    assert abs(d[r] - 2.0 * true[r].sum()) / (2.0 * true[r].sum()) < 0.3


def test_adapter_contract(tpl):
    import base64, io
    import trimesh
    from PIL import Image
    from app.recon3d.proto_adapter import reconstruct_template
    from app.schemas import BodyRegion, RXImageAnalysis, RXView, Structure

    def enc(m):
        b = io.BytesIO()
        Image.fromarray((m * 255).astype(np.uint8)).save(b, "PNG")
        return base64.b64encode(b.getvalue()).decode()

    F, L = _synthetic(tpl)
    cat = {"right_lung": "lung", "left_lung": "lung", "heart": "heart_vessels", "trachea": "airway", "spine": "bone", "sternum": "bone"}

    def ana(M, view):
        h, w = next(iter(M.values())).shape
        return RXImageAnalysis(instance_id=view.value, view=view, region=list(BodyRegion)[0], image_png_b64=enc(np.zeros((h, w))),
                               width=w, height=h, pixel_spacing_mm=[2.0, 2.0],
                               structures=[Structure(key=k, label=k, category=cat[k], color="#aaaaaa", mask_png_b64=enc(m)) for k, m in M.items()])

    glb, out, method = reconstruct_template(ana(F, RXView.PA), ana(L, RXView.LATERAL))
    keys = {o.key for o in out}
    assert {"heart", "right_lung", "left_lung", "spine"} <= keys
    assert all(o.volume_ml and o.volume_ml > 0 for o in out)
    sc = trimesh.load(io.BytesIO(glb), file_type="glb", force="scene")
    assert "frontal" in sc.metadata["medlens_texture"] and "lateral" in sc.metadata["medlens_texture"]
    assert "template" in method.lower()
