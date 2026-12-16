/** Filtros de realce visual do RX — fallback local IDÊNTICO a backend/app/rx/filters.py (GET /api/rx/filters).
 * Inspirado em robocorp/example-x-ray-image-processing (Apache-2.0). Realce visual: não altera medidas nem a
 * segmentação, pode criar artefatos e não vai para a IA. */
import type { RxFilterId, RxFilterParam, RxFilterParamName, RxFilterSpec } from "../../types/api";

export const RX_FILTER_AVISO = "Realce visual para estudo — não altera as medidas; pode gerar artefatos.";

const p = (label: string, min: number, max: number, def: number, step: number): RxFilterParam =>
  ({ label, min, max, default: def, step });

export const LOCAL_RX_FILTERS: RxFilterSpec[] = [
  { id: "none", label: "Original", hint: "Imagem original", params: {} },
  { id: "clahe", label: "Contraste local (CLAHE)",
    hint: "Realça regiões de baixo contraste: retrocardíaco, bases, partes moles",
    params: { strength: p("Intensidade", 0.5, 4, 1, 0.1) } },
  { id: "unsharp", label: "Nitidez (unsharp)",
    hint: "Acentua contornos finos: trama vascular, linhas, borda de nódulo",
    params: { sigma: p("Raio", 1, 8, 2, 0.5), strength: p("Intensidade", 0.5, 3, 1.5, 0.1) } },
  { id: "edges", label: "Bordas",
    hint: "Bordas: linha pleural (pneumotórax), contorno das costelas e do diafragma",
    params: { sigma: p("Suavização", 1, 6, 2, 0.5) } },
  { id: "gradient", label: "Gradiente",
    hint: "Transições de densidade: cortical das costelas, silhueta cardíaca",
    params: { sigma: p("Suavização", 1, 6, 2, 0.5) } },
  { id: "log", label: "Laplaciano (LoG)",
    hint: "Estruturas arredondadas pequenas (nódulo, granuloma) e linhas finas",
    params: { sigma: p("Escala", 1, 8, 3, 0.5) } },
  { id: "sobel", label: "Sobel",
    hint: "Bordas sem suavização (corticais, traços de fratura); mais ruidoso", params: {} },
  { id: "invert", label: "Negativo",
    hint: "Negativo: alguns nódulos e linhas ficam mais evidentes", params: {} },
  { id: "bone", label: "Janela óssea",
    hint: "\"Janela óssea\": costelas, clavículas, coluna",
    params: { strength: p("Intensidade", 0.5, 2, 1, 0.1) } },
  { id: "soft", label: "Partes moles",
    hint: "Partes moles/parênquima: opacidades tênues", params: {} },
];

/** Parâmetro controlado pelo slider "Intensidade": strength se houver, senão sigma; null = sem slider. */
export function sliderParam(spec: RxFilterSpec | undefined): RxFilterParamName | null {
  if (!spec) return null;
  if (spec.params.strength) return "strength";
  if (spec.params.sigma) return "sigma";
  return null;
}

/** Valida a resposta do servidor; qualquer formato inesperado → null (usa o fallback local). */
export function validSpecs(x: unknown): RxFilterSpec[] | null {
  const arr = (x as { filters?: unknown })?.filters;
  if (!Array.isArray(arr) || !arr.length) return null;
  const ok = arr.every((f) => f && typeof f.id === "string" && typeof f.label === "string"
    && typeof f.hint === "string" && typeof f.params === "object");
  return ok && arr.some((f) => f.id === "none") ? (arr as RxFilterSpec[]) : null;
}

export interface ActiveFilter { id: RxFilterId; strength?: number; sigma?: number }
