// Lets the Inspector open a specific game (and move) in the History replay.
let target: { id: string; ply?: number } | null = null;

export const setReplayTarget = (t: { id: string; ply?: number }) => { target = t; };
export const takeReplayTarget = () => {
  const t = target;
  target = null;
  return t;
};
