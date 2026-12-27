import { useEffect, useState } from "react";
import { coachStatus, explainChessCoach, explainCoach, type CoachExplanation, type CoachResult, type GameKind } from "../api";

const CELLS = ["top-left", "top", "top-right", "left", "centre", "right", "bottom-left", "bottom", "bottom-right"];
export const placeName = (game: GameKind, move: number) => (game === "tictactoe" ? CELLS[move] : `column ${move + 1}`);

const TOOL_NAMES: Record<string, string> = {
  legal_moves: "legal moves", winning_moves: "winning moves", threats_after: "threats after a move", gives_away: "columns that give a win away",
  evaluate_moves: "engine evaluation", best_line: "engine line", review_move: "review your last move",
  engine_search: "engine search", last_move_facts: "what the last move did", hanging_pieces: "pieces that can be taken",
  moves_that_give_material: "moves that give material away", move_facts: "what the suggested move does",
};

function args(a: Record<string, unknown>, game: GameKind | "chess") {
  return Object.entries(a).map(([k, v]) => (k === "move" && typeof v === "number" && game !== "chess" ? placeName(game, v) : `${k} = ${String(v)}`)).join(", ");
}

/** The coach's advice for the player to move, with the tool calls and rules behind it on request. */
export function CoachCard({ result, error, busy, moves, humanFirst }: { result: CoachResult | null; error: string; busy: boolean; moves: number[]; humanFirst: boolean }) {
  const [open, setOpen] = useState(false);
  const [ai, setAi] = useState<CoachExplanation | null>(null);
  const [aiState, setAiState] = useState<"off" | "loading" | "done" | "failed">("off");

  useEffect(() => {
    setAi(null); setAiState("off");
    if (!result) return;
    let live = true;
    coachStatus()
      .then((st) => {
        if (!live || !st.enabled) return;
        setAiState("loading");
        const ask = result.game === "chess" ? explainChessCoach(moves) : explainCoach(result.game, moves, humanFirst);
        return ask.then((r) => { if (live) { setAi(r); setAiState("done"); } });
      })
      .catch(() => { if (live) setAiState("failed"); });
    return () => { live = false; };
  }, [result]);
  if (!result && !error && !busy) return null;
  return (
    <section className="card coach reveal" aria-live="polite">
      <h2>Coach</h2>
      {busy && !result && <p className="note flush">Checking the position…</p>}
      {error && <p className="err" role="alert">{error}</p>}
      {result && (
        <>
          {aiState === "loading" && <div className="skeleton ai-wait" aria-label="Writing an explanation" />}
          {ai?.source === "llm" && (
            <div className="ai-say reveal">
              <p>{ai.text}</p>
              <p className="note flush">Written by {ai.model} from the facts below{ai.steps.length ? `, after checking ${ai.steps.length} move${ai.steps.length > 1 ? "s" : ""} with the engine` : ""}. Checked before showing: it may only name moves the engine has looked at.</p>
            </div>
          )}
          {ai?.source === "template" && <p className="note flush ai-off">AI explanation not shown: {ai.problems.length ? "it failed the fact check, so here is the rule-based advice" : ai.note.replace(/^No AI explanation: /, "").replace(/\.$/, "").toLowerCase()}. Details under “How the coach decided”.</p>}
          <ul className="advice">
            {result.advice.map((a, i) => <li key={i} className={`tone-${a.tone}`}><span className="dot" aria-hidden="true" />{a.text}</li>)}
          </ul>
          {result.game !== "chess" && result.line.length > 0 && (
            <p className="note">Engine line: {result.line.map((m, i) => `${i % 2 === 0 ? "you" : "AI"} ${placeName(result.game as GameKind, m)}`).join(" → ")}</p>
          )}
          {result.game === "chess" && (result.line_san?.length ?? 0) > 0 && <p className="note">Engine line: {result.line_san!.join(" ")}</p>}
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
              {ai && ai.source === "llm" && ai.steps.length > 0 && (
                <>
                  <h3>Tools the language model called</h3>
                  <ul className="rules">{ai.steps.map((s, i) => <li key={i}>{s.tool}({Object.values(s.args).map(String).join(", ")}) → {String(s.result.error ?? s.result.label ?? (s.result.line as string[] | undefined)?.join(", ") ?? "")}</li>)}</ul>
                </>
              )}
              {ai && ai.source === "template" && <p className="note">{ai.note}{ai.problems.length ? ` (${ai.problems.join("; ")})` : ""}</p>}
              {aiState === "failed" && <p className="note">The AI explanation could not be loaded; the advice above is the rule-based coach's.</p>}
              <h3>Rules, in order</h3>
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
