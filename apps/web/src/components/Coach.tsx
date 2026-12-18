import { useState } from "react";
import type { CoachResult, GameKind } from "../api";

const CELLS = ["top-left", "top", "top-right", "left", "centre", "right", "bottom-left", "bottom", "bottom-right"];
export const placeName = (game: GameKind, move: number) => (game === "tictactoe" ? CELLS[move] : `column ${move + 1}`);

const TOOL_NAMES: Record<string, string> = {
  legal_moves: "legal moves", winning_moves: "winning moves", threats_after: "threats after a move", gives_away: "columns that give a win away",
  evaluate_moves: "engine evaluation", best_line: "engine line", review_move: "review your last move",
};

function args(a: Record<string, unknown>, game: GameKind) {
  return Object.entries(a).map(([k, v]) => (k === "move" && typeof v === "number" ? placeName(game, v) : `${k} = ${String(v)}`)).join(", ");
}

/** The coach's advice for the player to move, with the tool calls and rules behind it on request. */
export function CoachCard({ result, error, busy }: { result: CoachResult | null; error: string; busy: boolean }) {
  const [open, setOpen] = useState(false);
  if (!result && !error && !busy) return null;
  return (
    <section className="card coach reveal" aria-live="polite">
      <h2>Coach</h2>
      {busy && !result && <p className="note flush">Checking the position…</p>}
      {error && <p className="err" role="alert">{error}</p>}
      {result && (
        <>
          <ul className="advice">
            {result.advice.map((a, i) => <li key={i} className={`tone-${a.tone}`}><span className="dot" aria-hidden="true" />{a.text}</li>)}
          </ul>
          {result.line.length > 0 && (
            <p className="note">Engine line: {result.line.map((m, i) => `${i % 2 === 0 ? "you" : "AI"} ${placeName(result.game, m)}`).join(" → ")}</p>
          )}
          <p className="note">{result.outcome.text}</p>
          <button className="link coach-more" onClick={() => setOpen((o) => !o)} aria-expanded={open}>
            {open ? "Hide how the coach decided" : "How the coach decided"}
          </button>
          {open && (
            <div className="reveal">
              <p className="note">It called {result.steps.length} tools in {Math.round(result.ms)} ms, then checked its rules in order. Every sentence above is filled in from these results.</p>
              <div className="scroll">
                <table className="tbl dense static">
                  <thead><tr><th>Tool</th><th>Input</th><th>Result</th><th>ms</th></tr></thead>
                  <tbody>{result.steps.map((s, i) => (
                    <tr key={i}><td>{TOOL_NAMES[s.tool] ?? s.tool}</td><td>{args(s.args, result.game) || "position"}</td><td>{s.result.replace(/the (\w[\w-]*) square/g, "$1")}</td><td>{s.ms}</td></tr>
                  ))}</tbody>
                </table>
              </div>
              <ol className="rules">
                {result.rules.map((r) => <li key={r.id} className={r.fired ? "fired" : ""}>{r.label}{r.fired ? " · fired" : ""}</li>)}
              </ol>
            </div>
          )}
        </>
      )}
    </section>
  );
}
