// Lets other pages open a specific game (and move) in the History replay, optionally starting the analysis.
export interface ReplayTarget { id: string; ply?: number; analyse?: boolean }
let target: ReplayTarget | null = null;

export const setReplayTarget = (t: ReplayTarget) => { target = t; };
export const takeReplayTarget = () => {
  const t = target;
  target = null;
  return t;
};
