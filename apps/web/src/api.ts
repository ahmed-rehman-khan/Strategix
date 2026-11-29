const BASE = (import.meta.env.VITE_API_URL as string | undefined)?.replace(/\/$/, "") ?? "";

export type Level = "easy" | "medium" | "hard";
export type Agent = "search" | "reflex" | "learner";
export type Version = "v1" | "v2" | "v3";
export type Metric = "win_vs_random" | "loss_vs_perfect";

export interface MoveOptions { agent?: Agent; level?: Level; version?: Version }

export interface MoveResult {
  move: number;
  value: number;
  nodes: number;
  time_ms: number;
  scores: Record<string, number>;
  reason: string;
}

export interface Regression {
  metric: Metric;
  degree: number;
  r2: number;
  loo_rmse: number;
  x: number[];
  y: number[];
  fit: { x: number; y: number }[];
  table: { degree: number; r2: number; loo_rmse: number }[];
  best_degree: number;
}

export interface Compare {
  minimax: { nodes: number; ms: number };
  alphabeta: { nodes: number; ms: number };
  same_value: boolean;
  pruned: number;
}

export interface BenchRow {
  id: string;
  label: string;
  family: string;
  win_vs_random: number;
  draw_vs_random: number;
  loss_vs_random: number;
  loss_vs_perfect: number;
  avg_nodes: number;
  avg_ms: number;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, init);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

const post = (body: unknown): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export const tttMove = (board: number[], opts: MoveOptions = {}) =>
  request<MoveResult>("/games/tictactoe/move", post({ board, ...opts }));
export const fetchRegression = (degree: number, metric: Metric) =>
  request<Regression>(`/games/tictactoe/models/regression?degree=${degree}&metric=${metric}`);
export const compareSearch = (board: number[]) => request<Compare>("/games/tictactoe/compare", post({ board }));
export const fetchBenchmark = () => request<BenchRow[]>("/games/tictactoe/benchmark");
