"""Lote A (R6): filtros de realce visual (app/rx/filters.py) e GET /instances/{id}/render.png?filter=&source=."""
from __future__ import annotations

import base64
import io

import numpy as np
import pytest
from PIL import Image
from scipy import ndimage as ndi

from app.rx import filters as F
from fixtures_dicom import make_dx_dicom
from test_rx_phantoms import pa_phantom


@pytest.fixture(autouse=True)
def _heuristic(monkeypatch):
    monkeypatch.setenv("MEDLENS_RX_MODELS", "0")


def _rng_img(h=200, w=260, seed=0):
    rng = np.random.default_rng(seed)
    return (rng.random((h, w)) * 255).astype(np.uint8)


def _step(h=128, w=128):
    a = np.full((h, w), 60, np.uint8)
    a[:, w // 2:] = 200
    return a


def _png(arr: np.ndarray) -> bytes:
    buf = io.BytesIO()
    Image.fromarray(arr).save(buf, format="PNG")
    return buf.getvalue()


def _decode(content: bytes) -> np.ndarray:
    return np.asarray(Image.open(io.BytesIO(content)).convert("L"))


# ----------------------------------------------------------------- módulo
def test_specs_completas_e_dicas_sem_promessa_de_deteccao():
    ids = [f["id"] for f in F.FILTERS]
    assert ids == ["none", "clahe", "unsharp", "edges", "gradient", "log", "sobel", "invert", "bone", "soft"]
    for f in F.FILTERS:
        assert f["label"] and f["hint"]
        low = f["hint"].lower()
        assert "detect" not in low and "diagnóst" not in low and "normal" not in low
        for p in f["params"].values():
            assert p["min"] <= p["default"] <= p["max"]
    assert "não altera as medidas" in F.filter_specs()["aviso"]


@pytest.mark.parametrize("name", F.FILTER_IDS)
def test_forma_dtype_e_constante_sem_nan(name):
    img = _rng_img()
    out = F.apply_filter(img, name)
    assert out.shape == img.shape and out.dtype == np.uint8
    const = np.full((90, 70), 128, np.uint8)
    oc = F.apply_filter(const, name)
    assert oc.shape == const.shape and oc.dtype == np.uint8   # uint8 não carrega NaN; checa que não explodiu


def test_none_identidade_e_invert_involutivo():
    img = _rng_img()
    assert np.array_equal(F.apply_filter(img, "none"), img)
    assert np.array_equal(F.apply_filter(img, "invert"), 255 - img)
    assert np.array_equal(F.apply_filter(F.apply_filter(img, "invert"), "invert"), img)


def test_rgb_e_rgba_viram_cinza_mesma_altura_largura():
    rgb = np.dstack([_rng_img()] * 3)
    rgba = np.dstack([rgb, np.full(rgb.shape[:2], 255, np.uint8)])
    for a in (rgb, rgba):
        out = F.apply_filter(a, "edges")
        assert out.shape == a.shape[:2] and out.dtype == np.uint8


@pytest.mark.parametrize("name", ["edges", "sobel", "gradient"])
def test_degrau_responde_mais_na_borda(name):
    img = _step()
    out = F.apply_filter(img, name).astype(float)
    borda = out[10:-10, 60:68].mean()
    longe = np.r_[out[10:-10, 5:30].ravel(), out[10:-10, 100:123].ravel()].mean()
    assert borda > longe + 50


def test_log_pico_no_centro_de_disco_pequeno():
    h = w = 512                       # sigma=4 (escala 1024) = 2 px aqui; disco de raio ~ sigma*sqrt(2)
    yy, xx = np.mgrid[:h, :w]
    img = np.full((h, w), 50, np.uint8)
    img[(yy - 256) ** 2 + (xx - 256) ** 2 <= 3 ** 2] = 220
    raw = -ndi.gaussian_laplace(img.astype(np.float32), 2.0)
    cy, cx = np.unravel_index(np.argmax(raw), raw.shape)
    assert abs(cy - 256) <= 1 and abs(cx - 256) <= 1      # a resposta do LoG tem pico no centro do disco
    out = F.apply_filter(img, "log", sigma=4).astype(float)
    assert out[256, 256] == out.max()
    assert out[256, 256] > out[256, 268] + 80 and out[256, 256] > out[100, 100] + 80


def test_clahe_aumenta_contraste_local():
    rng = np.random.default_rng(1)
    base = np.full((256, 256), 100.0)
    base += 6 * np.sin(np.arange(256) / 3.0)[None, :]       # textura tênue
    img = np.clip(base + rng.normal(0, 1, base.shape), 0, 255).astype(np.uint8)
    out = F.apply_filter(img, "clahe", strength=2)
    patch = (slice(96, 160), slice(96, 160))
    assert out[patch].std() > img[patch].std() * 1.5


def test_bone_e_soft_mudam_a_imagem():
    img = (pa_phantom()[0] if isinstance(pa_phantom(), tuple) else pa_phantom())
    img = np.clip(img * 255 if img.max() <= 1.0 else img, 0, 255).astype(np.uint8)
    for n in ("bone", "soft", "unsharp"):
        assert not np.array_equal(F.apply_filter(img, n), img)


def test_parametros_invalidos():
    img = _rng_img()
    with pytest.raises(ValueError, match="desconhecido"):
        F.apply_filter(img, "xpto")
    with pytest.raises(ValueError, match="fora da faixa"):
        F.apply_filter(img, "edges", sigma=99)
    with pytest.raises(ValueError, match="fora da faixa"):
        F.apply_filter(img, "clahe", strength=float("nan"))
    # parâmetro que o filtro não usa é ignorado (o cliente pode mandar sempre)
    assert np.array_equal(F.apply_filter(img, "invert", sigma=99), 255 - img)


def test_sigma_escala_com_o_tamanho():
    """O mesmo sigma (em px de 1024) dá o mesmo aspecto numa imagem 2x maior."""
    small = _step(128, 128)
    big = np.kron(small, np.ones((2, 2), np.uint8))
    a = F.apply_filter(small, "gradient", sigma=4).astype(float)
    b = F.apply_filter(big, "gradient", sigma=4).astype(float)[::2, ::2]
    prof_a, prof_b = a[64, 40:90], b[64, 40:90]
    w_a, w_b = (prof_a > 128).sum(), (prof_b > 128).sum()
    assert abs(w_a - w_b) <= 2


def test_imagem_grande_reduz_e_reamplia():
    img = _rng_img(2300, 1200, seed=3)
    out = F.apply_filter(img, "sobel")
    assert out.shape == img.shape and out.dtype == np.uint8


# ----------------------------------------------------------------- endpoint
def _ingest_png(client, arr, name="pa.png"):
    r = client.post("/api/ingest", files=[("files", (name, _png(arr), "image/png"))])
    assert r.status_code == 200, r.text
    st = r.json()["studies"][0]
    return st["study_id"], st["series"][0]["instance_ids"][0]


def _ingest_dicom(client, tmp_path):
    p = make_dx_dicom(tmp_path / "pa.dcm", "PA")
    r = client.post("/api/ingest", files=[("files", ("pa.dcm", p.read_bytes(), "application/dicom"))])
    assert r.status_code == 200, r.text
    st = r.json()["studies"][0]
    return st["study_id"], st["series"][0]["instance_ids"][0]


def test_lista_de_filtros(client):
    j = client.get("/api/rx/filters").json()
    assert [f["id"] for f in j["filters"]] == list(F.FILTER_IDS)
    assert j["aviso"].startswith("Realce visual")


def test_retrocompatibilidade_sem_filtro(client, tmp_path):
    _, iid = _ingest_dicom(client, tmp_path)
    a = client.get(f"/api/instances/{iid}/render.png?wc=2000&ww=1000")
    assert a.status_code == 200 and a.headers["content-type"] == "image/png"
    from app.dicom.render import render_instance, to_png_bytes

    arr, _, _ = render_instance(iid, 2000, 1000, gray=False)
    assert a.content == to_png_bytes(arr)


def test_filtro_no_original_200_404_422(client, tmp_path):
    _, iid = _ingest_dicom(client, tmp_path)
    r = client.get(f"/api/instances/{iid}/render.png?filter=edges&sigma=3")
    assert r.status_code == 200 and _decode(r.content).shape == (128, 128)
    plain = _decode(client.get(f"/api/instances/{iid}/render.png").content)
    inv = _decode(client.get(f"/api/instances/{iid}/render.png?filter=invert").content)
    assert np.array_equal(inv, 255 - plain)
    r = client.get(f"/api/instances/{iid}/render.png?filter=xpto")
    assert r.status_code == 422 and "edges" in r.json()["detail"]
    assert client.get(f"/api/instances/{iid}/render.png?filter=edges&sigma=50").status_code == 422
    assert client.get(f"/api/instances/{iid}/render.png?source=foo").status_code == 422
    assert client.get("/api/instances/zzz-1/render.png?filter=edges").status_code == 404


def test_source_analysis_sem_analise_409(client, tmp_path):
    _, iid = _ingest_dicom(client, tmp_path)
    r = client.get(f"/api/instances/{iid}/render.png?filter=edges&source=analysis")
    assert r.status_code == 409 and "Analise o estudo primeiro" in r.json()["detail"]


def _fake_analysis(monkeypatch, transform):
    """analyze_image falso: a imagem 'normalizada' é transform(original) (simula inversão/rotação da análise)."""
    from app import rx as rx_pkg
    from app.rx._common import encode_png_b64
    from app.schemas import BodyRegion, RXImageAnalysis, RXView

    def fake(img, iid, ds=None, **kw):
        norm = np.ascontiguousarray(transform(img))
        return RXImageAnalysis(instance_id=iid, view=RXView.PA, region=BodyRegion.CHEST,
                               image_png_b64=encode_png_b64(norm), width=norm.shape[1], height=norm.shape[0])

    monkeypatch.setattr(rx_pkg, "analyze_image", fake)
    monkeypatch.setattr(rx_pkg, "study_findings", lambda images: [])


@pytest.mark.parametrize("transform", [lambda a: 255 - a, lambda a: np.rot90(a, 1), lambda a: np.rot90(255 - a, 3)],
                         ids=["invertida", "rotacionada", "invertida+rotacionada"])
def test_source_analysis_alinhado_a_legenda(client, monkeypatch, transform):
    """O filtro age sobre a MESMA imagem em que as máscaras são desenhadas (image_png_b64), não sobre o original."""
    _fake_analysis(monkeypatch, transform)
    orig = _rng_img(120, 180, seed=5)
    sid, iid = _ingest_png(client, orig)
    a = client.post(f"/api/rx/{sid}/analyze?ai=false", json={}).json()["images"][0]
    norm = np.asarray(Image.open(io.BytesIO(base64.b64decode(a["image_png_b64"]))))
    got = _decode(client.get(f"/api/instances/{iid}/render.png?source=analysis").content)
    assert got.shape == (a["height"], a["width"]) and np.array_equal(got, norm)
    inv = _decode(client.get(f"/api/instances/{iid}/render.png?filter=invert&source=analysis").content)
    assert np.array_equal(inv, 255 - norm)
    edges = _decode(client.get(f"/api/instances/{iid}/render.png?filter=edges&source=analysis").content)
    assert edges.shape == (a["height"], a["width"])


def test_source_analysis_le_artefato_e_sai_com_o_estudo(client, monkeypatch, tmp_path):
    """Com o gancho de api/analysis.py (patch A_rx_norm_artifact) o artefato rx_norm_<id>.png tem prioridade; ele vive
    em studies/<id>/artifacts e é apagado com o estudo (P1)."""
    from app.store import store

    sid, iid = _ingest_png(client, _rng_img(64, 64, seed=7))
    norm = np.full((50, 40), 77, np.uint8)
    store.put_artifact(sid, f"rx_norm_{iid}.png", _png(norm))
    got = _decode(client.get(f"/api/instances/{iid}/render.png?source=analysis").content)
    assert np.array_equal(got, norm)
    assert client.delete(f"/api/studies/{sid}").status_code == 204
    assert store.get_artifact(sid, f"rx_norm_{iid}.png") is None
    assert client.get(f"/api/instances/{iid}/render.png?source=analysis").status_code == 404


def test_analise_real_heuristica_alinha(client):
    """Caminho real (sem falsos): imagem invertida (fundo claro) passa pela análise; source=analysis devolve
    exatamente a imagem das máscaras."""
    pa = pa_phantom()
    pa = pa[0] if isinstance(pa, tuple) else pa
    pa = np.clip(pa * 255 if pa.max() <= 1.0 else pa, 0, 255).astype(np.uint8)
    sid, iid = _ingest_png(client, 255 - pa)
    a = client.post(f"/api/rx/{sid}/analyze?ai=false", json={}).json()["images"][0]
    norm = np.asarray(Image.open(io.BytesIO(base64.b64decode(a["image_png_b64"]))).convert("L"))
    got = _decode(client.get(f"/api/instances/{iid}/render.png?source=analysis&filter=none").content)
    assert np.array_equal(got, norm)
