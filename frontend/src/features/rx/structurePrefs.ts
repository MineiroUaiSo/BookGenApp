/** Estado de exibição das estruturas do RX (visibilidade, solo, opacidades, contorno) — lógica pura + persistência.
 * Só muda o desenho por cima da imagem: não altera máscaras, medidas nem o laudo. */
import { useEffect, useReducer, useRef } from "react";
import type { Structure, StructureCategory } from "../../types/api";

export type OutlineMode = "both" | "fill" | "outline";

export interface StructPrefs {
  /** estruturas ocultas manualmente */
  hidden: string[];
  /** estrutura isolada (as outras somem enquanto o solo estiver ativo) */
  solo: string | null;
  /** opacidade relativa por estrutura (0–1; ausente = 1) */
  opacity: Record<string, number>;
  /** opacidade relativa por grupo (0–1; ausente = 1) */
  groupOpacity: Partial<Record<StructureCategory, number>>;
  /** cor escolhida pelo usuário (ausente = cor da análise) */
  colors: Record<string, string>;
  /** "Destaque": opacidade global do preenchimento */
  fill: number;
  outlineMode: OutlineMode;
  /** largura do contorno em px de tela */
  outlineWidth: number;
  hideEstimates: boolean;
}

export const DEFAULT_PREFS: StructPrefs = {
  hidden: [], solo: null, opacity: {}, groupOpacity: {}, colors: {},
  fill: 0.45, outlineMode: "both", outlineWidth: 1.5, hideEstimates: false,
};

/** Fator aplicado às estruturas de baixa confiança (contorno tracejado + preenchimento mais fraco). */
export const ESTIMATE_ALPHA = 0.6;
/** Fator das outras estruturas enquanto uma está em foco (hover/seleção). */
export const DIM_ALPHA = 0.25;
export const LOW_CONF_THRESHOLD = 0.5;

export const LOW_CONF_WARNING =
  "Baixa confiança: contorno obtido por heurística/estimativa, não por modelo validado. " +
  "Confira visualmente; não use isoladamente para medir nem para diagnosticar.";

const clamp01 = (v: number) => (Number.isFinite(v) ? Math.min(1, Math.max(0, v)) : 1);

/** Estimativa / baixa confiança: origem heurística, rótulo com "estimativa" ou confiança < 0,5. */
export function isEstimate(st: Pick<Structure, "origin" | "label" | "confidence">): boolean {
  return st.origin === "heuristic" || /estimativ/i.test(st.label) || (st.confidence ?? 1) < LOW_CONF_THRESHOLD;
}

export const ORIGIN_LABEL: Record<Structure["origin"], string> = {
  model: "modelo", cxas: "modelo (CXAS)", llm: "IA (texto)", heuristic: "heurística",
};

export function originLabel(st: Structure): string {
  const base = ORIGIN_LABEL[st.origin] ?? st.origin;
  return /estimativ/i.test(st.label) && st.origin !== "heuristic" ? `${base} — estimativa` : base;
}

/** Visível no desenho (considera solo, ocultas e "ocultar estimativas"). */
export function isVisible(st: Structure, p: StructPrefs): boolean {
  if (p.solo) return st.key === p.solo;
  if (p.hidden.includes(st.key)) return false;
  return !(p.hideEstimates && isEstimate(st));
}

/** Opacidade do preenchimento (antes do realce de hover). */
export function fillAlpha(st: Structure, p: StructPrefs): number {
  if (p.outlineMode === "outline") return 0;
  const own = p.opacity[st.key] ?? 1;
  const grp = p.groupOpacity[st.category] ?? 1;
  return clamp01(p.fill * own * grp * (isEstimate(st) ? ESTIMATE_ALPHA : 1));
}

export function effectiveColor(st: Structure, p: StructPrefs): string {
  return p.colors[st.key] ?? st.color;
}

export type PrefsAction =
  /** `all` = todas as chaves da legenda: com solo ativo, o solo vira "só estas visíveis" (solo + a alternada) */
  | { type: "toggle"; key: string; all?: string[] }
  /** `force` = isola sem alternar (clicar de novo na mesma estrutura não desfaz) */
  | { type: "solo"; key: string | null; force?: boolean }
  | { type: "setVisible"; keys: string[]; visible: boolean }
  | { type: "invert"; keys: string[] }
  | { type: "opacity"; key: string; value: number }
  | { type: "groupOpacity"; category: StructureCategory; value: number }
  | { type: "color"; key: string; value: string }
  | { type: "fill"; value: number }
  | { type: "outlineMode"; value: OutlineMode }
  | { type: "outlineWidth"; value: number }
  | { type: "hideEstimates"; value: boolean }
  | { type: "reset" }
  | { type: "load"; prefs: StructPrefs };

export function prefsReducer(s: StructPrefs, a: PrefsAction): StructPrefs {
  switch (a.type) {
    case "toggle": {
      if (s.solo && a.all) {
        if (a.key === s.solo) return { ...s, solo: null, hidden: a.all.filter((k) => k !== a.key) };
        return { ...s, solo: null, hidden: a.all.filter((k) => k !== s.solo && k !== a.key) };
      }
      const hidden = s.hidden.includes(a.key) ? s.hidden.filter((k) => k !== a.key) : [...s.hidden, a.key];
      return { ...s, solo: null, hidden };
    }
    case "solo":
      if (a.key === null) return { ...s, solo: null };
      return { ...s, solo: s.solo === a.key && !a.force ? null : a.key };
    case "setVisible": {
      const set = new Set(s.hidden);
      a.keys.forEach((k) => (a.visible ? set.delete(k) : set.add(k)));
      return { ...s, solo: null, hidden: [...set] };
    }
    case "invert": {
      const set = new Set(s.hidden);
      a.keys.forEach((k) => (set.has(k) ? set.delete(k) : set.add(k)));
      return { ...s, solo: null, hidden: [...set] };
    }
    case "opacity": return { ...s, opacity: { ...s.opacity, [a.key]: clamp01(a.value) } };
    case "groupOpacity": return { ...s, groupOpacity: { ...s.groupOpacity, [a.category]: clamp01(a.value) } };
    case "color": return { ...s, colors: { ...s.colors, [a.key]: a.value } };
    case "fill": return { ...s, fill: clamp01(a.value) };
    case "outlineMode": return { ...s, outlineMode: a.value };
    case "outlineWidth": return { ...s, outlineWidth: Math.min(8, Math.max(0.5, a.value)) };
    case "hideEstimates": return { ...s, hideEstimates: a.value };
    case "reset": return DEFAULT_PREFS;
    case "load": return a.prefs;
  }
}

// ---------------- persistência (por estudo/incidência; localStorage pode faltar ou lançar)
const STORAGE_PREFIX = "medlens.rx.prefs.v1:";
export const prefsStorageKey = (studyId: string, view: string) => `${STORAGE_PREFIX}${studyId}:${view}`;

function sanitize(x: unknown): StructPrefs {
  const o = (x && typeof x === "object" ? x : {}) as Partial<StructPrefs>;
  const rec = (v: unknown) => (v && typeof v === "object" && !Array.isArray(v) ? v as Record<string, never> : {});
  const nums = (v: unknown) => Object.fromEntries(Object.entries(rec(v)).filter(([, n]) => typeof n === "number")
    .map(([k, n]) => [k, clamp01(n as number)]));
  return {
    hidden: Array.isArray(o.hidden) ? o.hidden.filter((k): k is string => typeof k === "string") : [],
    solo: typeof o.solo === "string" ? o.solo : null,
    opacity: nums(o.opacity),
    groupOpacity: nums(o.groupOpacity),
    colors: Object.fromEntries(Object.entries(rec(o.colors))
      .filter(([, c]) => typeof c === "string" && /^#[0-9a-f]{6}$/i.test(c))),
    fill: typeof o.fill === "number" ? clamp01(o.fill) : DEFAULT_PREFS.fill,
    outlineMode: o.outlineMode === "fill" || o.outlineMode === "outline" ? o.outlineMode : "both",
    outlineWidth: typeof o.outlineWidth === "number" ? Math.min(8, Math.max(0.5, o.outlineWidth)) : DEFAULT_PREFS.outlineWidth,
    hideEstimates: o.hideEstimates === true,
  };
}

export function loadPrefs(key: string): StructPrefs {
  try {
    const raw = window.localStorage.getItem(key);
    return raw ? sanitize(JSON.parse(raw)) : DEFAULT_PREFS;
  } catch { return DEFAULT_PREFS; }
}

export function savePrefs(key: string, p: StructPrefs): void {
  try { window.localStorage.setItem(key, JSON.stringify(p)); } catch { /* sem armazenamento: só nesta sessão */ }
}

// ---------------- geometria (bbox, recorte para "Separar estruturas" e "Centralizar")
export type Rect = { x: number; y: number; w: number; h: number };

/** bbox [x0,y0,x1,y1] da estrutura (usa bbox da análise; senão o polígono). */
export function structureBox(st: Pick<Structure, "bbox" | "polygon">): [number, number, number, number] | null {
  const b = st.bbox;
  if (b && b.length === 4 && b[2] > b[0] && b[3] > b[1]) return [b[0], b[1], b[2], b[3]];
  if (st.polygon.length < 2) return null;
  const xs = st.polygon.map((q) => q[0]), ys = st.polygon.map((q) => q[1]);
  const r: [number, number, number, number] = [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)];
  return r[2] > r[0] && r[3] > r[1] ? r : null;
}

/** Recorte quadrado em volta da bbox com margem relativa, limitado à imagem. */
export function cropRect(box: [number, number, number, number], imgW: number, imgH: number, margin = 0.15): Rect {
  const [x0, y0, x1, y1] = box;
  const side = Math.min(Math.max(x1 - x0, y1 - y0) * (1 + 2 * margin), Math.max(imgW, imgH));
  const w = Math.min(side, imgW), h = Math.min(side, imgH);
  const cx = (x0 + x1) / 2, cy = (y0 + y1) / 2;
  const x = Math.min(Math.max(cx - w / 2, 0), imgW - w);
  const y = Math.min(Math.max(cy - h / 2, 0), imgH - h);
  return { x, y, w, h };
}

export interface SeparatePanel { key: string; label: string; instanceId: string; structure: Structure; crop: Rect }

/** Painéis do modo "Separar estruturas": uma por estrutura visível (ignora o solo), na ordem da legenda. */
export function separatePanels(
  images: { instance_id: string; width: number; height: number; structures: Structure[] }[],
  p: StructPrefs, order?: string[],
): SeparatePanel[] {
  const noSolo = { ...p, solo: null };
  const out: SeparatePanel[] = [];
  for (const img of images) {
    for (const st of img.structures) {
      if (!isVisible(st, noSolo)) continue;
      const box = structureBox(st);
      if (!box) continue;
      out.push({ key: st.key, label: st.label, instanceId: img.instance_id, structure: st,
        crop: cropRect(box, img.width, img.height) });
    }
  }
  if (order) {
    const idx = new Map(order.map((k, i) => [k, i]));
    out.sort((a, b) => (idx.get(a.key) ?? 1e9) - (idx.get(b.key) ?? 1e9));
  }
  return out;
}

/** Zoom/pan do ViewerPane que enquadra `box` (pan em px de tela relativo ao centro). */
export function fitBoxView(
  box: [number, number, number, number], imgW: number, imgH: number, viewW: number, viewH: number, maxZoom = 12,
): { zoom: number; pan: { x: number; y: number } } {
  const fit = Math.min(viewW / imgW, viewH / imgH) || 1;
  const bw = Math.max(1, box[2] - box[0]), bh = Math.max(1, box[3] - box[1]);
  const zoom = Math.min(maxZoom, Math.max(1, 0.8 * Math.min(viewW / (bw * fit), viewH / (bh * fit))));
  const s = fit * zoom;
  const cx = (box[0] + box[2]) / 2, cy = (box[1] + box[3]) / 2;
  return { zoom, pan: zoom === 1 ? { x: 0, y: 0 } : { x: s * (imgW / 2 - cx), y: s * (imgH / 2 - cy) } };
}

// ---------------- hook: estado + persistência por chave (estudo/incidência)
export function useStructurePrefs(storageKey: string): [StructPrefs, (a: PrefsAction) => void] {
  const [prefs, dispatch] = useReducer(prefsReducer, storageKey, loadPrefs);
  const loadedKey = useRef(storageKey);
  useEffect(() => {
    if (loadedKey.current === storageKey) return;
    loadedKey.current = storageKey;
    dispatch({ type: "load", prefs: loadPrefs(storageKey) });
  }, [storageKey]);
  const first = useRef(true);
  useEffect(() => {
    if (first.current) { first.current = false; return; }   // não grava o padrão só por abrir
    savePrefs(loadedKey.current, prefs);
  }, [prefs]);
  return [prefs, dispatch];
}
