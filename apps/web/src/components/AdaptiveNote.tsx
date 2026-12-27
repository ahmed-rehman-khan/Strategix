import { useCallback, useEffect, useState } from "react";
import { fetchAdaptive, type Adaptive, type ProfileGame } from "../api";

/** The fuzzy controller's setting for the next game. Fetched when Adaptive is chosen and at every new game,
 *  then held fixed for the whole game so the difficulty never shifts mid-game. */
export function useAdaptive(game: ProfileGame | "chess", enabled: boolean) {
  const [a, setA] = useState<Adaptive | null>(null);
  const [failed, setFailed] = useState(false);
  const refresh = useCallback(() => {
    if (!enabled) return;
    setFailed(false);
    fetchAdaptive(game).then(setA).catch(() => setFailed(true));
  }, [game, enabled]);
  useEffect(() => { refresh(); }, [refresh]);
  return { adaptive: a, failed, refresh, challenge: a?.challenge };
}

export function AdaptiveNote({ a, failed }: { a: Adaptive | null; failed: boolean }) {
  if (failed) return <p className="note">Could not read your profile, so the AI plays at a middle strength (challenge 50).</p>;
  if (!a) return <p className="note">Reading your recent games…</p>;
  const d = a.settings.depth;
  return (
    <p className="note">
      Challenge <b>{a.challenge.toFixed(0)}</b>/100: looks {d === null ? "to the end of the game" : `${d} move${d === 1 ? "" : "s"} ahead`} and
      slips {Math.round(a.settings.epsilon * 100)}% of the time. {a.note} A fuzzy-logic controller sets this; <a href="#/profile">see how</a>.
    </p>
  );
}
