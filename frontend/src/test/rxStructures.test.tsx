import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import RXViewer from "../features/rx/RXViewer";
import type { RXAnalysis, Structure } from "../types/api";

const sq = (x0: number, y0: number, x1: number, y1: number) => [[x0, y0], [x1, y0], [x1, y1], [x0, y1]];
const structures: Structure[] = [
  { key: "lung_r", label: "Pulmão direito", category: "lung", color: "#3b82f6", polygon: sq(5, 5, 45, 70), bbox: [5, 5, 45, 70], confidence: 0.9, origin: "model", area_mm2: 12345 },
  { key: "heart", label: "Coração", category: "heart_vessels", color: "#ef4444", polygon: sq(40, 40, 70, 70), bbox: [40, 40, 70, 70], confidence: 0.85, origin: "model" },
  { key: "trachea", label: "Traqueia", category: "airway", color: "#a855f7", polygon: sq(45, 0, 55, 30), bbox: [45, 0, 55, 30], confidence: 0.3, origin: "heuristic" },
];
const analysis: RXAnalysis = {
  study_id: "st-9", findings: [], recon3d_available: false, warnings: [],
  images: [{ instance_id: "st-9-1", view: "PA", region: "chest", image_png_b64: "AAAA", width: 100, height: 80,
    structures, measurements: [], model_scores: {}, quality: {} }],
};

describe("RXViewer — estruturas", () => {
  const origFetch = globalThis.fetch;
  beforeEach(() => {
    globalThis.fetch = (() => Promise.reject(new TypeError("offline"))) as typeof fetch;
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null);
    localStorage.clear();
  });
  afterEach(() => { globalThis.fetch = origFetch; vi.restoreAllMocks(); localStorage.clear(); });

  it("Separar estruturas: um painel por estrutura visível; clicar volta à vista completa em solo com o cartão", async () => {
    render(<RXViewer analysis={analysis} apiBase="http://x/api" />);
    fireEvent.click(screen.getByRole("button", { name: "Visível: Coração" }));
    fireEvent.click(screen.getByRole("button", { name: "Separar estruturas" }));
    const grid = screen.getByRole("list", { name: "Estruturas separadas" });
    expect(grid.querySelectorAll("li")).toHaveLength(2);   // coração oculto não aparece
    expect(screen.queryByRole("application")).toBeNull();
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: /Pulmão direito: abrir na vista completa em solo/ }));
      await new Promise((r) => setTimeout(r, 5));
    });
    expect(screen.getByRole("application")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Solo: Pulmão direito" }).getAttribute("aria-pressed")).toBe("true");
    const card = screen.getByRole("region", { name: /Estrutura selecionada: Pulmão direito/ });
    expect(card.textContent).toMatch(/12\.345 mm²/);
    expect(card.textContent).toMatch(/90%/);
    expect(card.textContent).toMatch(/modelo/);
    // preferências persistidas por estudo/incidência
    expect(JSON.parse(localStorage.getItem("medlens.rx.prefs.v1:st-9:st-9-1")!).solo).toBe("lung_r");
  });

  it("cartão de estrutura de baixa confiança mostra o aviso; Fechar some", () => {
    render(<RXViewer analysis={analysis} apiBase="http://x/api" />);
    fireEvent.click(screen.getByRole("button", { name: /^Traqueia/ }));
    const card = screen.getByRole("region", { name: /Estrutura selecionada: Traqueia/ });
    expect(card.textContent).toMatch(/heurística/);
    expect(card.textContent).toMatch(/Baixa confiança/);
    expect(card.textContent).toMatch(/sem calibração/);
    fireEvent.click(screen.getByRole("button", { name: "Centralizar/zoom" }));
    fireEvent.click(screen.getByRole("button", { name: "Fechar detalhes" }));
    expect(screen.queryByRole("region", { name: /Estrutura selecionada/ })).toBeNull();
  });

  it("restaura as preferências salvas ao reabrir o estudo", () => {
    localStorage.setItem("medlens.rx.prefs.v1:st-9:st-9-1", JSON.stringify({ hidden: ["heart"], fill: 0.2 }));
    render(<RXViewer analysis={analysis} apiBase="http://x/api" />);
    expect(screen.getByRole("button", { name: "Visível: Coração" }).getAttribute("aria-pressed")).toBe("false");
    expect((screen.getByLabelText("Opacidade do destaque") as HTMLInputElement).value).toBe("0.2");
  });
});
