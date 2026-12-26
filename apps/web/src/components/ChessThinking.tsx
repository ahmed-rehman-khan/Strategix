import { useEffect, useState } from "react";
import { chessCompare, type ChessOpinion, type ChessReply } from "../api";

const MATE = 100_000;

/** A score from the engine's point of view: "+0.35", "-1.20", or "mate in 3" / "gets mated in 2". */
export function score(v: number): string {
  if (Math.abs(v) >= MATE - 1000) {
    const moves = Math.ceil((MATE - Math.abs(v)) / 2);
    return v > 0 ? `mate in ${moves}` : `gets mated in ${moves}`;
  }
  return `${v >= 0 ? "+" : "−"}${(Math.abs(v) / 100).toFixed(2)}`;
}

/** Notation with move numbers, starting at ply `start` (0 = white's first move): "12. Bxf6 Qxf6 13. Nd5". */
export function numbered(sans: string[], start: number): string {
  return sans.map((s, i) => {
    const ply = start + i;
    const n = Math.floor(ply / 2) + 1;
    return ply % 2 === 0 ? `${n}. ${s}` : i === 0 ? `${n}… ${s}` : s;
  }).join(" ");
}

/** "Why the engine chose its move": what the move does on the board, the line it expects, the moves it weighed up,
 *  and (on request) what simpler search algorithms would have played in the same position. */
export function ChessThinking({ info, ply, before, levelName }: { info: ChessReply; ply: number; before: number[]; levelName: string }) {
  const [opinions, setOpinions] = useState<ChessOpinion[] | null>(null);
  const [loading, setLoading] = useState(false);
  const [failed, setFailed] = useState(false);
  useEffect(() => { setOpinions(null); setFailed(false); setLoading(false); }, [info]);

  const compare = () => {
    setLoading(true); setFailed(false);
    chessCompare(before).then((r) => setOpinions(r.opinions)).catch(() => setFailed(true)).finally(() => setLoading(false));
  };
  const mate = Math.abs(info.value) >= MATE - 1000;
  const lead = info.reason === "book" ? `A standard opening move${info.opening ? `: the ${info.opening}` : ""}. It is played from the engine's opening book, without searching.`
    : info.reason === "slip" ? "A deliberate slip: at this level the engine sometimes plays a random move instead of its best one."
      : info.reason === "forced_win" ? `It has found a forced checkmate (${score(info.value)}).`
        : info.reason === "lost" ? "It can see it is getting mated whatever it does, and plays the move that holds out longest."
          : `Chosen after searching ${info.nodes.toLocaleString()} positions, ${info.depth} moves deep, in ${(info.time_ms / 1000).toFixed(1)} s.`;
  const best = info.candidates.length ? Math.max(...info.candidates.map((c) => c.value)) : 0;
  const rows = opinions ? [...opinions.map((o) => ({ name: o.algorithm, san: o.san, nodes: o.nodes, ms: o.time_ms })),
    { name: `This engine (${levelName})`, san: info.san, nodes: info.nodes, ms: info.time_ms }] : [];
  const agree = rows.filter((r) => r.san === info.san).length;

  return (
    <div className="thinking-panel">
      <p className="lead"><b>{info.san}</b>. {lead}</p>
      {info.facts.length > 0 && <ul className="move-facts">{info.facts.map((f) => <li key={f}>{f}</li>)}</ul>}
      {info.line.length > 1 && (
        <p className="note"><span className="tag">Expects</span> {numbered(info.line, ply)}</p>
      )}
      {info.candidates.length > 1 && (
        <>
          <h3>Moves it weighed up <small>score for the engine, in pawns</small></h3>
          <ul className="candidates">
            {info.candidates.map((c) => (
              <li key={c.san} className={c.played ? "played" : ""}>
                <span className="san">{c.san}</span>
                <span className="cbar" aria-hidden="true"><i style={{ width: `${mate ? 100 : Math.max(8, 100 - Math.min(92, (best - c.value) * 0.8))}%` }} /></span>
                <span className="cval" title={c.exact ? undefined : "The search stopped once it proved this move worse, so this is an upper limit"}>{c.exact ? "" : "≤ "}{score(c.value)}</span>
                {c.played && <span className="chip">played</span>}
              </li>
            ))}
          </ul>
          {info.reason === "search" && info.candidates.some((c) => !c.played && c.value > (info.candidates.find((x) => x.played)?.value ?? 0)) && (
            <p className="note flush">It does not always play its top score: at this level it picks among moves that score almost the same, so its games vary.</p>
          )}
        </>
      )}
      {info.reason !== "book" && (
        <div className="compare">
          {!opinions ? (
            <button className="btn" onClick={compare} disabled={loading}>{loading ? "Asking the other algorithms…" : "Compare with other algorithms"}</button>
          ) : (
            <>
              <h3>How other algorithms would play it</h3>
              <div className="scroll">
                <table className="tbl">
                  <thead><tr><th>Algorithm</th><th>Move</th><th>Positions</th><th>Time</th></tr></thead>
                  <tbody>{rows.map((r) => (
                    <tr key={r.name} className={r.name.startsWith("This engine") ? "sel" : ""}>
                      <td className="algo">{r.name}</td><td><b>{r.san}</b></td><td>{r.nodes.toLocaleString()}</td><td>{r.ms < 1000 ? `${Math.round(r.ms)} ms` : `${(r.ms / 1000).toFixed(1)} s`}</td>
                    </tr>
                  ))}</tbody>
                </table>
              </div>
              <p className="note flush">
                {agree === rows.length ? "All of them agree here." : `${agree} of ${rows.length} pick ${info.san}.`} All use the same evaluation; they differ in how far and how
                cleverly they search. The first three stop dead at their depth, so they can misjudge a position in the middle of an exchange; the engine keeps
                following captures until the position is quiet.
              </p>
            </>
          )}
          {failed && <p className="err" role="alert">Could not reach the engine. <button className="link" onClick={compare}>Retry</button></p>}
        </div>
      )}
    </div>
  );
}
