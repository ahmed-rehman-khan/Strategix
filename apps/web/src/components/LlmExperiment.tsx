import { useEffect, useState } from "react";
import { fetchLlmExperiment, type ArenaGame, type LlmExperiment as Data, type LlmRow } from "../api";

const pct = (x: number) => `${Math.round(x * 100)}%`;
const CONDITION = { board: "board only", "board+legal": "board + legal moves" };

function Row({ r, engine }: { r: LlmRow; engine?: boolean }) {
  return (
    <tr>
      <td>{engine ? r.player : `LLM · ${CONDITION[r.condition ?? "board"]}`}</td>
      <td>{r.opponent}</td>
      <td>{r.wins}–{r.draws}–{r.losses}</td>
      <td>{r.accuracy === null ? "–" : `${r.accuracy}%`}</td>
      <td>{r.mistake + r.blunder}</td>
      <td>{engine ? "0% (by design)" : `${pct(r.first_try_illegal_rate)} of ${r.moves}`}</td>
      <td>{engine ? "0" : r.forfeits}</td>
    </tr>
  );
}

/** The offline experiment that shows why no language model chooses moves in Strategix. */
export function LlmExperiment({ game }: { game: ArenaGame }) {
  const [data, setData] = useState<Data | null>(null);
  const [failed, setFailed] = useState(false);
  const [open, setOpen] = useState(false);
  useEffect(() => { fetchLlmExperiment().then(setData).catch(() => setFailed(true)); }, []);
  const rows = (data?.rows ?? []).filter((r) => r.game === game);
  const base = (data?.baseline ?? []).filter((r) => r.game === game);
  const examples = (data?.examples ?? []).filter((e) => e.game === game);
  return (
    <section className="card reveal">
      <h2>Experiment: a language model as a player</h2>
      <p className="note flush">Everywhere else on Strategix the engines choose the moves and a language model only explains. Here a model plays instead: it sees the board as text and must name a move. Every reply is checked against the rules; an illegal one is sent back with the reason, and after {data?.max_tries ?? 3} failures the move is forfeited to a random legal move.</p>
      {failed && <p className="err">Could not load the experiment.</p>}
      {data && !data.created_at && <p className="note">Not run yet. It runs offline on the server, so it does not use the site's AI quota while you browse.</p>}
      {data?.created_at && (
        <>
          <p className="note">Run on {new Date(data.created_at).toLocaleString()} with {data.models?.map((m) => m.model).join(", then ")} · {data.calls} model calls in {data.minutes} min{data.stopped_early ? ` · stopped early: ${data.stopped_early}` : ""}.</p>
          {rows.length === 0 ? <p className="note">No games of this kind in the latest run.</p> : (
            <div className="scroll">
              <table className="tbl dense static">
                <thead><tr><th>Player</th><th>Opponent</th><th>W–D–L</th><th>Accuracy</th><th>Mistakes</th><th>Illegal first replies</th><th>Forfeits</th></tr></thead>
                <tbody>
                  {rows.map((r, i) => <Row key={i} r={r} />)}
                  {base.map((r, i) => <Row key={`b${i}`} r={r} engine />)}
                </tbody>
              </table>
            </div>
          )}
          <p className="note">Accuracy and mistakes are the post-game review's verdict on the player's moves. "Illegal first replies" counts moves where the model's first answer broke the rules or named no move. The engine rows are the baseline: an engine picks from the legal moves, so it cannot play an illegal one.</p>
          {examples.length > 0 && (
            <>
              <button className="link coach-more" onClick={() => setOpen((o) => !o)} aria-expanded={open}>{open ? "Hide rejected replies" : "Rejected replies"}</button>
              {open && (
                <div className="reveal stack">
                  {examples.map((e, i) => (
                    <div key={i} className="ai-say flush">
                      <pre className="board-text">{e.board.split("\n(")[0]}</pre>
                      <p className="note flush">{CONDITION[e.condition as keyof typeof CONDITION]} · rejected: {e.why}</p>
                      <p className="note flush">{e.cut || e.reply.trim().length > 160 ? "…" : ""}{e.reply.trim().slice(-160)}</p>
                    </div>
                  ))}
                </div>
              )}
            </>
          )}
        </>
      )}
    </section>
  );
}
