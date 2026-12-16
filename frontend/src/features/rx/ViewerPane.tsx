import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { RXImageAnalysis, Structure } from "../../types/api";
import { renderUrl } from "../../api/client";
import { centroid, cutoutMask, maskLayerPlan, pointInPolygon, tintMask } from "./maskUtils";
import { labelBox, placeLabel, type Bounds } from "./labelLayout";
import type { ActiveFilter } from "./filters";
import { DIM_ALPHA, fillAlpha, fitBoxView, isEstimate, isVisible, structureBox, type StructPrefs } from "./structurePrefs";

export interface PaneProps {
  image: RXImageAnalysis;
  label: string;
  /** visibilidade/solo/opacidades/contorno (ver structurePrefs.ts) */
  prefs: StructPrefs;
  labels: boolean;
  measurements: boolean;
  hoverKey: string | null;
  onHover: (k: string | null) => void;
  selectedKey?: string | null;
  /** clique (sem arrastar) numa estrutura visível; null = clique fora */
  onSelect?: (k: string | null) => void;
  /** pedido de "Centralizar/zoom": muda `n` para repetir com a mesma estrutura */
  focusReq?: { key: string; n: number } | null;
  highlightMeas: string | null;
  wl: { wc: number; ww: number } | null;
  apiBase: string;
  /** realce visual (render.png?filter=&source=analysis): troca só o <img>; máscaras/medidas intocadas */
  filter?: ActiveFilter | null;
}

const MEAS_COLOR = "#ffd400";

export default function ViewerPane(p: PaneProps) {
  const { image } = p;
  const boxRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [size, setSize] = useState({ w: 600, h: 600 });
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const [masks, setMasks] = useState<Record<string, HTMLCanvasElement | null>>({});
  const drag = useRef<{ x: number; y: number; px: number; py: number; moved: boolean } | null>(null);
  const [dragging, setDragging] = useState(false);

  const fit = Math.min(size.w / image.width, size.h / image.height) || 1;
  const s = fit * zoom;
  const tx = size.w / 2 + pan.x - (image.width * s) / 2;
  const ty = size.h / 2 + pan.y - (image.height * s) / 2;

  // reset view when image changes
  useEffect(() => { setZoom(1); setPan({ x: 0, y: 0 }); }, [image.instance_id]);

  // measure container
  useEffect(() => {
    const el = boxRef.current;
    if (!el) return;
    const upd = () => { const r = el.getBoundingClientRect(); if (r.width > 0) setSize({ w: r.width, h: r.height || r.width }); };
    upd();
    if (typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(upd);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  // decode masks
  useEffect(() => {
    let alive = true;
    setMasks({});
    for (const st of image.structures) {
      if (!st.mask_png_b64) continue;
      tintMask(st.mask_png_b64, st.color, image.width, image.height).then((c) => {
        if (alive) setMasks((m) => ({ ...m, [st.key]: c }));
      });
    }
    return () => { alive = false; };
  }, [image]);

  // pulmões com o coração recortado + coração por cima (sem pintar a sobreposição)
  const layers = useMemo(() => {
    const plan = maskLayerPlan(image.structures);
    return plan.map((l) => {
      const m = masks[l.key];
      const cutters = l.cutBy.map((k) => masks[k]).filter((c): c is HTMLCanvasElement => !!c);
      return { key: l.key, mask: m ? cutoutMask(m, cutters) : null };
    });
  }, [image.structures, masks]);

  const zoomAt = useCallback((factor: number, cx: number, cy: number) => {
    setZoom((z) => {
      const nz = Math.min(12, Math.max(1, z * factor));
      const ratio = nz / z;
      setPan((pp) => {
        if (nz === 1) return { x: 0, y: 0 };
        const ox = cx - size.w / 2, oy = cy - size.h / 2;
        return { x: ox - (ox - pp.x) * ratio, y: oy - (oy - pp.y) * ratio };
      });
      return nz;
    });
  }, [size.w, size.h]);

  // non-passive wheel
  useEffect(() => {
    const el = boxRef.current;
    if (!el) return;
    const h = (e: WheelEvent) => {
      e.preventDefault();
      const r = el.getBoundingClientRect();
      zoomAt(e.deltaY < 0 ? 1.15 : 1 / 1.15, e.clientX - r.left, e.clientY - r.top);
    };
    el.addEventListener("wheel", h, { passive: false });
    return () => el.removeEventListener("wheel", h);
  }, [zoomAt]);

  const toImage = (clientX: number, clientY: number): [number, number] => {
    const r = boxRef.current!.getBoundingClientRect();
    return [(clientX - r.left - tx) / s, (clientY - r.top - ty) / s];
  };

  const hit = (ix: number, iy: number): Structure | null => {
    let best: Structure | null = null, bestA = Infinity;
    for (const st of image.structures) {
      if (!isVisible(st, p.prefs) || st.polygon.length < 3) continue;
      if (pointInPolygon(ix, iy, st.polygon)) {
        const b = st.bbox;
        const a = b && b.length === 4 ? (b[2] - b[0]) * (b[3] - b[1]) : 1e12;
        if (a < bestA) { best = st; bestA = a; }
      }
    }
    return best;
  };

  const onPointerDown = (e: React.PointerEvent) => {
    // botões sobrepostos (zoom): sem captura/arrasto, senão o clique iria para o viewport e selecionaria a estrutura
    if ((e.target as HTMLElement).closest?.("button")) return;
    drag.current = { x: e.clientX, y: e.clientY, px: pan.x, py: pan.y, moved: false };
    (e.currentTarget as HTMLElement).setPointerCapture?.(e.pointerId);
  };
  const onPointerMove = (e: React.PointerEvent) => {
    const d = drag.current;
    if (d && e.buttons) {
      const dx = e.clientX - d.x, dy = e.clientY - d.y;
      if (Math.abs(dx) + Math.abs(dy) > 3) { d.moved = true; setDragging(true); }
      if (d.moved && zoom > 1) setPan({ x: d.px + dx, y: d.py + dy });
      return;
    }
    const [ix, iy] = toImage(e.clientX, e.clientY);
    const h = hit(ix, iy);
    if ((h?.key ?? null) !== p.hoverKey) p.onHover(h?.key ?? null);
  };
  const onPointerUp = (e: React.PointerEvent) => {
    const d = drag.current;
    drag.current = null; setDragging(false);
    if (d && !d.moved && p.onSelect) {
      const [ix, iy] = toImage(e.clientX, e.clientY);
      p.onSelect(hit(ix, iy)?.key ?? null);
    }
  };

  // "Centralizar/zoom": enquadra a bbox da estrutura pedida
  useEffect(() => {
    const req = p.focusReq;
    if (!req) return;
    const st = image.structures.find((x) => x.key === req.key);
    const box = st && structureBox(st);
    if (!box) return;
    // mede na hora (o painel pode ter acabado de montar e `size` ainda ser o padrão)
    const r = boxRef.current?.getBoundingClientRect();
    const vw = r && r.width > 0 ? r.width : size.w, vh = r && r.height > 0 ? r.height : size.h;
    const v = fitBoxView(box, image.width, image.height, vw, vh);
    setZoom(v.zoom); setPan(v.pan);
  }, [p.focusReq?.n, p.focusReq?.key, image.instance_id]);

  const onKey = (e: React.KeyboardEvent) => {
    const c = size.w / 2;
    if (e.key === "+" || e.key === "=") zoomAt(1.25, c, size.h / 2);
    else if (e.key === "-") zoomAt(1 / 1.25, c, size.h / 2);
    else if (e.key === "0") { setZoom(1); setPan({ x: 0, y: 0 }); }
    else if (e.key.startsWith("Arrow") && zoom > 1) {
      const st = 30;
      setPan((pp) => ({
        x: pp.x + (e.key === "ArrowLeft" ? st : e.key === "ArrowRight" ? -st : 0),
        y: pp.y + (e.key === "ArrowUp" ? st : e.key === "ArrowDown" ? -st : 0),
      }));
      e.preventDefault();
    }
  };

  // overlay drawing
  useEffect(() => {
    const cv = canvasRef.current;
    const ctx = cv?.getContext?.("2d");
    if (!cv || !ctx) return;
    ctx.clearRect(0, 0, cv.width, cv.height);
    const px = 1 / s;
    // viewport visível (em coordenadas de imagem) para posicionar rótulos sem corte
    const view = {
      left: Math.max(0, -tx / s), top: Math.max(0, -ty / s),
      right: Math.min(image.width, (size.w - tx) / s), bottom: Math.min(image.height, (size.h - ty) / s),
    };
    const byKey = new Map(image.structures.map((st) => [st.key, st]));
    const drawn = layers.map((l) => ({ ...l, st: byKey.get(l.key)! })).filter((l) => l.st);
    const focusKey = p.hoverKey ?? p.selectedKey ?? null;
    const focusOn = !!focusKey && drawn.some((l) => l.st.key === focusKey && isVisible(l.st, p.prefs));
    const mode = p.prefs.outlineMode;
    // foco por último (por cima)
    const ordered = focusOn ? [...drawn.filter((l) => l.st.key !== focusKey), ...drawn.filter((l) => l.st.key === focusKey)] : drawn;
    for (const { st, mask: m } of ordered) {
      if (!isVisible(st, p.prefs)) continue;
      const foc = focusOn && st.key === focusKey;
      const sel = p.selectedKey === st.key;
      const dim = focusOn && !foc ? DIM_ALPHA : 1;
      const est = isEstimate(st);
      let a = fillAlpha(st, p.prefs) * dim;
      if (foc) a = Math.min(1, Math.max(a, mode === "outline" ? 0.2 : 0) + 0.3);
      if (m && a > 0) {
        ctx.globalAlpha = a;
        ctx.drawImage(m, 0, 0);
        ctx.globalAlpha = 1;
      }
      if ((mode !== "fill" || foc || sel) && st.polygon.length > 2) {
        ctx.beginPath();
        st.polygon.forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)));
        ctx.closePath();
        if (!m && foc) { ctx.fillStyle = st.color + "55"; ctx.fill(); }
        const w = p.prefs.outlineWidth * (foc || sel ? 2 : 1);
        if (sel) {   // halo para a seleção ficar visível sobre qualquer cor
          ctx.lineWidth = (w + 2.5) * px; ctx.strokeStyle = "rgba(255,255,255,.85)"; ctx.setLineDash([]); ctx.stroke();
        }
        ctx.globalAlpha = dim < 1 ? 0.45 : 1;
        ctx.strokeStyle = st.color;
        ctx.lineWidth = w * px;
        // estimativa / baixa confiança: contorno tracejado
        ctx.setLineDash(est ? [7 * px, 5 * px] : []);
        ctx.stroke();
        ctx.setLineDash([]);
        ctx.globalAlpha = 1;
      }
    }
    if (p.labels) {
      ctx.font = `${Math.round(12 * px)}px system-ui, sans-serif`;
      ctx.textAlign = "center"; ctx.textBaseline = "middle";
      for (const st of image.structures) {
        if (!isVisible(st, p.prefs) && p.hoverKey !== st.key) continue;
        const c = centroid(st.polygon, st.bbox);
        if (!c) continue;
        ctx.lineWidth = 3 * px; ctx.strokeStyle = "rgba(0,0,0,.8)"; ctx.strokeText(st.label, c[0], c[1]);
        ctx.fillStyle = "#fff"; ctx.fillText(st.label, c[0], c[1]);
      }
    }
    if (p.measurements) {
      const pending: { txt: string; mid: number[] }[] = [];
      for (const me of image.measurements) {
        if (me.drawing.length < 2) continue;
        const hl = p.highlightMeas === me.key;
        ctx.beginPath();
        me.drawing.forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)));
        ctx.strokeStyle = MEAS_COLOR; ctx.lineWidth = (hl ? 4 : 2) * px;
        ctx.setLineDash([6 * px, 4 * px]); ctx.stroke(); ctx.setLineDash([]);
        for (const [x, y] of me.drawing) { ctx.beginPath(); ctx.arc(x, y, 3 * px, 0, Math.PI * 2); ctx.fillStyle = MEAS_COLOR; ctx.fill(); }
        const mid = me.drawing[Math.floor(me.drawing.length / 2)];
        const txt = `${me.label}${me.value != null ? `: ${me.value}${me.unit ?? ""}` : ""}`;
        pending.push({ txt, mid });
      }
      // rótulos depois das linhas, em ordem de y do âncora, evitando caixas já ocupadas
      ctx.font = `${Math.round(12 * px)}px system-ui, sans-serif`;
      ctx.textAlign = "left"; ctx.textBaseline = "middle";
      const occupied: Bounds[] = [];
      for (const { txt, mid } of [...pending].sort((a, b) => a.mid[1] - b.mid[1])) {
        const pl = placeLabel(txt, (t) => ctx.measureText(t).width, [mid[0], mid[1]], view, px, occupied);
        occupied.push(labelBox(pl));
        pl.lines.forEach((ln, i) => {
          const ly = pl.y + i * pl.lineHeight;
          ctx.lineWidth = 3 * px; ctx.strokeStyle = "rgba(0,0,0,.85)"; ctx.strokeText(ln, pl.x, ly);
          ctx.fillStyle = MEAS_COLOR; ctx.fillText(ln, pl.x, ly);
        });
      }
    }
  }, [image, layers, s, tx, ty, size.w, size.h, p.prefs, p.labels, p.measurements, p.hoverKey, p.selectedKey, p.highlightMeas]);

  const original = `data:image/png;base64,${image.image_png_b64}`;
  const fid = p.filter && p.filter.id !== "none" ? p.filter : null;
  const target = useMemo(
    () => (fid
      // filtro age sobre a imagem NORMALIZADA pela análise (a mesma das máscaras) → legenda continua alinhada
      ? renderUrl(image.instance_id, { filter: fid.id, strength: fid.strength, sigma: fid.sigma, source: "analysis" },
        p.apiBase)
      : p.wl ? renderUrl(image.instance_id, p.wl.wc, p.wl.ww, p.apiBase) : original),
    [fid?.id, fid?.strength, fid?.sigma, p.wl, image.instance_id, original, p.apiBase],
  );
  // mantém a imagem anterior enquanto a nova carrega; em erro, volta ao original com aviso
  const [shownSrc, setShownSrc] = useState(target);
  const [failed, setFailed] = useState<string | null>(null);
  useEffect(() => { if (target.startsWith("data:")) setShownSrc(target); }, [target]);
  useEffect(() => { if (target !== failed) setFailed(null); }, [target]);
  const effTarget = failed === target ? original : target;
  const pending = effTarget !== shownSrc && !effTarget.startsWith("data:") ? effTarget : null;
  const src = failed === target ? original : shownSrc;

  return (
    <div className="viewport no-print" ref={boxRef} tabIndex={0} role="application"
      aria-label={`Imagem ${p.label}. Use + e - para zoom, setas para mover, 0 para reiniciar.`}
      style={{ aspectRatio: `${image.width} / ${image.height}` }}
      data-dragging={dragging || undefined}
      onPointerDown={onPointerDown} onPointerMove={onPointerMove} onPointerUp={onPointerUp}
      onPointerLeave={() => p.onHover(null)} onKeyDown={onKey}>
      <span className="view-label">{p.label}</span>
      {failed && (
        <span role="status" className="filter-error" style={{
          position: "absolute", left: ".5rem", bottom: ".5rem", zIndex: 2, background: "rgba(0,0,0,.75)",
          color: "#fff", padding: ".2rem .5rem", borderRadius: 4, fontSize: ".8rem", maxWidth: "calc(100% - 1rem)",
        }}>Não foi possível aplicar o filtro (analise o estudo de novo ou verifique a conexão); exibindo a imagem original.</span>
      )}
      <div className="zoom-ctl">
        <button type="button" aria-label="Aumentar zoom" onClick={() => zoomAt(1.25, size.w / 2, size.h / 2)}>+</button>
        <button type="button" aria-label="Diminuir zoom" onClick={() => zoomAt(1 / 1.25, size.w / 2, size.h / 2)}>−</button>
        <button type="button" aria-label="Reiniciar zoom" onClick={() => { setZoom(1); setPan({ x: 0, y: 0 }); }}>⟲</button>
      </div>
      <div className="stage" style={{ width: image.width, height: image.height, transform: `translate(${tx}px, ${ty}px) scale(${s})` }}>
        <img src={src} alt={`Radiografia ${p.label}`} draggable={false} data-role="base" />
        {pending && (
          <img key={pending} src={pending} alt="" aria-hidden="true" draggable={false} data-role="pending"
            style={{ opacity: 0 }} onLoad={() => setShownSrc(pending)}
            onError={() => { setFailed(pending); setShownSrc(original); }} />
        )}
        <canvas ref={canvasRef} width={image.width} height={image.height} aria-hidden="true" />
      </div>
    </div>
  );
}
