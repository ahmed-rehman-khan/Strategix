const BASE = (import.meta.env.VITE_API_URL as string | undefined)?.replace(/\/$/, "") ?? "";

export type Level = "beginner" | "easy" | "medium" | "hard" | "master";
export type Algo = "minimax" | "alphabeta";

export interface MoveResult {
  move: number;
  value: number;
  nodes: number;
  time_ms: number;
  scores: Record<string, number>;
  reason: string;
}

export async function tttMove(board: number[], level: Level, algorithm: Algo = "alphabeta"): Promise<MoveResult> {
  const res = await fetch(`${BASE}/games/tictactoe/move`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ board, level, algorithm }),
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}
