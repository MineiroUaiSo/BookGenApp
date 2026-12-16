import type {
  AIReport, BodyRegion, ECGAnalysis, IngestResponse, LaudoRX, RXAnalysis, Recon3DResult, RenderOpts,
  RxFiltersResponse, StudyInfo,
} from "../types/api";

import { connectionErrorMessage, resolveApiBase } from "./apiBase";

export const API_BASE: string = resolveApiBase({
  override: import.meta.env?.VITE_API_BASE as string | undefined,
  dev: Boolean(import.meta.env?.DEV),
});

const origin = (): string | undefined => (typeof window !== "undefined" ? window.location?.origin : undefined);

/** fetch que converte falha de rede em ApiError(0) com mensagem acionável. */
function request(url: string, init: RequestInit | undefined, base: string): Promise<Response> {
  return fetch(url, init).catch((e: unknown) => {
    if (e instanceof DOMException && e.name === "AbortError") throw e;
    throw new ApiError(0, connectionErrorMessage(base, origin()));
  });
}

export interface Health { status: string; ai_available: boolean; models: Record<string, string>; degraded?: string[] }
export interface UploadItem { file: File; path?: string }

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

async function parse<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let detail = res.statusText;
    try { const j = await res.json(); detail = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail ?? j); } catch { /* ignore */ }
    throw new ApiError(res.status, detail);
  }
  return (await res.json()) as T;
}

const json = (body: unknown): RequestInit => ({
  method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body ?? {}),
});

export function buildIngestFormData(items: UploadItem[]): FormData {
  const fd = new FormData();
  for (const it of items) {
    fd.append("files", it.file, it.file.name);
  }
  for (const it of items) {
    fd.append("relative_paths", it.path || (it.file as File & { webkitRelativePath?: string }).webkitRelativePath || it.file.name);
  }
  return fd;
}

export function ingest(items: UploadItem[], onProgress?: (frac: number) => void, base = API_BASE): Promise<IngestResponse> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `${base}/ingest`);
    xhr.responseType = "json";
    xhr.upload.onprogress = (e) => { if (e.lengthComputable) onProgress?.(e.loaded / e.total); };
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) { onProgress?.(1); resolve(xhr.response as IngestResponse); }
      else {
        const d = xhr.response?.detail;
        reject(new ApiError(xhr.status, typeof d === "string" ? d : xhr.statusText || "Falha no envio"));
      }
    };
    xhr.onerror = () => reject(new ApiError(0, connectionErrorMessage(base, origin())));
    xhr.send(buildIngestFormData(items));
  });
}

export const health = (base = API_BASE) => request(`${base}/health`, undefined, base).then(parse<Health>);
export const listStudies = (base = API_BASE) => request(`${base}/studies`, undefined, base).then(parse<StudyInfo[]>);
export const getStudy = (id: string, base = API_BASE) => request(`${base}/studies/${id}`, undefined, base).then(parse<StudyInfo>);

/** URL do PNG da instância. Assinatura nova: `renderUrl(id, { filter, strength, sigma, source, wc, ww }, base)`;
 * a posicional antiga `renderUrl(id, wc, ww, base)` continua válida. */
export function renderUrl(instanceId: string, opts?: RenderOpts, base?: string): string;
export function renderUrl(instanceId: string, wc?: number, ww?: number, base?: string): string;
export function renderUrl(
  instanceId: string, a?: number | RenderOpts, b?: number | string, c?: string,
): string {
  let o: RenderOpts, base: string;
  if (typeof a === "object" && a !== null) { o = a; base = typeof b === "string" ? b : API_BASE; }
  else { o = { wc: a, ww: typeof b === "number" ? b : undefined }; base = c ?? API_BASE; }
  const q = new URLSearchParams();
  if (o.wc != null) q.set("wc", String(o.wc));
  if (o.ww != null) q.set("ww", String(o.ww));
  if (o.filter) q.set("filter", o.filter);
  if (o.strength != null) q.set("strength", String(o.strength));
  if (o.sigma != null) q.set("sigma", String(o.sigma));
  if (o.source) q.set("source", o.source);
  const s = q.toString();
  return `${base}/instances/${instanceId}/render.png${s ? `?${s}` : ""}`;
}

/** Especificação dos filtros de realce (o frontend tem fallback local idêntico em features/rx/filters.ts). */
export const listRxFilters = (base = API_BASE) =>
  request(`${base}/rx/filters`, undefined, base).then(parse<RxFiltersResponse>);

export const analyzeECG = (
  studyId: string, ai: boolean,
  body: { instance_id?: string; layout?: "3x4+1" | "6x2" | "12x1" | "auto" } = {}, base = API_BASE,
) => request(`${base}/ecg/${studyId}/analyze?ai=${ai}`, json(body), base).then(parse<ECGAnalysis>);

export const analyzeRX = (
  studyId: string, ai: boolean, body: { instance_ids?: string[]; region_overrides?: Record<string, BodyRegion>; send_images_to_ai?: boolean } = {}, base = API_BASE,
) => request(`${base}/rx/${studyId}/analyze?ai=${ai}`, json(body), base).then(parse<RXAnalysis>);

/** `sendImages` (opt-in) só vale para RX: o ECG nunca leva o campo. */
export const fetchAI = (
  kind: "ecg" | "rx", studyId: string, base = API_BASE, opts: { sendImages?: boolean; signal?: AbortSignal } = {},
) =>
  request(`${base}/${kind}/${studyId}/ai`,
    { ...json(kind === "rx" ? { send_images_to_ai: opts.sendImages === true } : {}), signal: opts.signal }, base)
    .then(parse<AIReport>);

/** Descrição completa do laudo RX redigida por IA (só fatos estruturados) e verificada; chamada à parte. */
export const fetchDescricaoIA = (studyId: string, base = API_BASE, opts: { signal?: AbortSignal } = {}) =>
  request(`${base}/rx/${studyId}/descricao`, { ...json({}), signal: opts.signal }, base)
    .then(parse<{ laudo_rx: LaudoRX | null; laudo_rx_markdown: string }>);

export interface RulePpvEntry { ppv: number; ic_inf: number; ic_sup: number; n: number; fonte: string }
export interface RulePpv { _meta: Record<string, unknown>; codes: Record<string, RulePpvEntry> }
export const fetchRulePpv = (base = API_BASE) => request(`${base}/rule-ppv`, undefined, base).then(parse<RulePpv>);

export const sendFeedback = (
  studyId: string, body: { kind: "ecg" | "rx"; code: string; verdict: "agree" | "disagree" }, base = API_BASE,
) => request(`${base}/feedback/${studyId}`, json(body), base).then(parse<{ ok: boolean }>);

export const recon3d = (
  studyId: string, body: { frontal_id?: string; lateral_id?: string } = {}, base = API_BASE,
) => request(`${base}/rx/${studyId}/recon3d`, json(body), base).then(parse<Recon3DResult>);

export const modelUrl = (studyId: string, base = API_BASE) => `${base}/recon3d/${studyId}/model.glb`;
