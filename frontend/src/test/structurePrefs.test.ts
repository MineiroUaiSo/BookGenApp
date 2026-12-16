import { act, renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  DEFAULT_PREFS, ESTIMATE_ALPHA, cropRect, fillAlpha, fitBoxView, isEstimate, isVisible, loadPrefs, prefsReducer,
  prefsStorageKey, savePrefs, separatePanels, structureBox, useStructurePrefs, type StructPrefs,
} from "../features/rx/structurePrefs";
import type { Structure } from "../types/api";

const S = (key: string, category: Structure["category"], extra: Partial<Structure> = {}): Structure => ({
  key, label: key, category, color: "#ff0000", polygon: [[10, 10], [50, 10], [50, 40], [10, 40]],
  bbox: [10, 10, 50, 40], confidence: 0.9, origin: "model", ...extra,
});
const list = [S("lung_r", "lung"), S("lung_l", "lung"), S("heart", "heart_vessels"), S("spine", "bone"),
  S("trachea", "airway", { origin: "heuristic", confidence: 0.4 })];
const all = list.map((s) => s.key);
const run = (...acts: Parameters<typeof prefsReducer>[1][]) => acts.reduce(prefsReducer, DEFAULT_PREFS);
const visible = (p: StructPrefs) => list.filter((s) => isVisible(s, p)).map((s) => s.key);

describe("structurePrefs — visibilidade", () => {
  it("solo isola, clicar de novo desfaz; force não desfaz", () => {
    expect(visible(run({ type: "solo", key: "heart" }))).toEqual(["heart"]);
    expect(visible(run({ type: "solo", key: "heart" }, { type: "solo", key: "heart" }))).toEqual(all);
    expect(visible(run({ type: "solo", key: "heart" }, { type: "solo", key: "heart", force: true }))).toEqual(["heart"]);
  });

  it("alternar outra estrutura durante o solo mantém o solo + a alternada", () => {
    const p = run({ type: "solo", key: "heart" }, { type: "toggle", key: "spine", all });
    expect(p.solo).toBeNull();
    expect(visible(p)).toEqual(["heart", "spine"]);
  });

  it("grupo, mostrar/ocultar tudo e inverter", () => {
    const g = run({ type: "setVisible", keys: ["lung_r", "lung_l"], visible: false });
    expect(visible(g)).toEqual(["heart", "spine", "trachea"]);
    expect(visible(prefsReducer(g, { type: "invert", keys: all }))).toEqual(["lung_r", "lung_l"]);
    expect(visible(run({ type: "setVisible", keys: all, visible: false }))).toEqual([]);
    expect(visible(prefsReducer(g, { type: "setVisible", keys: all, visible: true }))).toEqual(all);
  });

  it("ocultar estimativas e detecção de baixa confiança", () => {
    expect(isEstimate(S("x", "bone", { origin: "heuristic" }))).toBe(true);
    expect(isEstimate(S("x", "bone", { label: "Esterno (estimativa, 1 incidência)" }))).toBe(true);
    expect(isEstimate(S("x", "bone", { confidence: 0.3 }))).toBe(true);
    expect(isEstimate(S("x", "bone"))).toBe(false);
    expect(visible(run({ type: "hideEstimates", value: true }))).toEqual(["lung_r", "lung_l", "heart", "spine"]);
  });
});

describe("structurePrefs — opacidade", () => {
  it("global × grupo × individual × fator de estimativa; 'só contorno' zera o preenchimento", () => {
    const p = run({ type: "fill", value: 0.8 }, { type: "groupOpacity", category: "lung", value: 0.5 },
      { type: "opacity", key: "lung_r", value: 0.5 });
    expect(fillAlpha(list[0], p)).toBeCloseTo(0.2);
    expect(fillAlpha(list[1], p)).toBeCloseTo(0.4);
    expect(fillAlpha(list[2], p)).toBeCloseTo(0.8);
    expect(fillAlpha(list[4], p)).toBeCloseTo(0.8 * ESTIMATE_ALPHA);
    expect(fillAlpha(list[2], prefsReducer(p, { type: "outlineMode", value: "outline" }))).toBe(0);
    expect(run({ type: "fill", value: 7 }).fill).toBe(1);
    expect(run({ type: "outlineWidth", value: 99 }).outlineWidth).toBe(8);
    expect(prefsReducer(p, { type: "reset" })).toEqual(DEFAULT_PREFS);
  });
});

describe("structurePrefs — geometria", () => {
  it("bbox do polígono quando falta bbox; recorte quadrado com margem, dentro da imagem", () => {
    expect(structureBox({ bbox: null, polygon: [[5, 6], [20, 6], [20, 30]] })).toEqual([5, 6, 20, 30]);
    expect(structureBox({ bbox: null, polygon: [] })).toBeNull();
    const c = cropRect([10, 10, 50, 40], 100, 80);
    expect(c.w).toBeCloseTo(52); expect(c.h).toBeCloseTo(52);
    expect(c.x).toBeGreaterThanOrEqual(0); expect(c.y).toBeGreaterThanOrEqual(0);
    const edge = cropRect([90, 70, 100, 80], 100, 80);
    expect(edge.x + edge.w).toBeLessThanOrEqual(100); expect(edge.y + edge.h).toBeLessThanOrEqual(80);
  });

  it("painéis de 'Separar estruturas': só visíveis, ignora o solo, segue a ordem pedida", () => {
    const img = { instance_id: "i1", width: 100, height: 80, structures: list };
    const p = run({ type: "toggle", key: "spine" }, { type: "solo", key: "heart" });
    const panels = separatePanels([img], p, ["heart", "trachea", "lung_l", "lung_r"]);
    expect(panels.map((x) => x.key)).toEqual(["heart", "trachea", "lung_l", "lung_r"]);
    expect(panels.every((x) => x.instanceId === "i1")).toBe(true);
    expect(separatePanels([img], run({ type: "hideEstimates", value: true })).map((x) => x.key)).not.toContain("trachea");
  });

  it("fitBoxView centraliza a bbox (pan) e limita o zoom", () => {
    const v = fitBoxView([0, 0, 50, 50], 100, 100, 400, 400);
    expect(v.zoom).toBeCloseTo(1.6);
    // centro da bbox (25,25) vai para o centro da tela: pan = s*(W/2 - cx) = 4*1.6*25
    expect(v.pan.x).toBeCloseTo(160); expect(v.pan.y).toBeCloseTo(160);
    expect(fitBoxView([0, 0, 1, 1], 100, 100, 400, 400).zoom).toBe(12);
    expect(fitBoxView([0, 0, 100, 100], 100, 100, 400, 400)).toEqual({ zoom: 1, pan: { x: 0, y: 0 } });
  });
});

describe("structurePrefs — persistência", () => {
  afterEach(() => { localStorage.clear(); vi.restoreAllMocks(); });

  it("salva e carrega por estudo/incidência; dados inválidos viram padrão saneado", () => {
    const k = prefsStorageKey("s1", "i1");
    expect(k).toBe("medlens.rx.prefs.v1:s1:i1");
    const p = run({ type: "solo", key: "heart" }, { type: "fill", value: 0.2 }, { type: "color", key: "heart", value: "#00ff00" });
    savePrefs(k, p);
    expect(loadPrefs(k)).toEqual(p);
    expect(loadPrefs(prefsStorageKey("s1", "i2"))).toEqual(DEFAULT_PREFS);
    localStorage.setItem(k, JSON.stringify({ hidden: [1, "a"], fill: "x", colors: { a: "javascript:" }, outlineMode: "zzz" }));
    expect(loadPrefs(k)).toEqual({ ...DEFAULT_PREFS, hidden: ["a"] });
    localStorage.setItem(k, "{não é json");
    expect(loadPrefs(k)).toEqual(DEFAULT_PREFS);
  });

  it("localStorage que lança não quebra", () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => { throw new Error("blocked"); });
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new Error("blocked"); });
    expect(loadPrefs("x")).toEqual(DEFAULT_PREFS);
    expect(() => savePrefs("x", DEFAULT_PREFS)).not.toThrow();
  });

  it("hook: grava ao mudar e recarrega ao trocar de chave", () => {
    const { result, rerender } = renderHook(({ k }) => useStructurePrefs(k), { initialProps: { k: "a" } });
    act(() => result.current[1]({ type: "solo", key: "heart" }));
    expect(JSON.parse(localStorage.getItem("a")!).solo).toBe("heart");
    rerender({ k: "b" });
    expect(result.current[0].solo).toBeNull();
    act(() => result.current[1]({ type: "fill", value: 0.9 }));
    expect(JSON.parse(localStorage.getItem("a")!).fill).toBe(DEFAULT_PREFS.fill);
    rerender({ k: "a" });
    expect(result.current[0].solo).toBe("heart");
  });
});
