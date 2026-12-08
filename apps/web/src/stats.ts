/** Elo difference implied by a score share (win = 1, draw = 0.5). */
export const eloGap = (share: number) => {
  const s = Math.min(Math.max(share, 0.01), 0.99);
  return 400 * Math.log10(s / (1 - s));
};

/** 95% Wilson interval for a score share. */
export function wilson(points: number, n: number): [number, number] {
  if (!n) return [0, 1];
  const z = 1.96, p = points / n;
  const centre = (p + (z * z) / (2 * n)) / (1 + (z * z) / n);
  const half = (z * Math.sqrt((p * (1 - p)) / n + (z * z) / (4 * n * n))) / (1 + (z * z) / n);
  return [Math.max(0, centre - half), Math.min(1, centre + half)];
}
