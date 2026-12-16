import { useEffect, useRef, useState } from "react";
import type { RXImageAnalysis } from "../../types/api";
import { tintMask } from "./maskUtils";
import { fillAlpha, isEstimate, type SeparatePanel, type StructPrefs } from "./structurePrefs";

const THUMB = 168;   // px CSS (o canvas usa 2× para ficar nítido)

/** Decodifica cada imagem base uma vez só (todos os painéis da mesma incidência reaproveitam). */
function useBaseImages(images: RXImageAnalysis[]): Record<string, HTMLImageElement> {
  const [map, setMap] = useState<Record<string, HTMLImageElement>>({});
  useEffect(() => {
    let alive = true;
    for (const img of images) {
      const im = new Image();
      im.onload = () => { if (alive) setMap((m) => ({ ...m, [img.instance_id]: im })); };
      im.src = `data:image/png;base64,${img.image_png_b64}`;
    }
    return () => { alive = false; };
  }, [images]);
  return map;
}

function Thumb({ panel, base, image, prefs }: {
  panel: SeparatePanel; base: HTMLImageElement | null; image: RXImageAnalysis; prefs: StructPrefs;
}) {
  const ref = useRef<HTMLCanvasElement>(null);
  const [mask, setMask] = useState<HTMLCanvasElement | null>(null);
  const st = panel.structure;
  useEffect(() => {
    let alive = true;
    setMask(null);
    if (st.mask_png_b64) tintMask(st.mask_png_b64, st.color, image.width, image.height).then((c) => { if (alive) setMask(c); });
    return () => { alive = false; };
  }, [st.mask_png_b64, st.color, image.width, image.height]);

  useEffect(() => {
    const cv = ref.current;
    const ctx = cv?.getContext?.("2d");
    if (!cv || !ctx) return;
    const { x, y, w, h } = panel.crop;
    const k = cv.width / Math.max(w, h);
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.fillStyle = "#000"; ctx.fillRect(0, 0, cv.width, cv.height);
    // centraliza o recorte (pode não ser quadrado perto da borda da imagem)
    ctx.setTransform(k, 0, 0, k, (cv.width - w * k) / 2 - x * k, (cv.height - h * k) / 2 - y * k);
    if (base) ctx.drawImage(base, 0, 0, image.width, image.height);
    // no painel a estrutura fica sempre destacada (mínimo 35%) mesmo com o "Destaque" global baixo
    const a = prefs.outlineMode === "outline" ? 0.2 : Math.max(0.35, fillAlpha(st, { ...prefs, outlineMode: "both" }));
    if (mask) { ctx.globalAlpha = a; ctx.drawImage(mask, 0, 0); ctx.globalAlpha = 1; }
    if (st.polygon.length > 2) {
      ctx.beginPath();
      st.polygon.forEach(([px, py], i) => (i ? ctx.lineTo(px, py) : ctx.moveTo(px, py)));
      ctx.closePath();
      if (!mask) { ctx.fillStyle = st.color + "55"; ctx.fill(); }
      ctx.strokeStyle = st.color;
      ctx.lineWidth = Math.max(1.5, prefs.outlineWidth) * 1.5 / k;
      ctx.setLineDash(isEstimate(st) ? [8 / k, 6 / k] : []);
      ctx.stroke();
      ctx.setLineDash([]);
    }
    ctx.setTransform(1, 0, 0, 1, 0, 0);
  }, [panel, base, mask, image.width, image.height, prefs, st]);

  return <canvas ref={ref} width={THUMB * 2} height={THUMB * 2} aria-hidden="true" />;
}

interface Props {
  panels: SeparatePanel[];
  images: RXImageAnalysis[];
  /** rótulo da incidência (para o lado a lado) */
  viewLabel: (instanceId: string) => string;
  prefs: StructPrefs;
  onPick: (instanceId: string, key: string) => void;
  hoverKey: string | null;
  onHover: (k: string | null) => void;
}

/** Modo "Separar estruturas": um painel por estrutura visível, recortado na bbox (+ margem). */
export default function SeparateGrid({ panels, images, viewLabel, prefs, onPick, hoverKey, onHover }: Props) {
  const multi = new Set(panels.map((p) => p.instanceId)).size > 1;
  const bases = useBaseImages(images);
  return (
    <div className="sep-wrap">
      {panels.length === 0
        ? <p className="hint">Nenhuma estrutura visível para separar. Use “Mostrar tudo” na legenda.</p>
        : (
          <ul className="sep-grid" aria-label="Estruturas separadas">
            {panels.map((p) => {
              const img = images.find((i) => i.instance_id === p.instanceId)!;
              return (
                <li key={`${p.instanceId}:${p.key}`}>
                  <SepButton panel={p} image={img} base={bases[p.instanceId] ?? null} prefs={prefs} multi={multi} viewLabel={viewLabel}
                    hover={hoverKey === p.key} onHover={onHover} onPick={onPick} />
                </li>
              );
            })}
          </ul>
        )}
    </div>
  );
}

function SepButton({ panel, image, base, prefs, multi, viewLabel, hover, onHover, onPick }: {
  panel: SeparatePanel; image: RXImageAnalysis; base: HTMLImageElement | null; prefs: StructPrefs; multi: boolean;
  viewLabel: (id: string) => string; hover: boolean; onHover: (k: string | null) => void;
  onPick: (instanceId: string, key: string) => void;
}) {
  const est = isEstimate(panel.structure);
  return (
    <button type="button" className={`sep-panel${hover ? " hover" : ""}`}
      aria-label={`${panel.label}${multi ? ` (${viewLabel(panel.instanceId)})` : ""}: abrir na vista completa em solo`}
      onClick={() => onPick(panel.instanceId, panel.key)}
      onMouseEnter={() => onHover(panel.key)} onMouseLeave={() => onHover(null)}
      onFocus={() => onHover(panel.key)} onBlur={() => onHover(null)}>
      <Thumb panel={panel} base={base} image={image} prefs={prefs} />
      <span className="sep-caption">
        <span className="swatch" style={{ background: panel.structure.color }} aria-hidden="true" />
        <span className="sep-label">{panel.label}{multi ? ` · ${viewLabel(panel.instanceId)}` : ""}</span>
        {est && <span className="badge low-conf">baixa confiança</span>}
      </span>
    </button>
  );
}
