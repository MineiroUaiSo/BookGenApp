"""Segmentacao de RX por ONNX (onnxruntime, sem torch) — treinada nos notebooks do lote G (train_rx). DESLIGADA por padrao.

Ativacao: MEDLENS_RX_SEG_BACKEND = pspnet (padrao: nao usa ONNX) | onnx (ONNX antes de PSPNet/heuristica) | auto
(= onnx quando houver pesos validos). Pesos: MEDLENS_RX_ONNX_FRONTAL / MEDLENS_RX_ONNX_PERFIL (alias ..._LATERAL) com o
caminho do .onnx, ou <repo>/weights/medlens_rx_{frontal,perfil}.onnx. Ao lado do .onnx deve existir o model card
(`<nome>.model_card.json` ou `model_card.json`): o sha256 do .onnx e conferido contra ele (divergente -> recusa).

Contrato igual ao dos segmentadores atuais: dict {chave: mascara bool na resolucao de trabalho `work`}; o perfil traz ainda
`_posterior` (np.array([1]) se a coluna esta a direita da imagem) e `_estimativa` (vazia: tudo vem do modelo). Qualquer
problema (flag desligada, sem onnxruntime/pesos, sha diferente, erro de inferencia, mascara implausivel) -> None: quem
chama mantem o caminho atual. MODO PEDIATRICO NUNCA USA ONNX: os modelos foram treinados em adultos e nao foram validados
em criancas (`pediatric=True` -> None; o oneshot pediatrico tambem roda com use_model=False).
Ferramenta de apoio/ensino; nao e dispositivo medico.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
from pathlib import Path
from typing import Optional

import numpy as np

log = logging.getLogger(__name__)

ENV_BACKEND = "MEDLENS_RX_SEG_BACKEND"
ENV_FRONTAL = "MEDLENS_RX_ONNX_FRONTAL"
ENV_PERFIL = ("MEDLENS_RX_ONNX_PERFIL", "MEDLENS_RX_ONNX_LATERAL")
ENV_SHOW_UNRELIABLE = "MEDLENS_RX_ONNX_SHOW_UNRELIABLE"   # =1 mostra estruturas "nao confiaveis" (Dice de validacao < 0,5)
DEFAULT_NAMES = {"frontal": "medlens_rx_frontal.onnx", "perfil": "medlens_rx_perfil.onnx"}
REPO = Path(__file__).resolve().parents[3]

_state: dict = {}


def backend() -> str:
    v = os.environ.get(ENV_BACKEND, "pspnet").strip().lower()
    return v if v in ("pspnet", "onnx", "auto") else "pspnet"


def backend_enabled() -> bool:
    """True quando o ONNX deve ser tentado (flag onnx/auto)."""
    return backend() in ("onnx", "auto")


def weights_path(kind: str) -> Optional[Path]:
    envs = (ENV_FRONTAL,) if kind == "frontal" else ENV_PERFIL
    for e in envs:
        v = os.environ.get(e)
        if v:
            return Path(v).expanduser()
    p = REPO / "weights" / DEFAULT_NAMES[kind]
    return p if p.exists() else None


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _card_for(p: Path) -> Optional[dict]:
    for c in (p.with_name(p.stem + ".model_card.json"), p.with_name("model_card.json")):
        if c.exists():
            try:
                card = json.loads(c.read_text(encoding="utf-8"))
            except Exception as e:
                log.warning("model card ilegivel %s: %s", c, e)
                return None
            if card.get("name") in (None, p.name):
                return card
    return None


def _load(kind: str):
    """Sessao + card em cache por (caminho, mtime). None se algo falhar."""
    p = weights_path(kind)
    if p is None or not p.exists():
        return None
    key = (kind, str(p), p.stat().st_mtime_ns)
    if key in _state:
        return _state[key]
    res = None
    try:
        card = _card_for(p)
        if card is None:
            raise RuntimeError("model card ausente ao lado do .onnx")
        if card["onnx"]["sha256"] != _sha256(p):
            raise RuntimeError("sha256 do .onnx diverge do model card")
        from train_rx import preprocess as P  # fonte unica do pre-processamento (treino == inferencia)
        import onnxruntime as ort
        so = ort.SessionOptions()
        so.intra_op_num_threads = int(os.environ.get("MEDLENS_RX_THREADS", "0") or 0) or 1
        sess = ort.InferenceSession(str(p), so, providers=["CPUExecutionProvider"])
        shp = sess.get_inputs()[0].shape
        size = int(card["img_size"])
        if list(shp[-2:]) != [size, size] or sess.get_outputs()[0].shape[1] != len(card["channels"]):
            raise RuntimeError(f"formas do modelo {shp}/{sess.get_outputs()[0].shape} divergem do card")
        res = {"sess": sess, "card": card, "P": P, "size": size, "channels": list(card["channels"]),
               "input": sess.get_inputs()[0].name, "path": str(p), "sha256": card["onnx"]["sha256"]}
    except Exception as e:
        log.warning("ONNX %s indisponivel (%s): mantendo o caminho atual", kind, e)
    _state[key] = res
    return res


def available(kind: str) -> bool:
    """Flag onnx/auto E pesos validos (card + sha) E onnxruntime. `kind`: 'frontal' | 'perfil'."""
    return backend_enabled() and _load(kind) is not None


def info(kind: str) -> dict:
    """Para /health: backend pedido, se ha modelo valido, sha e versao do card."""
    m = _load(kind) if backend_enabled() else None
    return {"backend": backend(), "kind": kind, "loaded": m is not None,
            "sha256": m["sha256"][:12] if m else None, "version": (m["card"].get("version") if m else None),
            "task": (m["card"].get("task") if m else None), "preset": (m["card"].get("preset") if m else None),
            "hidden_unreliable": (list(m["card"].get("default_hidden") or ()) if m else []), "adult_only": True}


def _drop_hidden(m, masks: dict) -> dict:
    """Estruturas marcadas `nao_confiavel` no model card (default_hidden) nao saem por padrao."""
    if os.environ.get(ENV_SHOW_UNRELIABLE, "0").lower() in ("1", "true", "on", "yes"):
        return masks
    hide = set(m["card"].get("default_hidden") or ())
    return {k: v for k, v in masks.items() if k not in hide}


def _run(m, work: np.ndarray) -> Optional[np.ndarray]:
    P = m["P"]
    x, _ = P.preprocess(work, m["size"], crop=False)     # `work` ja veio recortado/reduzido de analyze.py
    return m["sess"].run(None, {m["input"]: P.to_input(x)})[0][0]


def _plausible_lateral(masks: dict, shape: tuple[int, int]) -> bool:
    area = shape[0] * shape[1]
    h, s = masks.get("heart"), masks.get("spine")
    return h is not None and s is not None and h.sum() > 0.005 * area and s.sum() > 0.005 * area


def segment_frontal(work: np.ndarray, *, pediatric: bool = False) -> Optional[dict[str, np.ndarray]]:
    """work: float 0..1 em resolucao de trabalho. Mascaras no mesmo shape, ou None (cai para PSPNet/heuristica)."""
    if pediatric or not backend_enabled():
        return None
    m = _load("frontal")
    if m is None:
        return None
    try:
        prob = _run(m, work)
        masks = m["P"].probs_to_masks(prob, work.shape, m["channels"])
        from . import seg_model
        return _drop_hidden(m, masks) if seg_model.masks_plausible(masks, work.shape) else None
    except Exception as e:
        log.warning("inferencia ONNX frontal falhou: %s", e)
        return None


def segment_lateral(work: np.ndarray, posterior: Optional[str] = None, *,
                    pediatric: bool = False) -> Optional[dict[str, np.ndarray]]:
    """Perfil: coracao/coluna/esterno/traqueia/aorta/campo pulmonar/diafragma por modelo. posterior ('left'|'right' = lado
    da coluna na imagem, da tag DICOM) so desempata quando a coluna nao e segmentada. None se implausivel."""
    if pediatric or not backend_enabled():
        return None
    m = _load("perfil")
    if m is None:
        return None
    try:
        prob = _run(m, work)
        masks = m["P"].probs_to_masks(prob, work.shape, m["channels"])
        if not _plausible_lateral(masks, work.shape):
            return None
        sp = masks.get("spine")
        if sp is not None and sp.any():
            cols = np.nonzero(sp.any(0))[0]
            post_right = cols.mean() > work.shape[1] / 2
        elif posterior in ("left", "right"):
            post_right = posterior == "right"
        else:
            return None
        masks = _drop_hidden(m, masks)
        masks["_posterior"] = np.array([1 if post_right else 0])
        masks["_estimativa"] = ()
        return masks
    except Exception as e:
        log.warning("inferencia ONNX perfil falhou: %s", e)
        return None


def reset_cache() -> None:  # testes
    _state.clear()
