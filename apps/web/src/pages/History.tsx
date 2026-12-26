import { ChessBoard } from "../components/ChessBoard";
import { useEffect, useRef, useState, type CSSProperties } from "react";
import { chessReplay, fetchGame, fetchHistory, fetchReview, fetchStats, type ChessFrame, type GameDetail, type GameSummary, type MoveReview, type Review, type Stats } from "../api";
import { buildGrid, C4Board } from "../components/C4Board";
import { placeName } from "../components/Coach";
import { GameReportCard } from "../components/GameReportCard";
import { Grid } from "../components/Grid";
import { Mark } from "../components/Mark";
import { REASONS } from "../reasons";
import { useCountUp } from "../components/useCountUp";
import { takeReplayTarget, type ReplayTarget } from "../replayTarget";
import { useSettings } from "../settings";
import { usePlayer } from "../session";

const RESULT = { win: "Win", loss: "Loss", draw: "Draw" };

const LABEL: Record<string, string> = { best: "Best", good: "Good", inaccuracy: "Inaccuracy", mistake: "Mistake", blunder: "Blunder", forced: "Forced" };
const ORDER = ["best", "good", "inaccuracy", "mistake", "blunder", "forced"];
const tone = (l: string) => (l === "best" || l === "good" ? "var(--good)" : l === "inaccuracy" ? "var(--warn)" : l === "forced" ? "var(--muted)" : "var(--bad)");
const word = (p: number) => (p >= 0.9 ? "winning" : p >= 0.65 ? "better" : p >= 0.35 ? "level" : p >= 0.1 ? "worse" : "lost");
const mover = (m: MoveReview) => (m.by === "human" ? [m.p_before, m.p_after] : [1 - m.p_before, 1 - m.p_after]);

/** Who the other side was: "The AI", or the opponent's name for an online game (label "Online · name"). */
const opponent = (g: { agent: string; label: string }) => (g.agent === "online" ? g.label.replace(/^Online · /, "") : "The AI");

function Accuracy({ value }: { value: number }) {
  const v = useCountUp(value);
  return <p className="why">{v.toFixed(1)}% accuracy</p>;
}

function ReviewSkeleton({ game }: { game: string }) {
  return (
    <div className="stack" aria-busy="true" aria-label="Analysing the game">
      <div className={`play review-row ${game === "connect4" ? "c4play" : ""}`}>
        <div className="card skeleton" style={{ height: 112 }} /><div className="card skeleton" style={{ height: 112 }} />
      </div>
      <div className="card skeleton" style={{ height: 250 }} />
    </div>
  );
}

function ReviewPanel({ review, g, step, onStep }: { review: Review; g: GameDetail; step: number; onStep: (s: number) => void }) {
  const n = review.moves.length;
  const W = 520, H = 190, L = 44, R = 10, T = 10, B = 24;
  const sx = (i: number) => L + (i / n) * (W - L - R);
  const sy = (p: number) => T + (1 - p) * (H - T - B);
  const pts = [review.moves[0].p_before, ...review.moves.map((m) => m.p_after)];
  const where = (c: number) => placeName(g.game as "tictactoe" | "connect4", c);
  return (
    <div className="stack">
      <div className={`play review-row ${g.game === "connect4" ? "c4play" : ""}`}>
        {(["human", "ai"] as const).map((side, i) => (
          <section className="card reveal" key={side} style={{ "--i": i } as CSSProperties}>
            <h2>{side === "human" ? "You" : g.label}</h2>
            <Accuracy value={review.summary[side].accuracy} />
            <div className="chips">
              {ORDER.filter((l) => review.summary[side].counts[l] > 0).map((l) => <span key={l} className={`chip ${l}`}>{LABEL[l]}<em>{review.summary[side].counts[l]}</em></span>)}
            </div>
          </section>
        ))}
      </div>
      {g.agent !== "online" && <GameReportCard gameId={g.id} stored={review.report} index={2} />}
      <section className="card reveal" style={{ "--i": 3 } as CSSProperties}>
        <h2>Your chances over the game</h2>
        <svg className="chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Your chance of winning after each move, with best play from both sides">
          {[0, 0.5, 1].map((p) => <g key={p}><line className="grid" x1={L} x2={W - R} y1={sy(p)} y2={sy(p)} /><text className="ax" x={L - 6} y={sy(p) + 4} textAnchor="end">{Math.round(p * 100)}%</text></g>)}
          <path className="ln a draw-in" pathLength={1} d={pts.map((p, i) => `${i ? "L" : "M"}${sx(i)} ${sy(p)}`).join(" ")} />
          {review.moves.map((m, i) => (
            <circle key={m.ply} cx={sx(i + 1)} cy={sy(m.p_after)} r={m.ply + 1 === step ? 6.5 : 4} fill={tone(m.label)} stroke={m.ply + 1 === step ? "var(--text)" : "none"} strokeWidth="2" className="pt2 pop" style={{ animationDelay: `${0.35 + i * 0.05}s` }} onClick={() => onStep(m.ply + 1)}>
              <title>{`Move ${m.ply + 1}: ${LABEL[m.label]}`}</title>
            </circle>
          ))}
        </svg>
        <p className="legend"><i className="k" style={{ background: "var(--good)" }} />Best or good <i className="k" style={{ background: "var(--warn)" }} />Inaccuracy <i className="k" style={{ background: "var(--bad)" }} />Mistake or blunder · click a dot to jump to that move</p>
        <p className="note">Each point is your chance of winning with best play from both sides after that move{review.depth ? `, judged by an engine searching ${review.depth} moves ahead` : ", computed exactly"}.</p>
      </section>
      <section className="card reveal" style={{ "--i": 4 } as CSSProperties}>
        <h2>Critical moments</h2>
        {review.critical.length === 0 ? <p className="note">No move gave away much. A clean game.</p> : (
          <ul className="findings">
            {review.critical.map((ply) => {
              const m = review.moves[ply];
              const [b, a] = mover(m);
              return <li key={ply}><button className="link" onClick={() => onStep(ply + 1)}>Move {ply + 1}</button> {m.by === "human" ? "You" : opponent(g)} played {where(m.cell)} instead of {where(m.best)}, dropping from {word(b)} to {word(a)}.</li>;
            })}
          </ul>
        )}
        <div className="scroll">
          <table className="tbl dense">
            <thead><tr><th>Move</th><th>By</th><th>Played</th><th>Rating</th><th>Winning chances</th><th>Better move</th></tr></thead>
            <tbody>
              {review.moves.map((m) => {
                const [b, a] = mover(m);
                return (
                  <tr key={m.ply} className={m.ply + 1 === step ? "sel" : ""} onClick={() => onStep(m.ply + 1)}>
                    <td>{m.ply + 1}</td><td>{m.by === "human" ? "You" : g.agent === "online" ? opponent(g) : "AI"}</td><td>{where(m.cell)}</td>
                    <td><span className={`chip ${m.label}`}>{LABEL[m.label]}</span></td>
                    <td>{Math.round(b * 100)}% → {Math.round(a * 100)}%</td><td>{m.best === m.cell || m.label === "forced" ? "" : where(m.best)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}

const GAME_NAME = { tictactoe: "Tic-Tac-Toe", connect4: "Connect Four", chess: "Chess" } as const;

function ChessReplay({ g, step, setStep, onBack }: { g: GameDetail; step: number; setStep: (n: number) => void; onBack: () => void }) {
  const [frames, setFrames] = useState<ChessFrame[] | null>(null);
  const [failed, setFailed] = useState(false);
  const shown = useRef(step);
  const forward = step === shown.current + 1; // only a single step forward slides; jumps change at once
  useEffect(() => { shown.current = step; }, [step]);
  useEffect(() => { chessReplay(g.moves.map((m) => m.cell)).then(setFrames).catch(() => setFailed(true)); }, [g]);
  const n = g.moves.length;
  const f = frames?.[step];
  const cur = step > 0 ? g.moves[step - 1] : null;
  const pairs = frames ? Array.from({ length: Math.ceil(n / 2) }, (_, i) => [i * 2 + 1, i * 2 + 2]) : [];
  return (
    <>
      <div className="between"><h1>Replay</h1><button className="btn" onClick={onBack}>Back to history</button></div>
      <p className="sub">{g.label} · {RESULT[g.result]} · {new Date(g.created_at).toLocaleString()}</p>
      <div className="play c4play chess-play">
        <div className="stage">
          {f ? <ChessBoard board={f.board} mine={g.human_mark === 1 ? 1 : -1} last={f.from === null ? null : { from: f.from, to: f.to }} check={f.check} turn={(step % 2) as 0 | 1} animate={forward} />
            : <div className="chess skeleton" aria-busy="true" />}
          {failed && <p className="err">Could not rebuild this game.</p>}
        </div>
        <div className="side-cards">
          <section className="card">
            <h2>Move {step} of {n}{f?.san ? ` · ${f.san}` : ""}</h2>
            <input className="range" type="range" min={0} max={n} value={step} onChange={(e) => setStep(Number(e.target.value))} aria-label="Move" />
            <div className="row">
              <button className="btn" onClick={() => setStep(Math.max(0, step - 1))} disabled={step === 0}>Previous</button>
              <button className="btn" onClick={() => setStep(Math.min(n, step + 1))} disabled={step === n}>Next</button>
            </div>
            <p className="note">{!cur ? "The starting position." : cur.by === "human" ? "Your move." : `${opponent(g)}'s move${cur.nodes ? `, after searching ${cur.nodes.toLocaleString()} positions` : ""}.`} The move-by-move chess review is coming in the next update.</p>
          </section>
          <section className="card">
            <h2>Moves</h2>
            <ol className="san-list">{pairs.map(([w, b]) => (
              <li key={w}>
                <button className={`link ${step === w ? "on" : ""}`} onClick={() => setStep(w)}>{frames?.[w]?.san}</button>
                {b <= n ? <button className={`link ${step === b ? "on" : ""}`} onClick={() => setStep(b)}>{frames?.[b]?.san}</button> : <span />}
              </li>
            ))}</ol>
          </section>
        </div>
      </div>
    </>
  );
}

function Replay({ id, ply, auto, onBack }: { id: string; ply?: number; auto?: boolean; onBack: () => void }) {
  const [g, setG] = useState<GameDetail | null>(null);
  const [step, setStep] = useState(0);
  const [review, setReview] = useState<Review | null>(null);
  const [reviewing, setReviewing] = useState<"idle" | "loading" | "error">("idle");
  const panel = useRef<HTMLDivElement>(null);
  const { s: settings } = useSettings();
  const analyse = () => { setReviewing("loading"); fetchReview(id).then((r) => { setReview(r); setReviewing("idle"); }).catch(() => setReviewing("error")); };
  useEffect(() => {
    if (review) panel.current?.scrollIntoView({ behavior: settings.motion === "reduced" ? "auto" : "smooth", block: "start" });
  }, [review]);
  useEffect(() => { fetchGame(id).then((d) => { setG(d); setStep(ply === undefined ? d.moves.length : Math.min(d.moves.length, ply + 1)); if (auto) analyse(); }).catch(() => onBack()); }, [id, onBack]);
  const n = g?.moves.length ?? 0;
  useEffect(() => {
    const on = (e: KeyboardEvent) => {
      if (e.key === "ArrowLeft") setStep((s) => Math.max(0, s - 1));
      if (e.key === "ArrowRight") setStep((s) => Math.min(n, s + 1));
    };
    window.addEventListener("keydown", on);
    return () => window.removeEventListener("keydown", on);
  }, [n]);
  if (!g) return <p className="note">Loading…</p>;
  if (g.game === "chess") return <ChessReplay g={g} step={step} setStep={setStep} onBack={onBack} />;

  const board = Array<number>(9).fill(0);
  g.moves.slice(0, step).forEach((m, i) => { board[m.cell] = i % 2 === 0 ? 1 : 2; });
  const cur = step > 0 ? g.moves[step - 1] : null;
  const mv = review && step > 0 ? review.moves[step - 1] : undefined;
  const bestCell = mv && mv.best !== mv.cell && mv.label !== "forced" ? mv.best : null;
  const where = (c: number) => placeName(g.game as "tictactoe" | "connect4", c);

  return (
    <>
      <div className="between"><h1>Replay</h1><button className="btn" onClick={onBack}>Back to history</button></div>
      <p className="sub">{g.label} · {RESULT[g.result]} · {new Date(g.created_at).toLocaleString()}</p>
      <div className={`play ${g.game === "connect4" ? "c4play" : ""}`}>
        {g.game === "connect4" ? (
          <div className="stage"><C4Board grid={buildGrid(g.moves.slice(0, step).map((m) => m.cell))} mine={g.human_mark} hint={bestCell} /></div>
        ) : (
        <div className="stage">
          <div className="board" role="img" aria-label="Board at the selected move">
            {board.map((v, i) => (
              <div key={i} className={`cell static ${cur?.cell === i ? "hint" : ""} ${bestCell === i ? "best" : ""}`}>{v !== 0 && <Mark mark={v} mine={v === g.human_mark} />}</div>
            ))}
          </div>
        </div>
        )}
        <div className="side-cards">
          <section className="card">
            <h2>Move {step} of {n}</h2>
            <input className="range" type="range" min={0} max={n} value={step} onChange={(e) => setStep(Number(e.target.value))} aria-label="Move" />
            <div className="row">
              <button className="btn" onClick={() => setStep(Math.max(0, step - 1))} disabled={step === 0}>Previous</button>
              <button className="btn" onClick={() => setStep(Math.min(n, step + 1))} disabled={step === n}>Next</button>
            </div>
            <p className="note">Tip: the arrow keys also step through the game.</p>
            {!review && reviewing !== "error" && <div className="row"><button className={`btn primary ${reviewing === "loading" ? "loading" : ""}`} onClick={analyse} disabled={reviewing === "loading"}>{reviewing === "loading" ? "Analysing…" : "Analyse this game"}</button></div>}
                        {reviewing === "error" && <p className="err">Could not analyse this game. <button className="link" onClick={analyse}>Try again</button></p>}
          </section>
          <section className="card">
            <h2>{cur ? (cur.by === "ai" ? g.label : "You") : "Start"}</h2>
            {mv && (
              <p className="why"><span className={`chip ${mv.label}`}>{LABEL[mv.label]}</span>{" "}
                {mv.label === "forced" ? "Only one legal move." : mv.best === mv.cell ? "The best move available." : `${where(mv.best)} was better.`}</p>
            )}
            {!cur ? <p className="note">An empty board. X always moves first.</p> : cur.by === "human" ? <p className="note">Your move, {g.game === "connect4" ? "column" : "cell"} {cur.cell + 1}.</p> : (
              <>
                <p className="why">{REASONS[cur.reason ?? "solid"] ?? REASONS.solid}</p>
                <div className="entry">{g.game === "tictactoe" && <Grid board={board.map((v, i) => (i === cur.cell ? 0 : v))} pick={cur.cell} pickMark={board[cur.cell]} scores={cur.scores} />}
                  <p className="stat">eval {(cur.value ?? 0).toFixed(2)}<br />{cur.nodes ? `${cur.nodes.toLocaleString()} positions · ` : ""}{cur.time_ms} ms</p></div>
              </>
            )}
          </section>
        </div>
      </div>
      {reviewing === "loading" && <ReviewSkeleton game={g.game} />}
      {review && <div ref={panel} className="review-anchor"><ReviewPanel review={review} g={g} step={step} onStep={setStep} /></div>}
    </>
  );
}

export default function History() {
  const player = usePlayer();
  const [games, setGames] = useState<GameSummary[] | null>(null);
  const [stats, setStats] = useState<Stats | null>(null);
  const [open, setOpen] = useState<ReplayTarget | null>(() => takeReplayTarget());
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    if (!player) return;
    setFailed(false);
    Promise.all([fetchHistory(), fetchStats()]).then(([g, s]) => { setGames(g); setStats(s); }).catch(() => setFailed(true));
  }, [player?.id]);

  if (open) return <Replay id={open.id} ply={open.ply} auto={open.analyse} onBack={() => setOpen(null)} />;
  return (
    <>
      <h1>History</h1>
      <p className="sub">{player ? (player.is_guest ? "Saved to your guest profile on this device. Create an account to keep it everywhere." : `Saved to ${player.email}.`) : "Starting your session…"}</p>
      <div className="stack">
        {stats && (
          <div className="kpis">
            {([["Games", stats.games], ["Wins", stats.wins], ["Draws", stats.draws], ["Losses", stats.losses]] as const).map(([k, v]) => <div key={k} className="kpi"><b>{v}</b><span>{k}</span></div>)}
          </div>
        )}
        <section className="card">
          <h2>Your games</h2>
          {failed ? <p className="err">Could not load your history.</p> : games === null ? <p className="note">Loading…</p> : games.length === 0 ? (
            <p className="note">No games yet. Finish a game and it appears here, ready to replay move by move.</p>
          ) : (
            <ol className="log">
              {games.map((g) => (
                <li key={g.id} className="entry">
                  <span className={`chip ${g.result}`}>{RESULT[g.result]}</span>
                  <div><b>{g.label}</b><p className="stat">{GAME_NAME[g.game]} · {new Date(g.created_at).toLocaleString()} · {g.moves} moves</p></div>
                  <button className="btn" onClick={() => setOpen({ id: g.id })}>Replay</button>
                </li>
              ))}
            </ol>
          )}
        </section>
      </div>
    </>
  );
}
