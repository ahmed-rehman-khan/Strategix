import { useEffect, useRef, useState, type CSSProperties, type ReactNode, type RefObject } from "react";
import { useSettings } from "../settings";

/** The home page's scroll-told introduction, drawn on a canvas. One swarm of 160 game pieces is rebuilt by the
 *  scroll position into what the AI does: a search tree that grows, a minimax pass that colours it (showing the
 *  branches alpha-beta really skips), a scatter of game results that a logistic curve fits, a Connect Four
 *  position it explains, and finally the three boards. Every number shown is computed here, not typed in.
 *  Only scrolling and the pointer move it; with reduced motion it is drawn once, finished. */

const clamp = (x: number) => Math.max(0, Math.min(1, x));
const seg = (p: number, a: number, b: number) => clamp((p - a) / (b - a));
const ease = (t: number) => (t < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2);
const lerp = (a: number, b: number, t: number) => a + (b - a) * t;
const STAGES = 6;
const N = 160;

type RGB = [number, number, number];
type Shape = 0 | 1 | 2 | 3; // dot, cross, ring, square
interface Pt { x: number; y: number; r: number; c: RGB; a: number; s: Shape; z: number }
interface Box { x: number; y: number; w: number; h: number }
interface Palette { accent: RGB; ai: RGB; human: RGB; draw: RGB; muted: RGB; line: RGB; text: RGB; sqL: RGB; sqD: RGB; mono: string }

function rng(seed: number) {
  return () => {
    seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function parse(v: string, fb: RGB): RGB {
  const s = v.trim();
  let m = /^#([0-9a-f]{6})$/i.exec(s);
  if (m) return [parseInt(m[1].slice(0, 2), 16), parseInt(m[1].slice(2, 4), 16), parseInt(m[1].slice(4, 6), 16)];
  m = /^#([0-9a-f]{3})$/i.exec(s);
  if (m) return [...m[1]].map((h) => parseInt(h + h, 16)) as RGB;
  const r = /rgba?\(([\d.]+)[ ,]+([\d.]+)[ ,]+([\d.]+)/.exec(s);
  return r ? [+r[1], +r[2], +r[3]] : fb;
}

function palette(): Palette {
  const css = getComputedStyle(document.documentElement);
  const g = (n: string, fb: RGB) => parse(css.getPropertyValue(n), fb);
  return {
    accent: g("--accent", [214, 167, 76]), ai: g("--c-ai", [54, 173, 124]), human: g("--c-human", [217, 122, 82]),
    draw: g("--c-draw", [107, 102, 91]), muted: g("--muted", [150, 140, 120]), line: g("--line-strong", [80, 74, 64]),
    text: g("--text", [236, 228, 212]), sqL: g("--sq-l", [179, 165, 135]), sqD: g("--sq-d", [111, 98, 80]),
    mono: css.getPropertyValue("--mono").trim() || "monospace",
  };
}

// ---------------- the data behind each picture (computed once) ----------------

/** A 4-4-4 game tree with seeded leaf scores, searched by real alpha-beta (max at the root). */
const TREE = (() => {
  const r = rng(11);
  const nodes: { parent: number; depth: number; kids: number[] }[] = [{ parent: -1, depth: 0, kids: [] }];
  for (let i = 0; i < nodes.length && nodes[i].depth < 3; i++) {
    for (let k = 0; k < 4; k++) {
      nodes.push({ parent: i, depth: nodes[i].depth + 1, kids: [] });
      nodes[i].kids.push(nodes.length - 1);
    }
  }
  const leaf = nodes.map((n) => (n.depth === 3 ? Math.round(r() * 18 - 8) : 0));
  const value: (number | null)[] = nodes.map(() => null);
  const ab = (i: number, a: number, b: number, max: boolean): number => {
    const n = nodes[i];
    if (!n.kids.length) return (value[i] = leaf[i]);
    let best = max ? -Infinity : Infinity;
    for (const k of n.kids) {
      const v = ab(k, a, b, !max);
      if (max) { best = Math.max(best, v); a = Math.max(a, v); } else { best = Math.min(best, v); b = Math.min(b, v); }
      if (a >= b) break;
    }
    return (value[i] = best);
  };
  ab(0, -Infinity, Infinity, true);
  const path = [0];
  for (;;) {
    const last = path[path.length - 1];
    const next = nodes[last].kids.find((k) => value[k] === value[last]);
    if (next === undefined) break;
    path.push(next);
  }
  const cut = nodes.map((n, i) => value[i] === null && n.parent >= 0 && value[n.parent] !== null); // roots of skipped subtrees
  return { nodes, value, path, cut, visited: value.filter((v) => v !== null).length };
})();

/** Game results against material advantage, drawn from a true curve; the fit below is real gradient descent. */
const GAMES = (() => {
  const r = rng(5);
  return Array.from({ length: N }, () => {
    const x = Math.max(-6, Math.min(6, (r() + r() + r() - 1.5) * 4.2));
    const p = 1 / (1 + Math.exp(-0.7 * x));
    const u = r();
    const y = u < 0.12 ? 0.5 : u < 0.12 + 0.88 * p ? 1 : 0;
    return { x, y, j: (r() - 0.5) * 0.09 };
  });
})();
const lossAt = (k: number) => GAMES.reduce((s, g) => {
  const p = Math.min(1 - 1e-6, Math.max(1e-6, 1 / (1 + Math.exp(-k * g.x))));
  return s - (g.y * Math.log(p) + (1 - g.y) * Math.log(1 - p));
}, 0) / GAMES.length;
const FIT = (() => {
  let k = 0;
  for (let i = 0; i < 300; i++) k -= 0.05 * GAMES.reduce((s, g) => s + (1 / (1 + Math.exp(-k * g.x)) - g.y) * g.x, 0) / GAMES.length;
  return k;
})();

// Connect Four, AI to move: you (H) have three along the bottom; column 6 is the only way to stop the fourth.
const C4: Record<string, "H" | "A"> = { "0,1": "A", "0,2": "H", "0,3": "H", "0,4": "H", "1,2": "A", "1,3": "H", "1,4": "A" };
const DROP = 42; // the particle that becomes the AI's disc
const COACH = "You had three in a row along the bottom. Column 6 was the only square that stops the fourth, so the AI played there.";

const plotBox = (f: Box): Box => ({ x: f.x + f.w * 0.1, y: f.y + f.h * 0.12, w: f.w * 0.84, h: f.h * 0.6 });
const c4Geom = (f: Box) => {
  const cell = Math.min(f.w / 7.8, f.h / 10);
  return { cell, bx: f.x + f.w / 2 - 3.5 * cell, by: f.y + f.h * 0.38 + 3 * cell };
};
const threeGeom = (f: Box) => ({ bw: Math.min(f.w * 0.29, f.h * 0.46), cy: f.y + f.h * 0.4, xs: [0.18, 0.5, 0.82].map((q) => f.x + f.w * q) });

// ---------------- layouts: where each particle sits in each stage ----------------

function layouts(view: Box, f: Box, caps: Box | null, c: Palette): Pt[][] {
  const r = rng(3);
  const u = Math.min(f.w, f.h);
  const dust = (i: number, a = 0.1): Pt => ({ x: f.x + r() * f.w, y: f.y + r() * f.h, r: 1.2, c: c.muted, a, s: 0, z: 0.3 + (i % 5) * 0.1 });

  // 0: a field of pieces from all three games, at different depths
  const intro: Pt[] = Array.from({ length: N }, (_, i) => {
    const z = 0.15 + r() * 0.85;
    const x = view.x + r() * view.w, y = view.y + r() * view.h;
    const behindText = caps && x > caps.x - 24 && x < caps.x + caps.w + 24 && y > caps.y - 24 && y < caps.y + caps.h + 24;
    const pick = r();
    const col = pick < 0.18 ? c.accent : pick < 0.36 ? c.ai : pick < 0.54 ? c.human : c.muted;
    return { x, y, r: 1.4 + z * z * 5.5, c: col, a: (0.15 + 0.6 * z) * (behindText ? 0.22 : 1), s: (i % 4) as Shape, z };
  });

  // 1: the search tree (neutral); 2: the same tree after minimax
  const leaves = TREE.nodes.map((n, i) => (n.depth === 3 ? i : -1)).filter((i) => i >= 0);
  const tx: number[] = [];
  leaves.forEach((i, j) => (tx[i] = f.x + f.w * (0.03 + 0.94 * (j / (leaves.length - 1)))));
  for (let i = TREE.nodes.length - 1; i >= 0; i--) {
    const k = TREE.nodes[i].kids;
    if (k.length) tx[i] = k.reduce((s, q) => s + tx[q], 0) / k.length;
  }
  const levels = [0.1, 0.36, 0.6, 0.84];
  const radius = [0.02, 0.014, 0.0095, 0.006];
  const tree: Pt[] = Array.from({ length: N }, (_, i) => {
    const n = TREE.nodes[i];
    if (!n) return dust(i);
    return { x: tx[i], y: f.y + f.h * levels[n.depth], r: Math.max(1.8, radius[n.depth] * u), c: i === 0 ? c.accent : c.text, a: 0.85, s: 0, z: 0.4 };
  });
  const tone = (v: number): RGB => (v > 0 ? c.ai : v < 0 ? c.human : c.draw);
  const judged: Pt[] = tree.map((p, i) => {
    if (!TREE.nodes[i]) return p;
    const v = TREE.value[i];
    if (v === null) return { ...p, a: 0.16, r: p.r * 0.7, c: c.muted };
    return { ...p, c: TREE.path.includes(i) ? c.accent : tone(v), a: 1 };
  });

  // 3: results against material advantage
  const plot = plotBox(f);
  const scatter: Pt[] = GAMES.map((g) => ({
    x: plot.x + ((g.x + 6) / 12) * plot.w, y: plot.y + (1 - (g.y === 0.5 ? 0.5 : g.y === 1 ? 0.95 : 0.05) - g.j) * plot.h,
    r: Math.max(2, 0.0085 * u), c: g.y === 1 ? c.ai : g.y === 0 ? c.human : c.draw, a: 0.85, s: 0, z: 0.4,
  }));

  // 4: a Connect Four board
  const { cell, bx, by } = c4Geom(f);
  const slot = (col: number, row: number) => ({ x: bx + (col + 0.5) * cell, y: by - (row + 0.5) * cell });
  const board: Pt[] = Array.from({ length: N }, (_, i) => {
    if (i < 42) {
      const col = i % 7, row = Math.floor(i / 7), who = C4[`${row},${col}`];
      const at = slot(col, row);
      return who ? { ...at, r: cell * 0.38, c: who === "H" ? c.human : c.ai, a: 1, s: 0, z: 0.4 } : { ...at, r: cell * 0.36, c: c.line, a: 0.9, s: 2, z: 0.4 };
    }
    if (i === DROP) return { ...slot(5, 0), r: cell * 0.38, c: c.ai, a: 1, s: 0, z: 0.4 };
    return dust(i, 0.07);
  });

  // 5: the three games
  const { bw, cy, xs } = threeGeom(f);
  const ttt = ["X", "", "O", "", "X", "", "O", "", ""];
  const three: Pt[] = Array.from({ length: N }, (_, i) => {
    if (i < 9) {
      const cc = bw / 3, x = xs[0] - bw / 2 + (i % 3 + 0.5) * cc, y = cy - bw / 2 + (Math.floor(i / 3) + 0.5) * cc;
      const m = ttt[i];
      return { x, y, r: m ? cc * 0.28 : cc * 0.42, c: m === "X" ? c.human : m === "O" ? c.ai : c.line, a: m ? 1 : 0.35, s: m === "X" ? 1 : m === "O" ? 2 : 3, z: 0.4 };
    }
    if (i < 51) {
      const k = i - 9, cc = bw / 7, col = k % 7, row = Math.floor(k / 7);
      const filled = (row === 0 && col > 1 && col < 6) || (row === 1 && (col === 3 || col === 4)) || (row === 2 && col === 3);
      return { x: xs[1] - bw / 2 + (col + 0.5) * cc, y: cy + bw * 0.43 - (row + 0.5) * cc, r: cc * 0.38, c: filled ? ((col + row) % 2 ? c.ai : c.human) : c.line, a: filled ? 1 : 0.8, s: filled ? 0 : 2, z: 0.4 };
    }
    if (i < 115) {
      const k = i - 51, cc = bw / 8, col = k % 8, row = Math.floor(k / 8);
      return { x: xs[2] - bw / 2 + (col + 0.5) * cc, y: cy - bw / 2 + (row + 0.5) * cc, r: cc / 2, c: (col + row) % 2 ? c.sqD : c.sqL, a: 1, s: 3, z: 0.4 };
    }
    return dust(i, 0.06);
  });

  return [intro, tree, judged, scatter, board, three];
}

/** When particle i moves during stage s (0..1 within the stage): its start and its length. */
function timing(s: number, i: number): [number, number] {
  if (s === 1) { const n = TREE.nodes[i]; return n ? [n.depth * 0.17, 0.24] : [0.05 * (i % 6), 0.3]; }
  if (s === 2) {
    const n = TREE.nodes[i];
    if (!n) return [0, 0.1];
    if (TREE.value[i] === null) return [0.12, 0.2];
    return [[0.62, 0.48, 0.32, 0.06][n.depth], 0.16];
  }
  return [((i * 37) % N) / N * 0.22, 0.36];
}

// ---------------- drawing ----------------

const rgba = (c: RGB, a: number) => `rgba(${Math.round(c[0])},${Math.round(c[1])},${Math.round(c[2])},${a})`;
const mix = (a: RGB, b: RGB, t: number) => a.map((v, k) => lerp(v, b[k], t)) as RGB;

function shape(ctx: CanvasRenderingContext2D, p: Pt) {
  if (p.a <= 0.005 || p.r <= 0.2) return;
  const col = rgba(p.c, p.a);
  ctx.fillStyle = col; ctx.strokeStyle = col;
  if (p.s === 0) { ctx.beginPath(); ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2); ctx.fill(); }
  else if (p.s === 2) { ctx.lineWidth = Math.max(1, p.r * 0.26); ctx.beginPath(); ctx.arc(p.x, p.y, p.r * 0.86, 0, Math.PI * 2); ctx.stroke(); }
  else if (p.s === 1) {
    ctx.lineWidth = Math.max(1.2, p.r * 0.34); ctx.lineCap = "round"; ctx.beginPath();
    ctx.moveTo(p.x - p.r, p.y - p.r); ctx.lineTo(p.x + p.r, p.y + p.r); ctx.moveTo(p.x + p.r, p.y - p.r); ctx.lineTo(p.x - p.r, p.y + p.r); ctx.stroke();
  } else { const h = p.r * 0.92; ctx.beginPath(); ctx.roundRect(p.x - h, p.y - h, h * 2, h * 2, Math.min(3, h * 0.3)); ctx.fill(); }
}

interface Frame { p: number; mx: number; my: number; time: number; still: boolean }

function draw(ctx: CanvasRenderingContext2D, L: Pt[][], f: Box, c: Palette, fr: Frame): void {
  const { p, mx, my, time, still } = fr;
  const raw = Math.min(STAGES - 1e-6, p * STAGES);
  const s = Math.floor(raw), local = raw - s;
  const g4 = c4Geom(f);
  const pts: Pt[] = [];
  for (let i = 0; i < N; i++) {
    const to = L[s][i];
    let q: Pt = to;
    if (s > 0) {
      const from = L[s - 1][i];
      if (s === 4 && i === DROP) { // gathers above column 6, then drops in
        const above = { x: to.x, y: g4.by - 6.75 * g4.cell };
        const t1 = ease(seg(local, 0, 0.4)), t2 = seg(local, 0.5, 0.7);
        q = { ...to, x: lerp(from.x, above.x, t1), y: t2 > 0 ? lerp(above.y, to.y, t2 * t2) : lerp(from.y, above.y, t1),
          r: lerp(from.r, to.r, t1), c: mix(from.c, to.c, t1), a: lerp(from.a, to.a, t1), s: t1 > 0.5 ? to.s : from.s };
      } else {
        const [st, len] = timing(s, i);
        const t = ease(seg(local, st, st + len));
        const dx = to.x - from.x, dy = to.y - from.y;
        const bend = Math.sin(Math.PI * t) * (((i * 53) % 17) / 17 - 0.5) * 0.35;
        q = {
          x: lerp(from.x, to.x, t) - dy * bend, y: lerp(from.y, to.y, t) + dx * bend, r: lerp(from.r, to.r, t),
          c: mix(from.c, to.c, t), a: lerp(from.a, to.a, t), s: t > 0.5 ? to.s : from.s, z: lerp(from.z, to.z, t),
        };
      }
    }
    if (!still) {
      const drift = s === 0 ? 1 - local * 0.6 : 0;
      q = { ...q, x: q.x + mx * q.z * 18 + Math.sin(time * 0.00025 + i * 1.7) * 7 * q.z * drift, y: q.y + my * q.z * 12 + Math.cos(time * 0.0002 + i) * 5 * q.z * drift };
    }
    pts.push(q);
  }

  ctx.font = `500 12px ${c.mono}`;
  const label = (text: string, x: number, y: number, a: number, col = c.muted, align: CanvasTextAlign = "left") => {
    if (a <= 0.01) return;
    ctx.fillStyle = rgba(col, a); ctx.textAlign = align; ctx.fillText(text, x, y);
  };

  // tree edges, under the nodes; the best line turns brass once found
  const treeA = s === 1 || s === 2 ? 1 : s === 3 ? 1 - seg(local, 0, 0.22) : 0;
  if (treeA > 0) {
    const lit = s === 2 ? seg(local, 0.74, 0.9) : s === 3 ? 1 : 0;
    const pruned = s === 2 ? seg(local, 0.12, 0.32) : s === 3 ? 1 : 0;
    TREE.nodes.forEach((n, i) => {
      if (n.parent < 0) return;
      const a = pts[i], b = pts[n.parent];
      const grown = s === 1 ? seg(local, timing(1, i)[0], timing(1, i)[0] + 0.24) : 1;
      if (grown <= 0) return;
      const onPath = TREE.path.includes(i) && lit > 0;
      const fade = TREE.value[i] === null ? 1 - 0.75 * pruned : 1;
      ctx.strokeStyle = onPath ? rgba(c.accent, (0.3 + 0.7 * lit) * treeA) : rgba(c.line, 0.75 * treeA * fade);
      ctx.lineWidth = onPath ? 1 + 2 * lit : 1;
      ctx.beginPath(); ctx.moveTo(b.x, b.y); ctx.lineTo(lerp(b.x, a.x, grown), lerp(b.y, a.y, grown)); ctx.stroke();
      if (TREE.cut[i] && pruned > 0) { // a short brass slash where alpha-beta stopped looking
        const cx = (a.x + b.x) / 2, cy = (a.y + b.y) / 2;
        ctx.strokeStyle = rgba(c.accent, pruned * treeA); ctx.lineWidth = 2;
        ctx.beginPath(); ctx.moveTo(cx - 5, cy + 4); ctx.lineTo(cx + 5, cy - 4); ctx.stroke();
      }
    });
  }

  // scatter axes and the fitted curve
  const plot = plotBox(f);
  const axA = s === 3 ? seg(local, 0.2, 0.45) : s === 4 ? 1 - seg(local, 0, 0.2) : 0;
  const k = s === 3 ? FIT * ease(seg(local, 0.45, 0.92)) : FIT;
  if (axA > 0) {
    ctx.strokeStyle = rgba(c.line, axA); ctx.lineWidth = 1;
    ctx.beginPath(); ctx.moveTo(plot.x, plot.y + plot.h); ctx.lineTo(plot.x + plot.w, plot.y + plot.h);
    ctx.moveTo(plot.x + plot.w / 2, plot.y); ctx.lineTo(plot.x + plot.w / 2, plot.y + plot.h); ctx.stroke();
    label("won", plot.x - 8, plot.y + plot.h * 0.05 + 4, axA, c.muted, "right");
    label("lost", plot.x - 8, plot.y + plot.h * 0.95 + 4, axA, c.muted, "right");
    label("← behind on material", plot.x, plot.y + plot.h + 22, axA);
    label("ahead →", plot.x + plot.w, plot.y + plot.h + 22, axA, c.muted, "right");
    ctx.strokeStyle = rgba(c.accent, axA); ctx.lineWidth = 3; ctx.lineJoin = "round"; ctx.beginPath();
    for (let j = 0; j <= 60; j++) {
      const y = 1 / (1 + Math.exp(-k * (-6 + (j / 60) * 12)));
      const px = plot.x + (j / 60) * plot.w, py = plot.y + (1 - (0.05 + 0.9 * y)) * plot.h;
      if (j) ctx.lineTo(px, py); else ctx.moveTo(px, py);
    }
    ctx.stroke();
  }

  // Connect Four frame and the column the AI plays
  const { cell, bx, by } = g4;
  const boardA = s === 4 ? seg(local, 0.15, 0.4) : s === 5 ? 1 - seg(local, 0, 0.2) : 0;
  if (boardA > 0) {
    ctx.fillStyle = rgba(c.line, 0.22 * boardA);
    ctx.beginPath(); ctx.roundRect(bx - cell * 0.15, by - 6.15 * cell, 7.3 * cell, 6.3 * cell, cell * 0.3); ctx.fill();
    const hl = s === 4 ? seg(local, 0.42, 0.5) : 0;
    if (hl > 0) { ctx.fillStyle = rgba(c.accent, 0.16 * hl); ctx.beginPath(); ctx.roundRect(bx + 5 * cell, by - 6.15 * cell, cell, 6.3 * cell, cell * 0.3); ctx.fill(); }
    label("column 6", bx + 5.5 * cell, by - 6.15 * cell - 10, hl * boardA * seg(local, 0.7, 0.8), c.accent, "center");
  }

  // the pieces themselves (the best line glows)
  for (let i = 0; i < N; i++) {
    const q = pts[i];
    if ((s === 2 || s === 3) && TREE.path.includes(i)) {
      const g = s === 2 ? seg(local, 0.74, 0.9) : 1 - seg(local, 0, 0.25);
      if (g > 0) { ctx.fillStyle = rgba(c.accent, 0.18 * g); ctx.beginPath(); ctx.arc(q.x, q.y, q.r * 2.6, 0, Math.PI * 2); ctx.fill(); }
    }
    shape(ctx, q);
  }

  // what each stage measured
  const tx = f.x, ty = f.y - 4;
  if (s === 1) {
    const shown = TREE.nodes.filter((_, i) => seg(local, timing(1, i)[0], timing(1, i)[0] + 0.24) > 0.5).length;
    label(`${shown} positions in the tree`, tx, ty, seg(local, 0, 0.1));
  }
  if (s === 2) {
    label(`alpha-beta checked ${TREE.visited} of ${TREE.nodes.length}`, tx, ty, seg(local, 0.12, 0.3));
    TREE.nodes[0].kids.forEach((i) => {
      const v = TREE.value[i];
      if (v !== null) label(v > 0 ? `+${v}` : `${v}`, pts[i].x, pts[i].y - pts[i].r - 8, seg(local, 0.5, 0.62), TREE.path.includes(i) ? c.accent : c.muted, "center");
    });
  }
  if (s === 3 && axA > 0) label(`weight ${k.toFixed(2)} · log loss ${lossAt(k).toFixed(3)}`, tx, ty, axA, c.accent);
  if (s === 5) {
    const { bw, cy, xs } = threeGeom(f);
    ["Tic-Tac-Toe", "Connect Four", "Chess"].forEach((n, j) => label(n, xs[j], cy + bw / 2 + 26, seg(local, 0.35, 0.6), c.text, "center"));
  }
}

/** Keeps a canvas painted from a progress source; repaints only when something changed, except the opening drift. */
function useScene(canvas: RefObject<HTMLCanvasElement | null>, stage: RefObject<HTMLElement | null>, capsEl: RefObject<HTMLElement | null>,
  progress: () => number, still: boolean, themeKey: string) {
  useEffect(() => {
    const cv = canvas.current, st = stage.current, ctx = cv?.getContext("2d");
    if (!cv || !st || !ctx) return;
    let c = palette();
    let L: Pt[][] = [], f: Box = { x: 0, y: 0, w: 1, h: 1 }, w = 0, h = 0, raf = 0, visible = true, lastP = -1, lastDraw = 0;
    const mouse = { x: 0, y: 0, tx: 0, ty: 0 };
    const resize = () => {
      const r = cv.getBoundingClientRect(), sr = st.getBoundingClientRect();
      w = r.width; h = r.height;
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      f = { x: sr.left - r.left, y: sr.top - r.top + 20, w: sr.width, h: sr.height - 20 };
      const cr = capsEl.current?.getBoundingClientRect();
      const caps = cr ? { x: cr.left - r.left, y: cr.top - r.top, w: cr.width, h: cr.height } : null;
      L = layouts({ x: 0, y: 0, w, h }, f, caps, c);
    };
    const paint = (now: number) => {
      const p = progress();
      ctx.clearRect(0, 0, w, h);
      draw(ctx, L, f, c, { p, mx: mouse.x, my: mouse.y, time: now, still });
      lastP = p;
    };
    const loop = (now: number) => {
      raf = requestAnimationFrame(loop);
      if (!visible || now - lastDraw < 30) return;
      mouse.x += (mouse.tx - mouse.x) * 0.08; mouse.y += (mouse.ty - mouse.y) * 0.08;
      const p = progress();
      const moving = Math.abs(mouse.tx - mouse.x) + Math.abs(mouse.ty - mouse.y) > 0.002;
      if (p === lastP && !moving && p >= 1 / STAGES) return;
      lastDraw = now;
      paint(now);
    };
    const onMove = (e: PointerEvent) => {
      mouse.tx = (e.clientX / window.innerWidth - 0.5) * 2; mouse.ty = (e.clientY / window.innerHeight - 0.5) * 2;
    };
    const ro = new ResizeObserver(() => { resize(); paint(performance.now()); });
    ro.observe(cv);
    const io = new IntersectionObserver(([e]) => (visible = e.isIntersecting));
    io.observe(cv);
    // the theme's colours are applied by a parent effect that runs after this one, so read them a frame later
    const first = requestAnimationFrame(() => { c = palette(); resize(); paint(performance.now()); if (!still) raf = requestAnimationFrame(loop); });
    if (!still) window.addEventListener("pointermove", onMove, { passive: true });
    return () => { cancelAnimationFrame(first); cancelAnimationFrame(raf); ro.disconnect(); io.disconnect(); window.removeEventListener("pointermove", onMove); };
  }, [canvas, stage, capsEl, progress, still, themeKey]);
}

const CAPTIONS: { kicker: string; title: string; body: ReactNode }[] = [
  { kicker: "Strategix", title: "Play against minds you can inspect.", body: "Tic-Tac-Toe, Connect Four and chess against search and learning algorithms you can play, watch and question. Scroll to see how they think." },
  { kicker: "1 · Search", title: "It looks ahead.", body: "From the current position it tries each move, then each reply, then each answer to that, and builds a tree of possible futures." },
  { kicker: "2 · Judgement", title: "It weighs every line.", body: "Scores flow up from the leaves. It assumes you play your best reply, so a move is only as good as its worst case. Alpha-beta pruning skips branches that cannot change the answer." },
  { kicker: "3 · Learning", title: "It learns from experience.", body: "Each dot is a game: how far ahead on material, and who won. A logistic model fits the curve through them, the same way Rookie learns what chess pieces are worth from a file you upload." },
  { kicker: "4 · Explanation", title: "It tells you why.", body: "Every move comes with its reason in plain words, and every claim is checked against the engine before you see it." },
  { kicker: "Your move", title: "Now play it.", body: "Three games, five kinds of opponent, and every decision open to inspection." },
];
const STILL_AT = 2.95 / STAGES; // reduced motion: the judged tree, finished

export function Story({ onSkip, actions }: { onSkip: () => void; actions: ReactNode }) {
  const { s } = useSettings();
  const still = s.motion === "reduced";
  const runway = useRef<HTMLElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const stage = useRef<HTMLDivElement>(null);
  const caps = useRef<HTMLDivElement>(null);
  const pRef = useRef(still ? STILL_AT : 0);
  const [p, setP] = useState(0);
  const [progress] = useState(() => () => pRef.current);
  useScene(canvas, stage, caps, progress, still, `${s.theme}${s.contrast}${still}`);

  useEffect(() => {
    if (still) { pRef.current = STILL_AT; return; }
    let raf = 0;
    const read = () => {
      raf = 0;
      const el = runway.current;
      if (!el) return;
      const r = el.getBoundingClientRect();
      const total = r.height - window.innerHeight;
      pRef.current = total > 0 ? clamp(-r.top / total) : 0;
      setP(pRef.current);
    };
    const on = () => { if (!raf) raf = requestAnimationFrame(read); };
    read();
    window.addEventListener("scroll", on, { passive: true });
    window.addEventListener("resize", on);
    return () => { window.removeEventListener("scroll", on); window.removeEventListener("resize", on); cancelAnimationFrame(raf); };
  }, [still]);

  if (still) {
    return (
      <section className="story still" aria-label="How Strategix thinks">
        <div className="story-still-grid">
          <div>{CAPTIONS.map((c, i) => (
            <div className="story-cap static" key={c.title}>
              <p className="kicker">{c.kicker}</p>{i === 0 ? <h1>{c.title}</h1> : <h2>{c.title}</h2>}<p className="lede">{c.body}</p>
              {i === CAPTIONS.length - 1 && <div className="row">{actions}</div>}
            </div>
          ))}</div>
          <div className="story-still-scene">
            <canvas ref={canvas} className="story-canvas" aria-hidden="true" />
            <div ref={stage} className="story-stage" />
          </div>
        </div>
      </section>
    );
  }

  const raw = Math.min(STAGES - 1e-6, p * STAGES);
  const stageNo = Math.floor(raw), local = raw - stageNo;
  const typed = stageNo === 4 ? Math.round(COACH.length * seg(local, 0.55, 0.92)) : 0;
  const coachA = stageNo === 4 ? seg(local, 0.5, 0.6) : 0;
  return (
    <section ref={runway} className="story" aria-label="How Strategix thinks">
      <div className="story-sticky">
        <canvas ref={canvas} className="story-canvas" aria-hidden="true" />
        <div ref={caps} className="story-caps">
          {CAPTIONS.map((c, i) => {
            const a = i / STAGES, b = (i + 1) / STAGES, w = b - a;
            const vis = i === 0 ? 1 - seg(p, b - w * 0.3, b) : i === STAGES - 1 ? seg(p, a, a + w * 0.4) : seg(p, a, a + w * 0.3) * (1 - seg(p, b - w * 0.3, b));
            return (
              <div key={c.title} className="story-cap" style={{ opacity: vis, transform: `translateY(${(1 - vis) * 16}px)`, visibility: vis < 0.02 ? "hidden" : "visible", pointerEvents: vis > 0.5 ? "auto" : "none" } as CSSProperties}
                aria-hidden={stageNo !== i}>
                <p className="kicker">{c.kicker}</p>{i === 0 ? <h1>{c.title}</h1> : <h2>{c.title}</h2>}<p className="lede">{c.body}</p>
                {i === 0 && <p className="story-hint">Scroll<span /></p>}
                {i === STAGES - 1 && <div className="row">{actions}</div>}
              </div>
            );
          })}
          <div className="story-dots" aria-hidden="true">{CAPTIONS.map((c, i) => <i key={c.title} className={i === stageNo ? "on" : ""} />)}</div>
        </div>
        <div ref={stage} className="story-stage" aria-hidden="true">
          <div className="story-card coach" style={{ opacity: coachA, transform: `translateY(${(1 - coachA) * 12}px)`, visibility: coachA < 0.02 ? "hidden" : "visible" }}>
            <b>Why the AI played column 6</b>
            <p>{COACH.slice(0, typed)}<span className="caret" /></p>
          </div>
        </div>
        <button className="story-skip link" onClick={onSkip} style={{ opacity: 1 - seg(p, 0.9, 0.98) }}>Skip intro</button>
      </div>
    </section>
  );
}
