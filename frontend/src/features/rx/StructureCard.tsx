import type { Structure } from "../../types/api";
import { CATEGORY_LABEL } from "./Legend";
import { LOW_CONF_WARNING, isEstimate, originLabel } from "./structurePrefs";

interface Props {
  structure: Structure;
  color: string;
  solo: boolean;
  onFocus: () => void;
  onSolo: () => void;
  onHide: () => void;
  onClose: () => void;
}

const fmt = (v: number, d = 0) => v.toLocaleString("pt-BR", { maximumFractionDigits: d, minimumFractionDigits: d });

/** Cartão da estrutura selecionada (clique na imagem ou no nome na legenda). */
export default function StructureCard({ structure: s, color, solo, onFocus, onSolo, onHide, onClose }: Props) {
  const est = isEstimate(s);
  return (
    <section className="struct-card" aria-label={`Estrutura selecionada: ${s.label}`} aria-live="polite">
      <header>
        <span className="swatch" style={{ background: color }} aria-hidden="true" />
        <strong>{s.label}</strong>
        {est && <span className="badge low-conf">baixa confiança</span>}
        <button type="button" className="icon-btn close" aria-label="Fechar detalhes" onClick={onClose}>×</button>
      </header>
      <dl>
        <div><dt>Grupo</dt><dd>{CATEGORY_LABEL[s.category] ?? s.category}</dd></div>
        <div><dt>Área</dt><dd>{s.area_mm2 != null ? `${fmt(s.area_mm2)} mm² (${fmt(s.area_mm2 / 100, 1)} cm²)` : "— (sem calibração)"}</dd></div>
        <div><dt>Confiança</dt><dd>{fmt(s.confidence * 100)}%</dd></div>
        <div><dt>Origem</dt><dd>{originLabel(s)}</dd></div>
      </dl>
      {est && <p className="low-conf-warn" role="note">{LOW_CONF_WARNING}</p>}
      <div className="btn-row">
        <button type="button" className="btn small" onClick={onFocus}>Centralizar/zoom</button>
        <button type="button" className="btn small" aria-pressed={solo} onClick={onSolo}>{solo ? "Sair do solo" : "Solo"}</button>
        <button type="button" className="btn small" onClick={onHide}>Ocultar</button>
      </div>
    </section>
  );
}
