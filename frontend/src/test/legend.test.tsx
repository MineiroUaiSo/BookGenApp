import { fireEvent, render, screen } from "@testing-library/react";
import { useReducer } from "react";
import { describe, expect, it } from "vitest";
import Legend from "../features/rx/Legend";
import { DEFAULT_PREFS, prefsReducer } from "../features/rx/structurePrefs";
import type { Structure } from "../types/api";
import { structures } from "./fixtures";

const withEst: Structure[] = [
  ...structures,
  { key: "trachea", label: "Traqueia (estimativa)", category: "airway", color: "#a855f7", polygon: [], confidence: 0.3, origin: "heuristic" },
];

function Host({ list = structures, onSelect }: { list?: Structure[]; onSelect?: (k: string) => void }) {
  const [prefs, dispatch] = useReducer(prefsReducer, DEFAULT_PREFS);
  return <Legend structures={list} prefs={prefs} dispatch={dispatch} hoverKey={null} onHover={() => {}} onSelect={onSelect} />;
}

const eye = (name: RegExp | string) => screen.getByRole("button", { name: typeof name === "string" ? `Visível: ${name}` : name });

describe("Legend", () => {
  it("agrupa por categoria; alterna, mostra/oculta tudo e inverte", () => {
    render(<Host />);
    expect(screen.getByRole("group", { name: "Pulmões" })).toBeTruthy();
    expect(screen.getByRole("group", { name: "Ossos" })).toBeTruthy();
    const heart = eye("Coração");
    expect(heart.getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(heart);
    expect(heart.getAttribute("aria-pressed")).toBe("false");
    fireEvent.click(screen.getByText("Inverter seleção"));
    expect(eye("Coração").getAttribute("aria-pressed")).toBe("true");
    expect(eye("Pulmão direito").getAttribute("aria-pressed")).toBe("false");
    fireEvent.click(screen.getByText("Ocultar tudo"));
    expect(eye("Coração").getAttribute("aria-pressed")).toBe("false");
    fireEvent.click(screen.getByText("Mostrar tudo"));
    expect(eye("Pulmão direito").getAttribute("aria-pressed")).toBe("true");
  });

  it("Solo isola uma estrutura; grupo oculta/mostra; opacidade individual e do grupo", () => {
    render(<Host />);
    fireEvent.click(screen.getByRole("button", { name: "Solo: Coração" }));
    expect(screen.getByRole("button", { name: "Solo: Coração" }).getAttribute("aria-pressed")).toBe("true");
    expect(eye("Pulmão direito").getAttribute("aria-pressed")).toBe("false");
    expect(screen.getByText(/Solo: Coração/, { selector: "span" })).toBeTruthy();
    fireEvent.click(screen.getByText("Sair do solo"));
    expect(eye("Pulmão direito").getAttribute("aria-pressed")).toBe("true");

    fireEvent.click(screen.getByRole("button", { name: "Ocultar grupo Pulmões" }));
    expect(eye("Pulmão direito").getAttribute("aria-pressed")).toBe("false");
    expect(eye("Pulmão esquerdo").getAttribute("aria-pressed")).toBe("false");
    expect(eye("Coração").getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(screen.getByRole("button", { name: "Mostrar grupo Pulmões" }));
    expect(eye("Pulmão esquerdo").getAttribute("aria-pressed")).toBe("true");

    const op = screen.getByLabelText("Opacidade de Coração") as HTMLInputElement;
    fireEvent.change(op, { target: { value: "0.3" } });
    expect(op.value).toBe("0.3");
    const gop = screen.getByLabelText("Opacidade do grupo Ossos") as HTMLInputElement;
    fireEvent.change(gop, { target: { value: "0.5" } });
    expect(gop.value).toBe("0.5");
    fireEvent.change(screen.getByLabelText("Opacidade do destaque"), { target: { value: "0.8" } });
    expect(screen.getByText("80%")).toBeTruthy();
    fireEvent.click(screen.getByText("Restaurar padrão"));
    expect((screen.getByLabelText("Opacidade de Coração") as HTMLInputElement).value).toBe("1");
  });

  it("modo de contorno desabilita os controles que não se aplicam", () => {
    render(<Host />);
    fireEvent.change(screen.getByLabelText("Modo de contorno"), { target: { value: "outline" } });
    expect((screen.getByLabelText("Opacidade do destaque") as HTMLInputElement).disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Modo de contorno"), { target: { value: "fill" } });
    expect((screen.getByLabelText("Espessura do contorno") as HTMLInputElement).disabled).toBe(true);
  });

  it("estimativa ganha selo 'baixa confiança' e pode ser ocultada", () => {
    const sel: string[] = [];
    render(<Host list={withEst} onSelect={(k) => sel.push(k)} />);
    expect(screen.getAllByText("baixa confiança")).toHaveLength(1);
    fireEvent.click(screen.getByLabelText(/Ocultar estimativas \(1\)/));
    expect(eye(/Visível: Traqueia/).getAttribute("aria-pressed")).toBe("false");
    expect(eye("Coração").getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(screen.getByRole("button", { name: /^Coração$/ }));
    expect(sel).toEqual(["heart"]);
  });
});
