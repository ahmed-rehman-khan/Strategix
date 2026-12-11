import { eloGap, wilson } from "./stats";

export interface GameRec { index: number; a_first: boolean; score: number; plies: number; moves: number[]; opening: number }
export interface Split { n: number; wins: number; draws: number; losses: number; share: number }

const sum = (xs: number[]) => xs.reduce((a, b) => a + b, 0);
const mean = (xs: number[]) => (xs.length ? sum(xs) / xs.length : 0);

/** Exact two-sided binomial test of k successes in n trials against a fair coin. */
export function binomialP(k: number, n: number): number {
  if (n === 0) return 1;
  const f = [0];
  for (let i = 1; i <= n; i++) f.push(f[i - 1] + Math.log(i));
  const lp = (x: number) => f[n] - f[x] - f[n - x] + n * Math.log(0.5);
  const observed = lp(k);
  let p = 0;
  for (let x = 0; x <= n; x++) { const v = lp(x); if (v <= observed + 1e-9) p += Math.exp(v); }
  return Math.min(1, p);
}

export function percentile(xs: number[], q: number) {
  if (!xs.length) return 0;
  const s = [...xs].sort((a, b) => a - b);
  const i = (s.length - 1) * q, lo = Math.floor(i), hi = Math.ceil(i);
  return s[lo] + (s[hi] - s[lo]) * (i - lo);
}

export const effort = (ms: number[], nodes: number[]) => ({
  moves: ms.length, meanMs: mean(ms), p50: percentile(ms, 0.5), p95: percentile(ms, 0.95), maxMs: ms.reduce((a, b) => Math.max(a, b), 0),
  meanNodes: mean(nodes), p95Nodes: percentile(nodes, 0.95), totalMs: sum(ms), totalNodes: sum(nodes),
});

const split = (gs: GameRec[]): Split => {
  const wins = gs.filter((g) => g.score === 1).length, draws = gs.filter((g) => g.score === 0.5).length;
  return { n: gs.length, wins, draws, losses: gs.length - wins - draws, share: gs.length ? (wins + draws / 2) / gs.length : 0 };
};

/** Everything worth knowing about a match, from player A's side. */
export function analyse(games: GameRec[]) {
  const n = games.length, all = split(games);
  const points = all.wins + all.draws / 2;
  const [lo, hi] = wilson(points, n);
  const decisive = all.wins + all.losses;
  const gap = Math.abs(all.share - 0.5);
  const meanPlies = (gs: GameRec[]) => mean(gs.map((g) => g.plies));
  const width = Math.max(0, ...games.map((g) => g.plies)) > 12 ? 4 : 1;
  const bins = new Map<number, { from: number; a: number; d: number; b: number }>();
  for (const g of games) {
    const from = Math.floor(g.plies / width) * width;
    const bin = bins.get(from) ?? { from, a: 0, d: 0, b: 0 };
    if (g.score === 1) bin.a++; else if (g.score === 0) bin.b++; else bin.d++;
    bins.set(from, bin);
  }
  let runA = 0, runB = 0, bestA = 0, bestB = 0, running = 0;
  const share: number[] = [], low: number[] = [], high: number[] = [];
  games.forEach((g, i) => {
    runA = g.score === 1 ? runA + 1 : 0; runB = g.score === 0 ? runB + 1 : 0;
    bestA = Math.max(bestA, runA); bestB = Math.max(bestB, runB);
    running += g.score;
    const [l, h] = wilson(running, i + 1);
    share.push(running / (i + 1)); low.push(l); high.push(h);
  });
  return {
    ...all, points, lo, hi, decisive, draws: all.draws, drawRate: n ? all.draws / n : 0,
    elo: eloGap(all.share), eloLo: eloGap(lo), eloHi: eloGap(hi),
    p: binomialP(all.wins, decisive), needed: gap > 0 ? Math.ceil((1.96 * 0.5 / gap) ** 2) : Infinity,
    asFirst: split(games.filter((g) => g.a_first)), asSecond: split(games.filter((g) => !g.a_first)),
    firstMover: n ? mean(games.map((g) => (g.a_first ? g.score : 1 - g.score))) : 0.5,
    plies: { mean: meanPlies(games), a: meanPlies(games.filter((g) => g.score === 1)), b: meanPlies(games.filter((g) => g.score === 0)), draw: meanPlies(games.filter((g) => g.score === 0.5)), width },
    bins: [...bins.values()].sort((x, y) => x.from - y.from),
    streaks: { a: bestA, b: bestB },
    running: { share, low, high },
  };
}
