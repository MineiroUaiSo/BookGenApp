import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import RXViewer from "../features/rx/RXViewer";
import { LOCAL_RX_FILTERS, RX_FILTER_AVISO, sliderParam, validSpecs } from "../features/rx/filters";
import type { RXAnalysis } from "../types/api";
import { structures } from "./fixtures";

const analysis: RXAnalysis = {
  study_id: "s1", findings: [], recon3d_available: false, warnings: [],
  images: [{
    instance_id: "s1-1", view: "PA", region: "chest", image_png_b64: "AAAA", width: 100, height: 80,
    structures, measurements: [], model_scores: {}, model_probs: {}, model_zones: {}, quality: {},
  } as unknown as RXAnalysis["images"][number]],
};

const baseImg = (c: HTMLElement) => c.querySelector<HTMLImageElement>('img[data-role="base"]')!;
const pendingImg = (c: HTMLElement) => c.querySelector<HTMLImageElement>('img[data-role="pending"]');

describe("filtros de realce (RX)", () => {
  const origFetch = globalThis.fetch;
  beforeEach(() => {
    // servidor indisponível → fallback local (a lista tem de continuar idêntica)
    globalThis.fetch = (() => Promise.reject(new TypeError("offline"))) as typeof fetch;
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null);   // jsdom sem canvas
  });
  afterEach(() => { globalThis.fetch = origFetch; vi.restoreAllMocks(); });

  it("fallback local: 10 filtros, todos com dica, nenhuma promete detecção", () => {
    expect(LOCAL_RX_FILTERS.map((f) => f.id)).toEqual(
      ["none", "clahe", "unsharp", "edges", "gradient", "log", "sobel", "invert", "bone", "soft"]);
    for (const f of LOCAL_RX_FILTERS) {
      expect(f.hint.length).toBeGreaterThan(5);
      expect(f.hint.toLowerCase()).not.toMatch(/detect|diagnóst|normal/);
    }
    expect(LOCAL_RX_FILTERS.find((f) => f.id === "edges")!.hint).toMatch(/linha pleural \(pneumotórax\)/);
    expect(LOCAL_RX_FILTERS.find((f) => f.id === "gradient")!.hint).toMatch(/cortical das costelas/);
    expect(LOCAL_RX_FILTERS.find((f) => f.id === "unsharp")!.hint).toMatch(/borda de nódulo/);
    expect(LOCAL_RX_FILTERS.find((f) => f.id === "clahe")!.hint).toMatch(/baixo contraste/);
    expect(sliderParam(LOCAL_RX_FILTERS.find((f) => f.id === "unsharp"))).toBe("strength");
    expect(sliderParam(LOCAL_RX_FILTERS.find((f) => f.id === "edges"))).toBe("sigma");
    expect(sliderParam(LOCAL_RX_FILTERS.find((f) => f.id === "sobel"))).toBeNull();
    expect(validSpecs({ filters: LOCAL_RX_FILTERS })).toHaveLength(10);
    expect(validSpecs({ nada: 1 })).toBeNull();
  });

  it("select 'Filtros' lista as opções com dica e o aviso fixo", () => {
    const { container } = render(<RXViewer analysis={analysis} apiBase="http://x/api" />);
    const sel = screen.getByLabelText("Filtros") as HTMLSelectElement;
    expect(sel.options).toHaveLength(10);
    expect(Array.from(sel.options).every((o) => o.title.length > 0)).toBe(true);
    expect(sel.getAttribute("aria-describedby")).toBe("rx-filter-hint");
    expect(container.querySelector("#rx-filter-hint")!.textContent).toContain(RX_FILTER_AVISO);
  });

  it("'Bordas' troca só o src (source=analysis), mantém o canvas; 'Original' restaura", async () => {
    const { container } = render(<RXViewer analysis={analysis} apiBase="http://x/api" />);
    const canvas = container.querySelector(".stage canvas");
    expect(baseImg(container).getAttribute("src")).toBe("data:image/png;base64,AAAA");

    await act(async () => { fireEvent.change(screen.getByLabelText("Filtros"), { target: { value: "edges" } }); });
    await act(async () => { await new Promise((r) => setTimeout(r, 5)); });
    const pend = pendingImg(container)!;
    expect(pend.getAttribute("src")).toMatch(/\/instances\/s1-1\/render\.png\?filter=edges&sigma=2&source=analysis$/);
    // enquanto carrega, a imagem anterior continua visível
    expect(baseImg(container).getAttribute("src")).toBe("data:image/png;base64,AAAA");
    expect(screen.getByLabelText("Filtros").getAttribute("title")).toMatch(/linha pleural/);
    expect(container.querySelector("#rx-filter-hint")!.textContent).toMatch(/linha pleural/);
    expect(screen.getByLabelText("Intensidade do filtro")).toBeTruthy();

    await act(async () => { fireEvent.load(pend); });
    expect(baseImg(container).getAttribute("src")).toContain("filter=edges&sigma=2&source=analysis");
    expect(container.querySelector(".stage canvas")).toBe(canvas);   // canvas de máscaras intocado

    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Original" })); });
    await act(async () => { await new Promise((r) => setTimeout(r, 5)); });
    expect(baseImg(container).getAttribute("src")).toBe("data:image/png;base64,AAAA");
    expect(pendingImg(container)).toBeNull();
    expect(container.querySelector(".stage canvas")).toBe(canvas);
  });

  it("erro ao carregar o filtro volta ao original com aviso", async () => {
    const { container } = render(<RXViewer analysis={analysis} apiBase="http://x/api" />);
    await act(async () => { fireEvent.change(screen.getByLabelText("Filtros"), { target: { value: "invert" } }); });
    await act(async () => { await new Promise((r) => setTimeout(r, 5)); });
    const pend = pendingImg(container)!;
    expect(pend.getAttribute("src")).toContain("filter=invert&source=analysis");
    await act(async () => { fireEvent.error(pend); });
    expect(baseImg(container).getAttribute("src")).toBe("data:image/png;base64,AAAA");
    expect(pendingImg(container)).toBeNull();
    expect(screen.getByRole("status").textContent).toMatch(/exibindo a imagem original/);
  });
});
