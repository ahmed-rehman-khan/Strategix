import type { CSSProperties } from "react";

export const ROWS = 6;
export const COLS = 7;
export type Grid = number[][]; // grid[row][column]; row 0 is the bottom

export function buildGrid(columns: number[]): Grid {
  const grid: Grid = Array.from({ length: ROWS }, () => Array<number>(COLS).fill(0));
  const height = Array<number>(COLS).fill(0);
  columns.forEach((c, i) => { grid[height[c]][c] = i % 2 === 0 ? 1 : 2; height[c]++; });
  return grid;
}

export function findFour(grid: Grid): { mark: number; cells: Set<string> } | null {
  for (let r = 0; r < ROWS; r++) {
    for (let c = 0; c < COLS; c++) {
      const v = grid[r][c];
      if (!v) continue;
      for (const [dr, dc] of [[0, 1], [1, 0], [1, 1], [1, -1]]) {
        const cells = [0, 1, 2, 3].map((k) => [r + dr * k, c + dc * k]);
        if (cells.every(([y, x]) => y >= 0 && y < ROWS && x >= 0 && x < COLS && grid[y][x] === v)) {
          return { mark: v, cells: new Set(cells.map(([y, x]) => `${y},${x}`)) };
        }
      }
    }
  }
  return null;
}

export function C4Board(p: {
  grid: Grid;
  mine: number;
  onColumn?: (c: number) => void;
  disabled?: boolean;
  win?: Set<string>;
  hint?: number | null;
  onBlocked?: () => void; // called for a click while disabled, so the page can say why nothing happened
}) {
  return (
    <div className="c4" role="group" aria-label="Connect Four board">
      {Array.from({ length: COLS }, (_, c) => (
        <button key={c} className={`c4col ${p.hint === c ? "hint" : ""}`} disabled={!p.onColumn || (p.disabled && !p.onBlocked)}
          aria-disabled={p.disabled || undefined} onClick={() => (p.disabled ? p.onBlocked?.() : p.onColumn?.(c))} aria-label={`Column ${c + 1}`}>
          {Array.from({ length: ROWS }, (_, k) => {
            const r = ROWS - 1 - k;
            const v = p.grid[r][c];
            return (
              <span key={r} className="c4cell">
                {v !== 0 && <i className={`disc ${v === p.mine ? "h" : "a"} ${p.win?.has(`${r},${c}`) ? "win" : ""}`} style={{ "--drop": ROWS - r } as CSSProperties} />}
              </span>
            );
          })}
        </button>
      ))}
    </div>
  );
}
