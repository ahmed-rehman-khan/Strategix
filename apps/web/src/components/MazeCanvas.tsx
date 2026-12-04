import { useEffect, useRef } from "react";
import type { Cell } from "../api";
import { useSettings } from "../settings";

interface Props {
  grid: number[][];
  start: Cell;
  goal: Cell;
  label: string;
  expanded?: Cell[];
  shown?: number;
  path?: Cell[] | null;
  dots?: Cell[];
  heat?: number[][];
}

export function MazeCanvas(p: Props) {
  const ref = useRef<HTMLCanvasElement>(null);
  const { s } = useSettings();

  useEffect(() => {
    const cv = ref.current;
    if (!cv) return;
    const n = p.grid.length;
    const px = Math.min(cv.clientWidth || 360, 520);
    const dpr = window.devicePixelRatio || 1;
    cv.width = px * dpr;
    cv.height = px * dpr;
    const ctx = cv.getContext("2d");
    if (!ctx) return;
    ctx.scale(dpr, dpr);
    const css = getComputedStyle(document.documentElement);
    const col = (v: string) => css.getPropertyValue(v).trim();
    const size = px / n;
    const rect = (r: number, c: number, inset = 0) => ctx.fillRect(c * size + inset, r * size + inset, size - 2 * inset, size - 2 * inset);
    const centre = ([r, c]: Cell): [number, number] => [c * size + size / 2, r * size + size / 2];
    const peak = p.heat ? Math.max(1, ...p.heat.flat()) : 1;

    ctx.fillStyle = col("--maze-wall");
    ctx.fillRect(0, 0, px, px);
    p.grid.forEach((row, r) => row.forEach((v, c) => {
      if (!v) return;
      ctx.globalAlpha = 1;
      ctx.fillStyle = v > 1 ? col("--maze-mud") : col("--maze-floor");
      rect(r, c);
      if (v > 1) {  // mud is hatched as well as coloured, so it never depends on colour alone
        ctx.strokeStyle = col("--maze-mud-line");
        ctx.lineWidth = Math.max(1, size * 0.1);
        ctx.beginPath();
        ctx.moveTo(c * size + size * 0.2, r * size + size * 0.8);
        ctx.lineTo(c * size + size * 0.8, r * size + size * 0.2);
        ctx.stroke();
      }
      if (p.heat) {
        const k = p.heat[r][c];
        if (k === 0) { ctx.globalAlpha = 0.6; ctx.fillStyle = col("--maze-wall"); rect(r, c); }
        else { ctx.globalAlpha = 0.2 + 0.6 * (k / peak); ctx.fillStyle = col("--accent"); rect(r, c); }
      }
    }));
    ctx.globalAlpha = 0.55;
    ctx.fillStyle = col("--accent");
    (p.expanded ?? []).slice(0, p.shown ?? 0).forEach(([r, c]) => rect(r, c, size * 0.06));
    ctx.globalAlpha = 1;
    if (p.path && p.path.length > 1) {
      ctx.lineCap = ctx.lineJoin = "round";
      ctx.beginPath();
      p.path.forEach((cell, i) => (i ? ctx.lineTo(...centre(cell)) : ctx.moveTo(...centre(cell))));
      ctx.strokeStyle = col("--maze-wall");
      ctx.globalAlpha = 0.55;
      ctx.lineWidth = Math.max(3, size * 0.52);
      ctx.stroke();
      ctx.globalAlpha = 1;
      ctx.strokeStyle = col("--human");
      ctx.lineWidth = Math.max(2, size * 0.3);
      ctx.stroke();
    }
    (p.dots ?? []).forEach((cell) => {
      const [x, y] = centre(cell);
      ctx.fillStyle = col("--human");
      ctx.strokeStyle = col("--maze-wall");
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      ctx.arc(x, y, size * 0.22, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
    });
    [[p.start, col("--accent")], [p.goal, col("--warn")]].forEach(([cell, color]) => {
      const [x, y] = centre(cell as Cell);
      ctx.fillStyle = color as string;
      ctx.strokeStyle = col("--maze-floor");
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.arc(x, y, size * 0.4, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
    });
  }, [p.grid, p.start, p.goal, p.expanded, p.shown, p.path, p.dots, p.heat, s.theme]);

  return <canvas ref={ref} className="mz" role="img" aria-label={p.label} />;
}
