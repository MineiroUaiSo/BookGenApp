import base64
import io
from typing import Optional

import numpy as np
from PIL import Image

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response

from app.dicom.render import render_instance, to_png_bytes
from app.schemas import StudyInfo
from app.store import store

router = APIRouter()


@router.get("/studies", response_model=list[StudyInfo])
def list_studies():
    return store.list_studies()


@router.get("/studies/{study_id}", response_model=StudyInfo)
def get_study(study_id: str):
    s = store.get_study(study_id)
    if not s:
        raise HTTPException(404, "study not found")
    return s


@router.delete("/studies/{study_id}", status_code=204)
def delete_study(study_id: str):
    """Apaga o estudo: arquivos originais, instâncias e artefatos (direito de exclusão / minimização)."""
    if not store.delete_study(study_id):
        raise HTTPException(404, "study not found")
    return Response(status_code=204)


NORM_ARTIFACT = "rx_norm_{}.png"   # imagem normalizada pela análise (gravada por api/analysis.py::_analyze_images)
SOURCES = ("original", "analysis")


def _analysis_image(instance_id: str) -> np.ndarray:
    """Imagem 8-bit normalizada pela análise de RX (polaridade/rotação/recorte já corrigidos), a mesma sobre a qual
    as máscaras são desenhadas. 1º o artefato do estudo; senão, o resultado em memória da última análise."""
    study_id = store.study_of(instance_id)
    p = store.get_artifact(study_id, NORM_ARTIFACT.format(instance_id))
    raw: Optional[bytes] = p.read_bytes() if p else None
    if raw is None:
        from app.api import analysis as _an  # leitura apenas; o resultado vive em memória com teto (LRU)

        got = _an._LAST.get(("rx", study_id))
        res = got[0] if got else None
        for im in getattr(res, "images", None) or []:
            if im.instance_id == instance_id and im.image_png_b64:
                raw = base64.b64decode(im.image_png_b64.split(",")[-1])
                break
    if raw is None:
        raise HTTPException(409, "Analise o estudo primeiro: a imagem normalizada pela análise de RX ainda não "
                                 "existe para esta instância (POST /api/rx/{study_id}/analyze).")
    with Image.open(io.BytesIO(raw)) as im:
        return np.asarray(im.convert("L"))


@router.get("/rx/filters")
def rx_filters():
    """Especificação dos filtros de realce visual (id, rótulo, dica pt-BR, parâmetros com faixa/padrão)."""
    from app.rx.filters import filter_specs

    return filter_specs()


@router.get("/instances/{instance_id}/render.png")
def render_png(instance_id: str, wc: Optional[float] = None, ww: Optional[float] = None,
               filter: Optional[str] = None, strength: Optional[float] = None, sigma: Optional[float] = None,
               source: Optional[str] = None):
    """PNG da instância. Sem `filter`/`source` = comportamento original (arquivo + janela wc/ww).
    `source=analysis` usa a imagem normalizada pela análise (alinhada às máscaras; wc/ww não se aplicam);
    `filter` aplica um realce visual (app/rx/filters.py) — não altera medidas nem segmentação."""
    from app.rx.filters import FILTER_IDS, apply_filter

    if source is not None and source not in SOURCES:
        raise HTTPException(422, f"source inválido '{source}'; válidos: {', '.join(SOURCES)}")
    if filter is not None and filter not in FILTER_IDS:
        raise HTTPException(422, f"filtro desconhecido '{filter}'; válidos: {', '.join(FILTER_IDS)}")
    try:
        store.instance_meta(instance_id)
    except KeyError:
        raise HTTPException(404, "instance not found")
    if source == "analysis":
        arr = _analysis_image(instance_id)
    else:
        try:
            arr, _, _ = render_instance(instance_id, wc, ww, gray=filter is not None)
        except KeyError:
            raise HTTPException(404, "instance not found")
        except ValueError as e:
            raise HTTPException(415, str(e))
        except RuntimeError as e:
            raise HTTPException(422, str(e))
    if filter is not None:
        try:
            arr = apply_filter(arr, filter, strength=strength, sigma=sigma)
        except ValueError as e:
            raise HTTPException(422, str(e))
    return Response(to_png_bytes(arr), media_type="image/png")
