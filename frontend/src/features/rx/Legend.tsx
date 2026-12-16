import type { Structure, StructureCategory } from "../../types/api";
import {
  effectiveColor, isEstimate, isVisible, type OutlineMode, type PrefsAction, type StructPrefs,
} from "./structurePrefs";

export const CATEGORY_ORDER: StructureCategory[] = [
  "bone", "lung", "heart_vessels", "airway", "mediastinum", "diaphragm", "abdomen", "soft_tissue", "device", "other",
];
export const CATEGORY_LABEL: Record<StructureCategory, string> = {
  bone: "Ossos", lung: "Pulmões", heart_vessels: "Coração e vasos", airway: "Vias aéreas",
  mediastinum: "Mediastino", diaphragm: "Diafragma", abdomen: "Abdome", soft_tissue: "Partes moles",
  device: "Dispositivos", other: "Outros",
};

export function groupByCategory(structs: Structure[]): [StructureCategory, Structure[]][] {
  const map = new Map<StructureCategory, Structure[]>();
  const seen = new Set<string>();
  for (const s of structs) {
    if (seen.has(s.key)) continue;
    seen.add(s.key);
    const c = CATEGORY_ORDER.includes(s.category) ? s.category : "other";
    map.set(c, [...(map.get(c) ?? []), s]);
  }
  return CATEGORY_ORDER.filter((c) => map.has(c)).map((c) => [c, map.get(c)!]);
}

const pct = (v: number) => `${Math.round(v * 100)}%`;

function Eye({ off }: { off: boolean }) {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor"
      strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z" />
      <circle cx="12" cy="12" r="3" />
      {off && <path d="M3 3l18 18" />}
    </svg>
  );
}

const OUTLINE_OPTIONS: [OutlineMode, string][] = [
  ["both", "Preenchimento + contorno"], ["outline", "Só contorno"], ["fill", "Só preenchimento"],
];

interface Props {
  structures: Structure[];
  prefs: StructPrefs;
  dispatch: (a: PrefsAction) => void;
  hoverKey: string | null;
  onHover: (key: string | null) => void;
  selectedKey?: string | null;
  onSelect?: (key: string) => void;
}

export default function Legend({ structures, prefs, dispatch, hoverKey, onHover, selectedKey, onSelect }: Props) {
  const groups = groupByCategory(structures);
  const all = groups.flatMap(([, l]) => l.map((s) => s.key));
  const nEst = groups.flatMap(([, l]) => l).filter(isEstimate).length;
  const nVis = groups.flatMap(([, l]) => l).filter((s) => isVisible(s, prefs)).length;
  return (
    <section className="legend" aria-label="Legenda das estruturas">
      <div className="legend-global" role="group" aria-label="Destaque das estruturas">
        <label className="lg-field">Destaque <span className="lg-val">{pct(prefs.fill)}</span>
          <input type="range" min={0} max={1} step={0.05} value={prefs.fill}
            onChange={(e) => dispatch({ type: "fill", value: Number(e.target.value) })}
            aria-label="Opacidade do destaque" disabled={prefs.outlineMode === "outline"} />
        </label>
        <label className="lg-field">Contorno
          <select value={prefs.outlineMode} aria-label="Modo de contorno"
            onChange={(e) => dispatch({ type: "outlineMode", value: e.target.value as OutlineMode })}>
            {OUTLINE_OPTIONS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
        </label>
        <label className="lg-field">Espessura <span className="lg-val">{prefs.outlineWidth.toLocaleString("pt-BR")} px</span>
          <input type="range" min={0.5} max={6} step={0.5} value={prefs.outlineWidth}
            onChange={(e) => dispatch({ type: "outlineWidth", value: Number(e.target.value) })}
            aria-label="Espessura do contorno" disabled={prefs.outlineMode === "fill"} />
        </label>
        {nEst > 0 && (
          <label className="lg-check">
            <input type="checkbox" checked={prefs.hideEstimates}
              onChange={(e) => dispatch({ type: "hideEstimates", value: e.target.checked })} />
            Ocultar estimativas ({nEst})
          </label>
        )}
      </div>
      <div className="btn-row legend-actions">
        <button type="button" className="btn small" onClick={() => dispatch({ type: "setVisible", keys: all, visible: true })}>Mostrar tudo</button>
        <button type="button" className="btn small" onClick={() => dispatch({ type: "setVisible", keys: all, visible: false })}>Ocultar tudo</button>
        <button type="button" className="btn small" onClick={() => dispatch({ type: "invert", keys: all })}>Inverter seleção</button>
        <button type="button" className="btn small" onClick={() => dispatch({ type: "reset" })}>Restaurar padrão</button>
        <span className="hint" aria-live="polite">
          {prefs.solo ? `Solo: ${structures.find((s) => s.key === prefs.solo)?.label ?? prefs.solo}` : `${nVis} de ${all.length} visíveis`}
        </span>
        {prefs.solo && (
          <button type="button" className="btn small" onClick={() => dispatch({ type: "solo", key: null })}>Sair do solo</button>
        )}
      </div>
      {groups.map(([cat, list]) => {
        const keys = list.map((s) => s.key);
        const anyVisible = list.some((s) => isVisible(s, prefs));
        const gop = prefs.groupOpacity[cat] ?? 1;
        const gname = CATEGORY_LABEL[cat];
        return (
          <div className="legend-group" key={cat} role="group" aria-label={gname}>
            <header>
              <button type="button" className="icon-btn" aria-pressed={anyVisible}
                aria-label={`${anyVisible ? "Ocultar" : "Mostrar"} grupo ${gname}`}
                title={`${anyVisible ? "Ocultar" : "Mostrar"} grupo`}
                onClick={() => dispatch({ type: "setVisible", keys, visible: !anyVisible })}>
                <Eye off={!anyVisible} />
              </button>
              <span className="lg-gname">{gname} ({list.length})</span>
              <label className="lg-gop" title="Opacidade do grupo">
                <input type="range" min={0} max={1} step={0.05} value={gop}
                  onChange={(e) => dispatch({ type: "groupOpacity", category: cat, value: Number(e.target.value) })}
                  aria-label={`Opacidade do grupo ${gname}`} />
                <span className="lg-val">{pct(gop)}</span>
              </label>
            </header>
            <ul className="legend-rows">
              {list.map((s) => {
                const vis = isVisible(s, prefs);
                const est = isEstimate(s);
                const op = prefs.opacity[s.key] ?? 1;
                const solo = prefs.solo === s.key;
                return (
                  <li key={s.key}
                    className={`legend-row${hoverKey === s.key ? " hover" : ""}${selectedKey === s.key ? " selected" : ""}${vis ? "" : " off"}`}
                    onMouseEnter={() => onHover(s.key)} onMouseLeave={() => onHover(null)}>
                    <button type="button" className="icon-btn" aria-pressed={vis}
                      aria-label={`Visível: ${s.label}`} title={vis ? "Ocultar" : "Mostrar"}
                      onClick={() => dispatch({ type: "toggle", key: s.key, all })}
                      onFocus={() => onHover(s.key)} onBlur={() => onHover(null)}>
                      <Eye off={!vis} />
                    </button>
                    <label className="swatch-pick" title="Cor">
                      <span className="swatch" style={{ background: effectiveColor(s, prefs) }} aria-hidden="true" />
                      <input type="color" value={effectiveColor(s, prefs)} aria-label={`Cor de ${s.label}`}
                        onChange={(e) => dispatch({ type: "color", key: s.key, value: e.target.value })} />
                    </label>
                    <button type="button" className="lg-name" aria-current={selectedKey === s.key || undefined}
                      onClick={() => onSelect?.(s.key)}
                      onFocus={() => onHover(s.key)} onBlur={() => onHover(null)}
                      title="Selecionar e ver detalhes">
                      {s.label}
                      {est && <span className="badge low-conf">baixa confiança</span>}
                    </button>
                    <button type="button" className="btn small solo-btn" aria-pressed={solo}
                      aria-label={`Solo: ${s.label}`} title="Isolar esta estrutura"
                      onClick={() => dispatch({ type: "solo", key: s.key })}>Solo</button>
                    <label className="lg-op">
                      <input type="range" min={0} max={1} step={0.05} value={op}
                        onChange={(e) => dispatch({ type: "opacity", key: s.key, value: Number(e.target.value) })}
                        aria-label={`Opacidade de ${s.label}`} />
                      <span className="lg-val">{pct(op)}</span>
                    </label>
                  </li>
                );
              })}
            </ul>
          </div>
        );
      })}
    </section>
  );
}
