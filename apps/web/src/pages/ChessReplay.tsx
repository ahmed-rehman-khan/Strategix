import { useEffect, useRef, useState, type CSSProperties } from "react";
import { chessReplay, fetchChessReview, type ChessFrame, type ChessLabel, type ChessReview, type GameDetail } from "../api";
import { ChessBoard } from "../components/ChessBoard";
import { numbered } from "../components/ChessThinking";
import { GameReportCard } from "../components/GameReportCard";
import { useCountUp } from "../components/useCountUp";

const RESULT = { win: "Win", loss: "Loss", draw: "Draw" };
export const CHESS_LABEL: Record<ChessLabel, string> = {
  book: "Book", best: "Best", good: "Good", inaccuracy: "Inaccuracy", mistake: "Mistake", blunder: "Blunder", forced: "Forced",
};
const ORDER: ChessLabel[] = ["book", "best", "good", "inaccuracy", "mistake", "blunder", "forced"];
const tone = (l: ChessLabel) => (l === "best" || l === "good" ? "var(--good)" : l === "inaccuracy" ? "var(--warn)" : l === "book" || l === "forced" ? "var(--muted)" : "var(--bad)");
const POLL_MS = 1500;

function Accuracy({ value }: { value: number }) {
  const v = useCountUp(value);
  return <p className="why">{v.toFixed(1)}% accuracy</p>;
}

/** History's chess replay: the board after every move, and the engine's review once it is ready (it runs in the
 *  background after the game is saved, so this polls until it is done). */
export default function ChessReplay({ g, step, setStep, onBack, opponent }: {
  g: GameDetail; step: number; setStep: (n: number) => void; onBack: () => void; opponent: string;
}) {
  const [frames, setFrames] = useState<ChessFrame[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [review, setReview] = useState<ChessReview | null>(null);
  const [pending, setPending] = useState<{ done: number; total: number } | null>(null);
  const [reviewFailed, setReviewFailed] = useState(false);
  const shown = useRef(step);
  const forward = step === shown.current + 1; // only a single step forward slides; jumps change at once
  useEffect(() => { shown.current = step; }, [step]);
  useEffect(() => { chessReplay(g.moves.map((m) => m.cell)).then(setFrames).catch(() => setFailed(true)); }, [g]);
  useEffect(() => {
    let stop = false, timer = 0;
    const poll = () => fetchChessReview(g.id).then((r) => {
      if (stop) return;
      if ("status" in r) { setPending({ done: r.done, total: r.total }); timer = window.setTimeout(poll, POLL_MS); }
      else { setReview(r); setPending(null); }
    }).catch(() => { if (!stop) setReviewFailed(true); });
    setReview(null); setReviewFailed(false); void poll();
    return () => { stop = true; window.clearTimeout(timer); };
  }, [g]);

  const n = g.moves.length;
  const f = frames?.[step];
  const cur = step > 0 ? g.moves[step - 1] : null;
  const mv = review && step > 0 ? review.moves[step - 1] : null;
  const showBest = mv && mv.best_san && mv.label !== "best" && mv.label !== "book" && mv.label !== "forced" && mv.best !== mv.cell;
  const hint = showBest && mv ? { from: Math.floor(mv.best / 64) % 64, to: mv.best % 64 } : null;
  const pairs = Array.from({ length: Math.ceil(n / 2) }, (_, i) => [i * 2 + 1, i * 2 + 2]);
  const who = (by: string) => (by === "human" ? "You" : opponent);

  return (
    <>
      <div className="between"><h1>Replay</h1><button className="btn" onClick={onBack}>Back to history</button></div>
      <p className="sub">{g.label} · {RESULT[g.result]} · {new Date(g.created_at).toLocaleString()}</p>
      <div className="play c4play chess-play">
        <div className="stage">
          {f ? <ChessBoard board={f.board} mine={g.human_mark === 1 ? 1 : -1} last={f.from === null ? null : { from: f.from, to: f.to }}
            check={f.check} turn={(step % 2) as 0 | 1} animate={forward} />
            : <div className="chess skeleton" aria-busy="true" />}
          {failed && <p className="err">Could not rebuild this game.</p>}
          {f && hint && review && (
            <BestOnBoard frames={frames!} step={step} hint={hint} mine={g.human_mark === 1 ? 1 : -1} />
          )}
        </div>
        <div className="side-cards">
          <section className="card">
            <h2>Move {step} of {n}{f?.san ? ` · ${f.san}` : ""}</h2>
            <input className="range" type="range" min={0} max={n} value={step} onChange={(e) => setStep(Number(e.target.value))} aria-label="Move" />
            <div className="row">
              <button className="btn" onClick={() => setStep(Math.max(0, step - 1))} disabled={step === 0}>Previous</button>
              <button className="btn" onClick={() => setStep(Math.min(n, step + 1))} disabled={step === n}>Next</button>
            </div>
            {!cur ? <p className="note">The starting position.</p> : mv ? (
              <div className="move-verdict reveal" key={step}>
                <p><span className={`chip ${mv.label}`}>{CHESS_LABEL[mv.label]}</span> {who(mv.by)} played <b>{mv.san}</b>
                  {showBest ? <>. Better was <b>{mv.best_san}</b>{mv.best_line.length > 1 ? <>, expecting {numbered(mv.best_line, step - 1)}</> : null}.</> : "."}
                </p>
                {mv.facts.length > 0 && <ul className="move-facts">{mv.facts.map((x) => <li key={x}>{x}</li>)}</ul>}
                <p className="note flush">Your chance of winning: {Math.round(mv.p_before * 100)}% with the best move, {Math.round(mv.p_after * 100)}% after the move played.</p>
              </div>
            ) : <p className="note">{cur.by === "human" ? "Your move." : `${opponent}'s move.`}</p>}
          </section>
          <section className="card">
            <h2>Moves</h2>
            <ol className="san-list">{pairs.map(([w, b]) => (
              <li key={w}>
                {[w, b].map((k) => k <= n ? (
                  <button key={k} className={`link ${step === k ? "on" : ""}`} onClick={() => setStep(k)}>
                    {review && <i className="dot-l" style={{ background: tone(review.moves[k - 1].label) }} aria-hidden="true" />}{frames?.[k]?.san}
                  </button>
                ) : <span key={k} />)}
              </li>
            ))}</ol>
          </section>
        </div>
      </div>
      {review ? <>
        <ReviewCards review={review} label={g.label} step={step} onStep={setStep} opponent={opponent} />
        {g.agent !== "online" && <GameReportCard gameId={g.id} stored={review.report} index={2} />}
      </>
        : reviewFailed ? <p className="err" role="alert" style={{ marginTop: 18 }}>Could not load the engine's review.</p>
          : (
            <section className="card review-wait" aria-live="polite" style={{ marginTop: 18 }}>
              <h2>Engine review</h2>
              <p className="note">The engine is reviewing every move{pending && pending.total > 0 ? `: position ${Math.min(pending.done + 1, pending.total)} of ${pending.total}` : ""}. This takes a few seconds per move and runs once.</p>
              <div className="meter" aria-hidden="true"><i style={{ width: `${pending && pending.total ? (100 * pending.done) / pending.total : 4}%` }} /></div>
            </section>
          )}
    </>
  );
}

/** A note under the board pointing out the better move (its squares are named, as the board shows the move played). */
function BestOnBoard({ frames, step, hint, mine }: { frames: ChessFrame[]; step: number; hint: { from: number; to: number }; mine: 1 | -1 }) {
  const before = frames[step - 1];
  return (
    <div className="best-board reveal" key={step}>
      <p className="note flush">Before the move, with the better move marked:</p>
      <ChessBoard board={before.board} mine={mine} hint={hint} />
    </div>
  );
}

function ReviewCards({ review, label, step, onStep, opponent }: { review: ChessReview; label: string; step: number; onStep: (s: number) => void; opponent: string }) {
  const n = review.moves.length;
  const W = 520, H = 190, L = 34, R = 10, T = 10, B = 22, CAP = 6;
  const sx = (i: number) => L + (i / Math.max(1, n)) * (W - L - R);
  const sy = (v: number) => T + (1 - (Math.max(-CAP, Math.min(CAP, v)) + CAP) / (2 * CAP)) * (H - T - B);
  const pts = [review.start_eval_white, ...review.moves.map((m) => m.eval_white)];
  return (
    <div className="stack" style={{ marginTop: 18 }}>
      <div className="play review-row">
        {(["human", "ai"] as const).map((side, i) => (
          <section className="card reveal" key={side} style={{ "--i": i } as CSSProperties}>
            <h2>{side === "human" ? "You" : label}</h2>
            <Accuracy value={review.summary[side].accuracy} />
            <div className="chips">
              {ORDER.filter((l) => review.summary[side].counts[l] > 0).map((l) => <span key={l} className={`chip ${l}`}>{CHESS_LABEL[l]}<em>{review.summary[side].counts[l]}</em></span>)}
            </div>
          </section>
        ))}
      </div>
      <section className="card reveal" style={{ "--i": 2 } as CSSProperties}>
        <h2>Advantage over the game</h2>
        <svg className="chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="The engine's evaluation after each move: above the middle line white is better">
          {[CAP, 0, -CAP].map((v) => <g key={v}><line className="grid" x1={L} x2={W - R} y1={sy(v)} y2={sy(v)} /><text className="ax" x={L - 6} y={sy(v) + 4} textAnchor="end">{v > 0 ? `+${v}` : v}</text></g>)}
          <path className="ln a draw-in" pathLength={1} d={pts.map((v, i) => `${i ? "L" : "M"}${sx(i)} ${sy(v)}`).join(" ")} />
          {review.moves.map((m, i) => (
            <circle key={m.ply} cx={sx(i + 1)} cy={sy(m.eval_white)} r={m.ply + 1 === step ? 6 : m.label === "book" || m.label === "forced" ? 2.5 : 3.5}
              fill={tone(m.label)} stroke={m.ply + 1 === step ? "var(--text)" : "none"} strokeWidth="2" className="pt2" onClick={() => onStep(m.ply + 1)}>
              <title>{`${Math.floor(m.ply / 2) + 1}${m.ply % 2 ? "…" : "."} ${m.san}: ${CHESS_LABEL[m.label]}`}</title>
            </circle>
          ))}
        </svg>
        <p className="legend">{([["var(--good)", "Best or good"], ["var(--warn)", "Inaccuracy"], ["var(--bad)", "Mistake or blunder"], ["var(--muted)", "Book or forced"]] as const).map(([c, t]) => (
          <span key={t} className="nowrap"><i className="k" style={{ background: c }} />{t} </span>
        ))}· click a dot to jump</p>
        <p className="note">The engine's score in pawns after each move (above the line, white is better; capped at ±{CAP}). Each position was searched for {review.depth ? `up to ${review.depth} moves deep` : "a fixed time"}.</p>
      </section>
      <section className="card reveal" style={{ "--i": 3 } as CSSProperties}>
        <h2>Critical moments</h2>
        {review.critical.length === 0 ? <p className="note">No move gave away much. A clean game.</p> : (
          <ul className="findings">
            {review.critical.map((ply) => {
              const m = review.moves[ply];
              return (
                <li key={ply}>
                  <button className="link" onClick={() => onStep(ply + 1)}>{Math.floor(ply / 2) + 1}{ply % 2 ? "…" : "."} {m.san}</button>{" "}
                  {CHESS_LABEL[m.label].toLowerCase()} by {m.by === "human" ? "you" : opponent}: {m.best_san ? <>{m.best_san} was better. </> : null}
                  Your chances went from {Math.round(m.p_before * 100)}% to {Math.round(m.p_after * 100)}%.
                </li>
              );
            })}
          </ul>
        )}
      </section>
    </div>
  );
}
