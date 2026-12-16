"""Rules-based pt-BR findings from measurements (+ auxiliary model scores)."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Optional

from ..schemas import BodyRegion, Finding, Reference, RXImageAnalysis, RXMeasurement, RXView
from . import calibration as CAL
from . import measure as MEAS

REF_FELSON = Reference(id="felson_2025", source="Felson's Principles of Chest Roentgenology — silhueta cardiomediastinal, diafragma e pleura",
                       note="critérios clássicos de tamanho cardíaco (ICT) e contornos")
REF_FLEISCHNER = Reference(id="fleischner_glossary", source="Fleischner Society — Glossary of Terms for Thoracic Imaging (atualização)",
                           note="terminologia padronizada de sinais torácicos")
REF_SQUIRE = Reference(id="squire", source="Squire's Fundamentals of Radiology — radiografia de tórax e abdome",
                       note="abordagem sistemática e sinais básicos")
REF_TXRV = Reference(id="xrv_cohen_2022", source="Cohen JP et al. TorchXRayVision: a library of chest X-ray datasets and models (MIDL 2022)",
                     note="escore auxiliar de modelo; não é laudo")

PATHO_PT = {
    "Atelectasis": "atelectasia", "Consolidation": "consolidação", "Infiltration": "opacidade",
    "Pneumothorax": "pneumotórax", "Edema": "edema pulmonar", "Emphysema": "enfisema",
    "Fibrosis": "fibrose", "Effusion": "derrame pleural", "Pneumonia": "pneumonia",
    "Pleural_Thickening": "espessamento pleural", "Cardiomegaly": "cardiomegalia", "Nodule": "nódulo pulmonar",
    "Mass": "massa", "Hernia": "hérnia (hiatal/diafragmática)", "Lung Lesion": "lesão pulmonar",
    "Fracture": "fratura", "Lung Opacity": "opacidade pulmonar", "Enlarged Cardiomediastinum": "alargamento cardiomediastinal",
}
MODEL_THRESHOLD = 0.65  # fallback when a pathology has no tuned threshold
_THRESHOLDS_PATH = Path(os.environ.get("MEDLENS_RX_THRESHOLDS", Path(__file__).resolve().parents[2] / "bench" / "tuning" / "rx_thresholds.json"))
_TUNING: Optional[dict] = None


def _tuning() -> dict:
    """Versioned per-pathology thresholds (bench/tune_rx_thresholds.py, fixed on dev). Missing/invalid file -> defaults."""
    global _TUNING
    if _TUNING is None:
        try:
            _TUNING = json.loads(_THRESHOLDS_PATH.read_text(encoding="utf-8"))
        except Exception:
            _TUNING = {}
    return _TUNING


def model_threshold(pathology: str) -> float:
    t = _tuning()
    try:
        return float(t.get("thresholds", {}).get(pathology, t.get("default", MODEL_THRESHOLD)))
    except (TypeError, ValueError):
        return MODEL_THRESHOLD


# Geometric rule thresholds (R6 B3): defaults = the historical constants; rx_thresholds.json "geometric_rules" may
# override them (values fitted on rx.normal dev percentiles, see bench/rx_rules_eval.py geom).
GEOM_DEFAULTS = {"tracheal_deviation_pct_borderline": 3.0, "tracheal_deviation_pct_abnormal": 5.0,
                 "mediastinal_width_ratio_pct": 30.0, "costophrenic_angle_deg": 95.0,
                 "hemidiaphragm_left_high_pct": 5.0, "hemidiaphragm_right_high_pct": 14.0,
                 "lung_area_ratio_low": 0.55, "lung_area_ratio_high": 1.3}


def geom_threshold(name: str) -> float:
    try:
        return float((_tuning().get("geometric_rules") or {}).get(name, GEOM_DEFAULTS[name]))
    except (TypeError, ValueError):
        return GEOM_DEFAULTS[name]


def costophrenic_demoted() -> bool:
    """True when the geometric costophrenic-angle rule was validated with low sensitivity (R5): evidence is downgraded."""
    return bool(_tuning().get("costophrenic_rule", {}).get("demoted", False))


def _m(img: RXImageAnalysis, key: str) -> Optional[RXMeasurement]:
    for m in img.measurements:
        if m.key == key and m.value is not None:
            return m
    return None


def _val(img, key):
    m = _m(img, key)
    return None if m is None else float(m.value)


def _origin_conf(img: RXImageAnalysis, key: str, base_model: float, base_heur: float) -> float:
    for s in img.structures:
        if s.key == key:
            return base_model if s.origin == "model" else base_heur
    return base_heur


def _ict_from_model(img: RXImageAnalysis) -> bool:
    """True se a segmentacao do coracao veio de modelo (mesmo criterio de ficha._origem_img). Heuristica: sem achado de ICT."""
    for s in img.structures:
        if s.key == "heart":
            return s.origin in ("model", "cxas")
    if img.structures:
        return img.structures[0].origin in ("model", "cxas")
    return False


def _fmt_unit(m: RXMeasurement) -> str:
    return f"{m.value:g} {m.unit}".strip() if m.unit else f"{m.value:g}"


def ctr_assessment(img: RXImageAnalysis, v: float):
    """Banda do ICT desta imagem (measure.assess_ctr): adulto PA/AP aprovadas pelo dono; pediatria provisória quando a
    análise traz idade (`age_months`, preenchido pelo integrador). PA declarada = tag/declaração, não estimativa."""
    zones = {k: CAL.zone(k, sc) for k, sc in (img.model_scores or {}).items()}
    age = getattr(img, "age_months", None)
    inc = (img.quality or {}).get("incidência", "")
    declared = bool(getattr(img, "view_declared", False)) or "tag DICOM" in inc or "declarada" in inc
    return MEAS.assess_ctr(v, img.view.value, img.quality, zones, age, declared)


def _ctr_findings(img: RXImageAnalysis, v: float, vname: str, tag: str) -> list[Finding]:
    """ICT de modelo por bandas (docs/research/ict_faixa_cinzenta.md, aprovado 2026-12-16). Esperado: sem achado (H1:
    nunca 'normal'); a medida com intervalo segue na ficha/laudo. Nunca 'normal' nem 'exclui'."""
    a = ctr_assessment(img, v)
    c = _origin_conf(img, "heart", 0.7, 0.45)
    ap = img.view == RXView.AP
    ev = [f"{a.text} (incidência {vname}{tag}); intervalo = ±{MEAS._br(a.h)} (incerteza do ICT de modelo; a máscara do "
          "coração pode estar subestimada)"] + a.notes
    refs = [REF_FELSON, REF_SQUIRE]
    if a.category == "nao_avaliado_idade":
        return [Finding(code="rx.cardiothoracic_ratio_not_assessed", label="ICT não avaliado nesta faixa etária/incidência",
                        severity="normal", evidence=a.notes + ["valores de referência pediátricos pendentes de validação por médico"],
                        references=refs, confidence=0.2)]
    if a.category == "nao_avaliavel":
        return [Finding(code="rx.cardiothoracic_ratio_not_assessed", label=f"ICT não avaliável nesta imagem ({a.text})",
                        severity="normal", evidence=ev, references=refs, confidence=0.2)]
    if a.pediatric:
        ev.append("requires_physician_validation: bandas pediátricas provisórias (P-CLIN-1)")
    hi = f"{a.band[1]:.2f}".replace(".", ",")
    if a.category == "aumentado":
        if ap:
            return [Finding(code="rx.cardiomegaly", label=f"Sugere aumento da silhueta cardíaca ({a.text}, acima de {hi} em AP) — AP magnifica; confirmar em PA/perfil",
                            severity="borderline", evidence=ev + ["em AP o ICT é superestimado (≈ +0,075); o corte de 0,50 de PA não vale"],
                            references=refs, confidence=c * 0.8)]
        sev = "abnormal" if not (a.pediatric or a.notes) else "borderline"   # alargado/pediátrico: no máximo limítrofe
        return [Finding(code="rx.cardiomegaly", label=f"Sugere aumento da silhueta cardíaca ({a.text}, acima de {hi} em PA)",
                        severity=sev, evidence=ev + ["a silhueta inclui coração e pericárdio e não identifica a câmara; correlacionar clinicamente"],
                        references=refs, confidence=c * (0.8 if a.pediatric else 1.0))]
    if a.category == "limitrofe":
        # decisão do dono (R6): faixa limítrofe = OBSERVAÇÃO com valor + intervalo, fora do orçamento de alertas
        return [Finding(code=CTR_OBSERVATION_CODE,
                        label=f"Observação: índice cardiotorácico na faixa limítrofe ({a.band_text} em {vname}): {a.text}; não confirma nem afasta aumento da silhueta cardíaca",
                        severity="borderline", evidence=ev + ["observação, não alerta: conferir manualmente e, se houver dúvida, correlacionar com perfil e clínica"],
                        references=refs, confidence=round(c * 0.6, 2))]
    return []


def _frontal_findings(img: RXImageAnalysis, tag: str) -> list[Finding]:
    out: list[Finding] = []
    ap = img.view == RXView.AP
    vname = img.view.value

    ctr = _m(img, "cardiothoracic_ratio")
    if ctr is not None and _ict_from_model(img):   # ICT de segmentacao heuristica nao vira achado (R7)
        out.extend(_ctr_findings(img, float(ctr.value), vname, tag))

    mw, mr = _m(img, "mediastinal_width"), _val(img, "mediastinal_width_ratio")
    if mr is not None:
        wide = mr > geom_threshold("mediastinal_width_ratio_pct")
        if mw is not None and mw.unit == "mm":
            wide = mw.value > 80.0 or mr > 36.0
        if wide:
            ev = [f"largura mediastinal no nível do botão aórtico = {_fmt_unit(mw)} ({mr:.0f}% da largura torácica)"]
            if ap:
                ev.append("em AP/decúbito o mediastino parece mais largo")
            out.append(Finding(code="rx.mediastinal_widening", label="Alargamento mediastinal",
                               severity="borderline" if ap else "abnormal", evidence=ev,
                               references=[REF_FELSON, REF_FLEISCHNER], confidence=_origin_conf(img, "mediastinum", 0.6, 0.35)))

    td = _val(img, "tracheal_deviation_pct")
    tdm = _m(img, "tracheal_deviation")
    if td is not None and abs(td) > geom_threshold("tracheal_deviation_pct_borderline"):
        side = "esquerda" if td > 0 else "direita"
        sev = "abnormal" if abs(td) > max(geom_threshold("tracheal_deviation_pct_abnormal"), geom_threshold("tracheal_deviation_pct_borderline")) else "borderline"
        out.append(Finding(code="rx.tracheal_deviation", label=f"Desvio traqueal para a {side} do paciente",
                           severity=sev, evidence=[f"desvio = {_fmt_unit(tdm)} ({td:+.1f}% da largura torácica) em relação à coluna",
                                                   "avaliar tração (atelectasia/fibrose) ou empurrão (pneumotórax hipertensivo, massa, derrame volumoso); rotação do paciente pode simular"],
                           references=[REF_FELSON, REF_SQUIRE], confidence=_origin_conf(img, "trachea", 0.6, 0.3)))

    for side, nome in (("right", "direito"), ("left", "esquerdo")):
        a = _val(img, f"costophrenic_angle_{side}")
        if a is not None and a >= geom_threshold("costophrenic_angle_deg"):
            base_conf = 0.3 if img.structures and img.structures[0].origin == "heuristic" else 0.45
            ev = [f"ângulo costofrênico estimado = {a:.0f}° (agudo é normal)",
                  "estimativa a partir da máscara pulmonar; sugere derrame/espessamento pleural — confirmar visualmente (perfil ou decúbito)"]
            if costophrenic_demoted():
                ev.append("regra geométrica com baixa sensibilidade validada (IU); o escore do modelo para derrame é o sinal principal")
            out.append(Finding(code=f"rx.costophrenic_blunting_{side}", label=f"Possível velamento/embotamento do seio costofrênico {nome}",
                               severity="borderline", evidence=ev,
                               references=[REF_FELSON, REF_FLEISCHNER], confidence=min(base_conf, 0.15) if costophrenic_demoted() else base_conf))

    d = _val(img, "hemidiaphragm_height_difference_pct")
    dmm = _m(img, "hemidiaphragm_height_difference")
    if d is not None:
        if d < -geom_threshold("hemidiaphragm_left_high_pct"):
            out.append(Finding(code="rx.hemidiaphragm_elevation_left", label="Elevação da hemicúpula esquerda (acima da direita)",
                               severity="borderline", evidence=[f"diferença D−E = {_fmt_unit(dmm)} ({d:+.1f}% da altura pulmonar); normalmente a direita é mais alta"],
                               references=[REF_FELSON, REF_SQUIRE], confidence=0.4))
        elif d > geom_threshold("hemidiaphragm_right_high_pct"):
            out.append(Finding(code="rx.hemidiaphragm_elevation_right", label="Elevação acentuada da hemicúpula direita",
                               severity="borderline", evidence=[f"diferença D−E = {_fmt_unit(dmm)} ({d:+.1f}% da altura pulmonar)",
                                                                "considerar paralisia frênica, atelectasia basal, derrame subpulmonar, processo subfrênico"],
                               references=[REF_FELSON, REF_SQUIRE], confidence=0.4))

    ar = _val(img, "lung_area_ratio_L_R")
    ar_lo, ar_hi = geom_threshold("lung_area_ratio_low"), geom_threshold("lung_area_ratio_high")
    if ar is not None and (ar < ar_lo or ar > ar_hi):
        lado = "esquerdo" if ar < ar_lo else "direito"
        out.append(Finding(code="rx.lung_volume_asymmetry", label=f"Assimetria de volume pulmonar (hemitórax {lado} menor/mais radiotransparente em área)",
                           severity="borderline", evidence=[f"razão de área E/D = {ar:.2f} (esperado ≈ 0,7–1,1)",
                                                            "correlacionar com perda de volume (atelectasia), derrame, pneumotórax ou rotação"],
                           references=[REF_FELSON, REF_FLEISCHNER], confidence=0.35))

    rot, ins = img.quality.get("rotação", ""), img.quality.get("inspiração", "")
    issues = [t for t in (rot if rot.startswith("possível") else "", ins if ins.startswith("possivelmente") else "") if t]
    if issues:
        out.append(Finding(code="rx.technique_limitations", label="Limitações técnicas que afetam as medidas",
                           severity="borderline", evidence=issues, references=[REF_SQUIRE], confidence=0.4))

    # model scores (auxiliary)
    out.extend(_model_findings(img))
    return out


# R6 (decisão do dono, final): observações aparecem com valor/probabilidade, mas NÃO contam como alerta (orçamento de
# alertas, manchete de "achados"): ICT na faixa limítrofe e escore de modelo 'possível' (espec. ≈ 0,85). 'Sugestivo'
# (espec. ≈ 0,90) e ICT 'aumentado' continuam alertas. Técnica e 'indeterminado' já eram não-alertas.
CTR_OBSERVATION_CODE = "rx.cardiothoracic_ratio_borderline"
MODEL_POSSIBLE_PREFIX = "rx.model_possible."
OBSERVATION_PREFIXES = (CTR_OBSERVATION_CODE, MODEL_POSSIBLE_PREFIX, "rx.model_indeterminate.",
                        "rx.technique_limitations", "rx.cardiothoracic_ratio_not_assessed", "rx.cardiothoracic_ratio_normal")


def _code_sev(f) -> tuple[str, str]:
    return (f["code"], f["severity"]) if isinstance(f, dict) else (f.code, f.severity)


def is_observation(f) -> bool:
    """Finding (ou dict serializado) exibido como observação: não entra no orçamento de alertas."""
    return _code_sev(f)[0].lower().startswith(OBSERVATION_PREFIXES)


def is_alert(f) -> bool:
    code, sev = _code_sev(f)
    return sev != "normal" and not is_observation(f)


# R6 (B1 iii): Consolidation/Pneumonia/Lung Opacity/Infiltration overlap heavily (same IU label family); only the
# strongest one is shown, the others go into its evidence. Codes are unchanged (rx.model.<pathology>).
OPACITY_GROUP = ("Consolidation", "Pneumonia", "Lung Opacity", "Infiltration")
_ZONE_RANK = {CAL.ZONE_SUGGESTIVE: 3, CAL.ZONE_POSSIBLE: 2, CAL.ZONE_INDETERMINATE: 1}


def _model_findings(img: RXImageAnalysis) -> list[Finding]:
    """Model-score findings. With a calibration curve: zones 'sugestivo' / 'possível' / 'indeterminado' on the calibrated
    probability ('não sugerido' emits nothing). Without one: legacy raw score >= per-pathology threshold (unchanged)."""
    out: list[Finding] = []
    cands = []
    for k, v in img.model_scores.items():
        if k not in PATHO_PT:
            continue
        z = CAL.zone(k, v)
        if z is None:
            if v >= model_threshold(k):
                cands.append((k, v, CAL.ZONE_SUGGESTIVE, None))
        elif z != CAL.ZONE_NOT_SUGGESTED:
            cands.append((k, v, z, CAL.calibrated_probability(k, v)))
    grouped = [c for c in cands if c[0] in OPACITY_GROUP]
    merged_note: list[str] = []
    if len(grouped) > 1:
        best = max(grouped, key=lambda c: (_ZONE_RANK.get(c[2], 0), c[3] if c[3] is not None else -1, c[1]))
        merged_note = [f"mesmo grupo de opacidade: {PATHO_PT[c[0]]} ({c[2].replace('possivel', 'possível').replace('nao_', 'não ')}, escore {c[1]:.2f})"
                       for c in grouped if c is not best]
        cands = [c for c in cands if c[0] not in OPACITY_GROUP or c is best]
    for k, v, z, p in sorted(cands, key=lambda c: -c[1])[:5]:
        slug = k.lower().replace(" ", "_")
        thin = k in CAL.INSUFFICIENT_EVIDENCE
        note = ["evidência insuficiente para este achado no desenvolvimento (poucos positivos): nunca afastar nem confirmar só por este escore"] if thin else []
        if k in OPACITY_GROUP:
            note = note + merged_note
        if p is None:
            out.append(Finding(code=f"rx.model.{slug}", label=f"Sugestivo de {PATHO_PT[k]} (escore do modelo)",
                               severity="borderline",
                               evidence=[f"DenseNet121 (torchxrayvision, 'all') escore = {v:.2f}; sinal auxiliar não calibrado, nunca laudo"] + note,
                               references=[REF_TXRV], confidence=round(min(0.6, v * 0.6), 2), origin="model"))
        elif z == CAL.ZONE_SUGGESTIVE:
            out.append(Finding(code=f"rx.model.{slug}", label=f"Sugestivo de {PATHO_PT[k]} (probabilidade calibrada ≈ {p:.0%})",
                               severity="borderline",
                               evidence=[f"DenseNet121 (torchxrayvision, 'all'): escore {v:.2f} -> probabilidade calibrada ≈ {p:.0%} (curva isotônica ajustada em dev IU, otimista); sinal auxiliar, nunca laudo"] + note,
                               references=[REF_TXRV], confidence=round(min(0.6, p), 2), origin="model"))
        elif z == CAL.ZONE_POSSIBLE:
            # decisão do dono (R6): 'possível' (espec. ≈ 0,85) é OBSERVAÇÃO com probabilidade, não alerta
            out.append(Finding(code=f"{MODEL_POSSIBLE_PREFIX}{slug}",
                               label=f"Possível {PATHO_PT[k]} (probabilidade calibrada ≈ {p:.0%}) — observação do modelo, abaixo do corte de alerta",
                               severity="borderline",
                               evidence=[f"DenseNet121 (torchxrayvision, 'all'): escore {v:.2f} -> probabilidade calibrada ≈ {p:.0%}; acima do corte de observação (especificidade ≈ 85% em dev IU, otimista) e abaixo do corte de alerta 'sugestivo' (≈ 90%); sinal auxiliar, nunca laudo"] + note,
                               references=[REF_TXRV], confidence=round(min(0.45, p), 2), origin="model"))
        else:
            out.append(Finding(code=f"rx.model_indeterminate.{slug}",
                               label=f"Indeterminado para {PATHO_PT[k]} (probabilidade calibrada ≈ {p:.0%}); o escore não permite sugerir nem afastar o achado",
                               severity="borderline",
                               evidence=[f"DenseNet121 (torchxrayvision, 'all'): escore {v:.2f} na faixa intermediária entre sensibilidade ≈ 95% e o corte de alerta em dev; correlacionar clinicamente"] + note,
                               references=[REF_TXRV], confidence=round(min(0.3, p), 2), origin="model"))
    return out


def _abdomen_findings(img: RXImageAnalysis) -> list[Finding]:
    out = []
    d = _m(img, "max_gas_lumen_diameter")
    if d is not None and d.unit == "mm" and d.value >= 60:
        out.append(Finding(code="rx.bowel_gas_distension", label="Possível distensão de alça com gás (≥ 60 mm) - medida/sugestivo, não validado",
                           severity="borderline",
                           evidence=[f"maior lúmen gasoso = {d.value:g} mm (delgado > 30 mm, cólon > 60 mm, ceco > 90 mm costumam ser os limites); a origem da alça não é identificada automaticamente"],
                           references=[REF_SQUIRE], confidence=0.25))
    return out


def study_findings(images: list[RXImageAnalysis]) -> list[Finding]:
    findings: list[Finding] = []
    seen: set[str] = set()
    multi = len(images) > 1
    for i, img in enumerate(images):
        tag = f", imagem {i + 1}" if multi else ""
        if img.region_uncertain or (img.out_of_scope and img.region == BodyRegion.CHEST):
            fs = []                                  # ambiguous region: abstain until a human confirms it
        elif img.region == BodyRegion.CHEST and img.view in (RXView.PA, RXView.AP):
            fs = _frontal_findings(img, tag)
        elif img.region == BodyRegion.ABDOMEN:
            fs = _abdomen_findings(img)
        else:
            fs = []
        for f in fs:
            if f.code in seen:
                # keep the more severe duplicate's evidence by appending
                prev = next(p for p in findings if p.code == f.code)
                prev.evidence = prev.evidence + [e for e in f.evidence if e not in prev.evidence]
                continue
            seen.add(f.code)
            findings.append(f)
    order = {"critical": 0, "abnormal": 1, "borderline": 2, "normal": 3}
    findings.sort(key=lambda f: (is_observation(f), order[f.severity]))     # alertas primeiro, observações depois
    return findings
