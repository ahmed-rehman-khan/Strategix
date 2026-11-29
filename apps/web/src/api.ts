const BASE = (import.meta.env.VITE_API_URL as string | undefined)?.replace(/\/$/, "") ?? "";

export type Level = "beginner" | "easy" | "medium" | "hard" | "master";
export type Agent = "search" | "reflex" | "learner";
export type Version = "v1" | "v2" | "v3";

export interface MoveOptions { agent?: Agent; level?: Level; version?: Version }

export interface MoveResult {
  move: number;
  value: number;
  nodes: number;
  time_ms: number;
  scores: Record<string, number>;
  reason: string;
}

export interface ModelsInfo {
  versions: { id: string; episodes: number; win_vs_random: number; draw_vs_random: number; loss_vs_random: number; loss_vs_perfect: number }[];
  curve: { episodes: number; win_vs_random: number; loss_vs_perfect: number }[];
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, init);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export const tttMove = (board: number[], opts: MoveOptions = {}) =>
  request<MoveResult>("/games/tictactoe/move", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ board, ...opts }),
  });

export const fetchModels = () => request<ModelsInfo>("/games/tictactoe/models");
