export const REASONS: Record<string, string> = {
  win: "It took the winning move.",
  block: "It blocked your winning move.",
  forced_win: "It has found a forced win and is closing it out.",
  lost: "It sees the position is lost with best play, and is playing on.",
  solid: "It chose the strongest move it could find.",
  slip: "It played a weaker move on purpose at this difficulty.",
  centre: "Rule: take the centre when it is free.",
  corner: "Rule: no win or threat to handle, so it took a corner.",
  side: "Rule: nothing better available, so it took a side.",
  learned: "It played the move its training rated highest.",
};
