import { describe, expect, it } from "vitest";
import { buildIngestFormData, fetchAI, health, listRxFilters, renderUrl } from "../api/client";

describe("api client", () => {
  it("builds FormData with files and relative_paths", () => {
    const a = new File(["a"], "a.dcm"), b = new File(["b"], "b.dcm");
    const fd = buildIngestFormData([{ file: a, path: "pasta/a.dcm" }, { file: b }]);
    expect(fd.getAll("files")).toHaveLength(2);
    expect(fd.getAll("relative_paths")).toEqual(["pasta/a.dcm", "b.dcm"]);
  });
  it("falha de rede vira ApiError com mensagem útil citando a base", async () => {
    const orig = globalThis.fetch;
    globalThis.fetch = (() => Promise.reject(new TypeError("Failed to fetch"))) as typeof fetch;
    try {
      await expect(health("http://localhost:8010/api")).rejects.toMatchObject({
        status: 0, message: expect.stringContaining("http://localhost:8010/api"),
      });
      await expect(health("http://localhost:8010/api")).rejects.toThrow(/backend está rodando/);
    } finally { globalThis.fetch = orig; }
  });
  it("builds render url with window/level", () => {
    expect(renderUrl("i1", 40, 400, "http://x/api")).toBe("http://x/api/instances/i1/render.png?wc=40&ww=400");
    expect(renderUrl("i1", undefined, undefined, "http://x/api")).toBe("http://x/api/instances/i1/render.png");
  });
  it("render url com objeto de opções (filtro/fonte) e compatível com a posicional", () => {
    expect(renderUrl("i1", { filter: "edges", sigma: 3, source: "analysis" }, "http://x/api"))
      .toBe("http://x/api/instances/i1/render.png?filter=edges&sigma=3&source=analysis");
    expect(renderUrl("i1", { wc: 40, ww: 400 }, "http://x/api")).toBe(renderUrl("i1", 40, 400, "http://x/api"));
    expect(renderUrl("i1", { filter: "clahe", strength: 1.5 }, "http://x/api"))
      .toBe("http://x/api/instances/i1/render.png?filter=clahe&strength=1.5");
    expect(renderUrl("i1", {}, "http://x/api")).toBe("http://x/api/instances/i1/render.png");
  });
  it("listRxFilters lê GET /rx/filters", async () => {
    const orig = globalThis.fetch;
    let url = "";
    globalThis.fetch = ((u: string) => {
      url = u;
      return Promise.resolve(new Response(JSON.stringify({ filters: [], aviso: "a" }), { status: 200 }));
    }) as typeof fetch;
    try {
      expect(await listRxFilters("http://x/api")).toEqual({ filters: [], aviso: "a" });
      expect(url).toBe("http://x/api/rx/filters");
    } finally { globalThis.fetch = orig; }
  });
  it("fetchAI repassa o AbortSignal ao fetch e propaga AbortError", async () => {
    const orig = globalThis.fetch;
    let visto: AbortSignal | undefined;
    globalThis.fetch = ((_u: string, init?: RequestInit) => {
      visto = init?.signal ?? undefined;
      return Promise.reject(new DOMException("abortado", "AbortError"));
    }) as typeof fetch;
    try {
      const ctl = new AbortController();
      await expect(fetchAI("rx", "s1", "http://x/api", { signal: ctl.signal })).rejects.toMatchObject({ name: "AbortError" });
      expect(visto).toBe(ctl.signal);
    } finally { globalThis.fetch = orig; }
  });
});
