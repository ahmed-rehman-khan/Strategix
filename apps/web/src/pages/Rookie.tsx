import { useEffect, useRef, useState, type CSSProperties } from "react";
import { chessPosition, fetchRookie, resetRookie, rookieMove, rookieReview, trainRookie, type ChessView, type RookieMove, type RookieReview as ReviewData, type RookieState, type RookieTraining } from "../api";
import { RookieReview } from "../components/RookieReview";
import { ChessBoard } from "../components/ChessBoard";
import { ChessPiece } from "../components/ChessPiece";
import { Seg } from "../components/Seg";
import { Lines } from "./MlLab";

const NAMES = ["Pawn", "Knight", "Bishop", "Rook", "Queen"];
const KIND = [1, 2, 3, 4, 5];
const TEXTBOOK = [1, 3, 3, 5, 9];
// 1.e4 e5 2.Ba6?? : White's bishop stands where Black can take it for nothing (bxa6 or Nxa6).
const FREE_BISHOP = [12 * 64 + 28, 52 * 64 + 36, 5 * 64 + 40];
const DATASETS = [
  { id: "full", file: "rookie-sample.csv", label: "Full sample", size: "5,724 positions",
    what: "Positions from 480 engine games, each labelled with how its game ended. Enough to learn sensible values." },
  { id: "small", file: "rookie-small.csv", label: "Small", size: "300 positions",
    what: "The first 300 lines of the full sample: about 25 games. Watch the values come out wild, and the test score become unreliable." },
  { id: "shuffled", file: "rookie-shuffled.csv", label: "Shuffled", size: "5,724 positions, results shuffled",
    what: "The full sample with the results shuffled between positions, so material no longer predicts the winner. There is nothing to learn." },
] as const;
type DataId = (typeof DATASETS)[number]["id"];
const pct = (x: number) => `${Math.round(x * 100)}%`;
const sigmoid = (z: number) => 1 / (1 + Math.exp(-z));
const ms = (v: number) => (v < 1000 ? `${Math.round(v)} ms` : `${(v / 1000).toFixed(2)} s`);

interface Answer { key: string; brain: string; label: string; san: string; tied: number; considered: number; chance: number }

/** Rookie: a chess agent that starts knowing only the rules. Train it on a file of positions with results and watch
 *  it learn what the pieces are worth, then play the same position again. */
export default function Rookie() {
  const [brain, setBrain] = useState<RookieState | null>(null);
  const [moves, setMoves] = useState<number[]>([]);
  const [pos, setPos] = useState<ChessView | null>(null);
  const [why, setWhy] = useState<RookieMove | null>(null);
  const [busy, setBusy] = useState<"" | "think" | "train" | "reset" | "review">("");
  const [review, setReview] = useState<{ data: ReviewData; brain: string; plies: number } | null>(null);
  const reviewRef = useRef<HTMLDivElement>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [data, setData] = useState<DataId>("full");
  const [answers, setAnswers] = useState<Answer[]>([]);
  const file = useRef<HTMLInputElement>(null);

  useEffect(() => {
    fetchRookie().then(setBrain).catch(() => setError("Could not load Rookie. Check your connection."));
    chessPosition([]).then(setPos).catch(() => setError("Could not draw the board."));
  }, []);

  const brainKey = brain ? `${brain.trained}:${brain.updated_at}` : "";
  const brainLabel = brain?.trained && brain.training ? `trained on ${brain.training.file}` : "untrained";
  const lastWasRookie = moves.length > 0 && moves.length % 2 === 0 && why !== null;

  const ask = async (before: number[]) => {
    setBusy("think"); setError(null);
    try {
      const r = await rookieMove(before);
      setMoves([...before, r.move]); setPos(r.position); setWhy(r);
      const played = r.options.find((o) => o.played);
      const key = before.join(",");
      setAnswers((a) => [...a.filter((x) => !(x.key === key && x.brain === brainKey)),
        { key, brain: brainKey, label: brainLabel, san: r.san, tied: r.tied, considered: r.considered, chance: played?.chance ?? 0.5 }].slice(-12));
    } catch { setError("Rookie could not answer. Try again."); }
    setBusy("");
  };

  const play = async (m: number) => {
    const next = [...moves, m];
    setMoves(next); setWhy(null); setNotice(null);
    try {
      const p = await chessPosition(next);
      setPos(p);
      if (!p.outcome) await ask(next);
    } catch { setError("Could not make that move."); }
  };

  const runReview = async () => {
    setBusy("review"); setError(null);
    try {
      const data = await rookieReview(moves);
      setReview({ data, brain: brainKey, plies: moves.length });
      requestAnimationFrame(() => reviewRef.current?.scrollIntoView({ behavior: "smooth", block: "start" }));
    } catch (e) { setError(e instanceof Error ? e.message : "Rookie could not review the game."); }
    setBusy("");
  };

  const newGame = async (start: number[] = []) => {
    setWhy(null); setNotice(null); setMoves(start); setReview(null);
    if (start.length % 2 === 1) await ask(start);
    else setPos(await chessPosition(start));
  };

  const learn = async (name: string, text: string) => {
    setBusy("train"); setError(null); setNotice(null);
    try {
      const b = await trainRookie(name, text);
      setBrain(b);
      setNotice(`Trained on ${b.training!.positions.toLocaleString()} positions in ${ms(b.training!.ms)}. ${lastWasRookie ? "Press \"Same position again\" to see what changed." : "Offer it a free piece to see what it does now."}`);
    } catch (e) { setError(e instanceof Error ? e.message : "Training failed."); }
    setBusy("");
  };

  const upload = async (f: File) => {
    await learn(f.name, await f.text());
    if (file.current) file.current.value = "";
  };

  const trainSample = async () => {
    const d = DATASETS.find((x) => x.id === data)!;
    let text: string;
    try {
      const res = await fetch(d.file);
      if (!res.ok) throw new Error();
      text = await res.text();
    } catch { setError("Could not load the sample file."); return; }
    await learn(d.file, text);
  };

  const reset = async () => {
    setBusy("reset"); setError(null);
    try { setBrain(await resetRookie()); setNotice("Rookie is untrained again: every piece is worth 0 to it."); }
    catch { setError("Could not reset Rookie."); }
    setBusy("");
  };

  const last = moves.length ? { from: Math.floor(moves[moves.length - 1] / 64) % 64, to: moves[moves.length - 1] % 64 } : null;
  const mated = pos?.outcome?.reason === "checkmate" ? pos.board.indexOf(pos.turn === 0 ? 6 : -6) : null;
  const t = brain?.training;
  const chosen = DATASETS.find((x) => x.id === data)!;
  const sameSpot = why ? answers.filter((a) => a.key === moves.slice(0, -1).join(",")) : [];

  return (
    <>
      <h1>Teach Rookie</h1>
      <p className="sub">A chess agent that starts knowing only the rules. Untrained, every piece is worth nothing to it. Give it a file of games and it learns what the pieces are worth, on the server, in a fraction of a second.</p>
      <ol className="howto" aria-label="How to try it">
        <li className={answers.some((a) => a.brain.startsWith("false")) ? "done" : ""}><b>1</b>Offer it a free piece while it is untrained.</li>
        <li className={brain?.trained ? "done" : ""}><b>2</b>Train it on a sample, or on your own file.</li>
        <li className={sameSpot.length > 1 ? "done" : ""}><b>3</b>Ask it about the same position again.</li>
      </ol>
      <div className="play c4play chess-play">
        <div className="stage">
          {pos ? <ChessBoard board={pos.board} mine={1} legal={busy || pos.outcome || pos.turn !== 0 ? [] : pos.legal} onMove={play}
            last={last} check={pos.check} turn={pos.turn} mated={mated} /> : <div className="chess skeleton" aria-busy="true" />}
          <p className="note" aria-live="polite">{busy === "think" ? "Rookie is thinking…" : pos?.outcome ? pos.outcome.text : pos?.turn === 0 ? "Your move (White)." : ""}</p>
          <div className="row">
            <button className="btn" onClick={() => newGame()} disabled={!!busy}>New game</button>
            <button className="btn" onClick={() => newGame(FREE_BISHOP)} disabled={!!busy}>Offer it a free piece</button>
            <button className="btn primary" onClick={() => ask(moves.slice(0, -1))} disabled={!!busy || !lastWasRookie}>Same position again</button>
            <button className="btn" onClick={runReview} disabled={!!busy || moves.length < 2}>{busy === "review" ? `Reviewing ${moves.length} moves…` : pos?.outcome ? "Review this game" : "Review the game so far"}</button>
          </div>
        </div>
        <div className="side-cards">
          <section className="card reveal">
            <div className="between"><h2>What Rookie has learned</h2><span className={`chip ${brain?.trained ? "good" : ""}`}>{brain?.trained ? "Trained" : "Untrained"}</span></div>
            {brain && <PieceValues brain={brain} />}
            <p className="note flush">{!brain?.trained
              ? "Every piece is worth 0, so every position looks like an even game and every move looks the same."
              : brain.values
                ? `Learned from ${t?.file}, in pawns (a pawn is 1). The thin marks are the textbook values 1, 3, 3, 5, 9, which it was never told.`
                : `Learned from ${t?.file}. The pawn's weight is not above 0, so the values cannot be put in pawns; these are the raw weights, and they are all close to nothing.`}</p>
          </section>
          <section className="card reveal" style={{ "--i": 1 } as CSSProperties}>
            <h2>Train it</h2>
            <Seg label="Training data" value={data} onChange={setData} options={DATASETS.map((d) => ({ id: d.id, label: d.label }))} />
            <p className="note"><b>{chosen.size}.</b> {chosen.what}</p>
            <div className="row">
              <button className="btn primary" onClick={trainSample} disabled={!!busy}>{busy === "train" ? "Training…" : "Train on this sample"}</button>
              <a className="btn" href={chosen.file} download>Download it</a>
            </div>
            <p className="note">Or upload your own CSV: one position per line as <span className="mono">FEN,result</span> (1-0, 0-1 or 1/2-1/2).</p>
            <input ref={file} type="file" accept=".csv,text/csv,text/plain" hidden onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} />
            <div className="row">
              <button className="btn" onClick={() => file.current?.click()} disabled={!!busy}>Upload training file</button>
              {brain?.trained && <button className="btn" onClick={reset} disabled={!!busy}>Reset to untrained</button>}
            </div>
            {notice && <p className="note good-note" role="status">{notice}</p>}
            {error && <p className="err" role="alert">{error}</p>}
          </section>
        </div>
      </div>

      <div className="mlgrid" style={{ marginTop: 18 }}>
        <section className="card reveal">
          <h2>Why it played {why ? <b>{why.san}</b> : "its move"}</h2>
          {why ? <WhyMove why={why} /> : <p className="note">Make a move, or press "Offer it a free piece", and Rookie's reasoning shows here.</p>}
        </section>
        {pos && brain && <SeesCard pos={pos} brain={brain} />}
        {sameSpot.length > 1 && <CompareCard answers={sameSpot} />}
      </div>

      <div ref={reviewRef} className="rk-review-wrap">
        {review && (review.brain !== brainKey || review.plies !== moves.length) && (
          <p className="note warn-note">{review.brain !== brainKey ? "Rookie has been trained or reset since this review." : "More moves have been played since this review."} <button className="link" onClick={runReview} disabled={!!busy}>Review again</button></p>
        )}
        {review && <RookieReview r={review.data} />}
      </div>

      {t && <TrainingDashboard t={t} />}
    </>
  );
}

function PieceValues({ brain }: { brain: RookieState }) {
  const values = brain.values ?? brain.weights;
  const top = Math.max(10, ...values.map((v) => v + 0.5));
  return (
    <div className="piece-values">
      {NAMES.map((n, i) => (
        <div className="hrow" key={n}>
          <span className="pv-name"><span className="pv-icon"><ChessPiece kind={KIND[i]} white /></span>{n}</span>
          <span className="track pv-track">
            <i style={{ width: `${Math.max(0, (values[i] / top) * 100)}%` }} />
            {brain.values && <em className="pv-tick" style={{ left: `${(TEXTBOOK[i] / top) * 100}%` }} title={`Textbook: ${TEXTBOOK[i]}`} />}
          </span>
          <span className="mono">{values[i].toFixed(brain.values ? 1 : 2)}</span>
        </div>
      ))}
    </div>
  );
}

function WhyMove({ why }: { why: RookieMove }) {
  return (
    <>
      <p className="note flush">{why.tied > 1
        ? why.tied === why.considered
          ? `All ${why.considered} moves looked the same to it (an even game either way), so it picked one at random.`
          : `${why.tied} moves tied for best, so it picked one of them at random.`
        : `It looked two moves ahead at all ${why.considered} moves: its move, then the reply that would hurt it most. This one kept its chance of winning highest.`}</p>
      <div className="scroll">
        <table className="tbl dense why-tbl">
          <thead><tr><th>Its move</th><th>Reply it expects</th><th>Its chance after</th></tr></thead>
          <tbody>
            {why.options.map((o) => (
              <tr key={o.san} className={o.played ? "sel" : ""}>
                <td className="mono">{o.san}{o.played ? " (played)" : ""}</td>
                <td className="mono">{o.reply ?? "none: the game ends"}</td>
                <td><span className="chance"><span className="track"><i style={{ width: pct(o.chance) }} /></span><span className="mono">{pct(o.chance)}</span></span></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="note">The {Math.min(6, why.considered)} best of {why.considered} moves, by its predicted chance of winning after the reply it expects. Thought for {ms(why.ms)}.</p>
    </>
  );
}

/** The model's arithmetic for the position on the board, computed here from its weights. */
function SeesCard({ pos, brain }: { pos: ChessView; brain: RookieState }) {
  const count = (k: number) => pos.board.filter((v) => v === k).length;
  const rows = NAMES.map((n, i) => {
    const w = count(KIND[i]), b = count(-KIND[i]);
    return { n, w, b, d: w - b, weight: brain.weights[i], c: (w - b) * brain.weights[i] };
  });
  const z = rows.reduce((s, r) => s + r.c, 0);
  const p = sigmoid(z);
  return (
    <section className="card reveal" style={{ "--i": 1 } as CSSProperties}>
      <h2>What it sees on the board</h2>
      <p className="note flush">Rookie only counts material. For each kind of piece it takes White's count minus Black's, multiplies by the weight it learned, and adds them up.</p>
      <div className="scroll">
        <table className="tbl dense sees">
          <thead><tr><th>Piece</th><th>White</th><th>Black</th><th>Difference</th><th>× weight</th><th>= adds</th></tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.n}><td>{r.n}</td><td className="mono">{r.w}</td><td className="mono">{r.b}</td><td className="mono">{r.d > 0 ? `+${r.d}` : r.d}</td>
                <td className="mono">{r.weight.toFixed(2)}</td><td className={`mono ${r.c > 0.005 ? "pos" : r.c < -0.005 ? "neg" : ""}`}>{r.c >= 0 ? "+" : ""}{r.c.toFixed(2)}</td></tr>
            ))}
          </tbody>
          <tfoot><tr><td colSpan={5}>Total: log-odds that White wins</td><td className="mono">{z >= 0 ? "+" : ""}{z.toFixed(2)}</td></tr></tfoot>
        </table>
      </div>
      <div className="sees-out">
        <span className="track"><i style={{ width: pct(p) }} /></span>
        <p className="note flush">Through the logistic function that is a <b>{pct(p)}</b> chance that White wins{brain.trained ? "." : ": untrained, every position comes out at 50%."}</p>
      </div>
    </section>
  );
}

function CompareCard({ answers }: { answers: Answer[] }) {
  const pair = answers.slice(-2);
  return (
    <section className="card reveal compare-card" style={{ "--i": 2 } as CSSProperties}>
      <h2>Same position, different brain</h2>
      <div className="compare">
        {pair.map((a, i) => (
          <div key={a.brain} className={`cmp ${i === 1 ? "now" : ""}`}>
            <p className="kicker">{i === 0 ? "Before" : "Now"} · {a.label}</p>
            <b className="mono">{a.san}</b>
            <p className="note flush">{a.tied === a.considered ? `A random pick: all ${a.considered} moves looked equal.` : a.tied > 1 ? `Random among ${a.tied} equally good moves.` : "Its single best move."}</p>
            <p className="note flush">Its chance after: <b>{pct(a.chance)}</b></p>
          </div>
        ))}
      </div>
    </section>
  );
}

// ---------------- training dashboard ----------------

function TrainingDashboard({ t }: { t: RookieTraining }) {
  const small = t.test_positions < 200;
  return (
    <section className="rk-dash" aria-label="The last training run">
      <h2 className="section-title">The last training run</h2>
      <p className="note flush">{t.file}: {t.positions.toLocaleString()} positions, {t.train_positions.toLocaleString()} to learn from and {t.test_positions.toLocaleString()} held back to test on. Every score below is measured on the held-back positions, which it never trained on.{t.skipped ? ` ${t.skipped} unreadable lines were skipped.` : ""}</p>
      <div className="kpis rk-kpis">
        <div className="kpi"><b>{ms(t.ms)}</b><span>Training time, 400 steps on the server</span></div>
        <div className="kpi"><b>{t.loss_before.toFixed(3)} → {t.loss_after.toFixed(3)}</b><span>Test error (log loss); 0.693 is guessing</span></div>
        <div className="kpi"><b>{t.accuracy === null ? "—" : pct(t.accuracy)}</b><span>Winner predicted, of {t.decided.toLocaleString()} decisive test positions</span>
          {t.baseline != null && <small>Always guessing the commoner winner: {pct(t.baseline)}</small>}</div>
        <div className="kpi"><b>{t.results.white.toLocaleString()} / {t.results.draw.toLocaleString()} / {t.results.black.toLocaleString()}</b><span>White won / drawn / Black won, in the file</span></div>
      </div>
      {small && <p className="note warn-note">Only {t.test_positions} held-back positions, from a handful of games: treat the test scores as rough. With this little data a high score is easy and means little.</p>}
      {t.accuracy !== null && t.baseline != null && t.accuracy <= t.baseline + 0.01 && <p className="note warn-note">It does no better than always guessing the commoner winner: there was no real pattern in this data to learn.</p>}
      <div className="mlgrid">
        <LossCard t={t} />
        {t.curve.some((c) => c.weights) && <GrowthCard t={t} />}
        {t.evidence && <EvidenceCard t={t} />}
        {t.calibration && t.calibration.length > 0 && <CalibrationCard t={t} />}
        {t.confusion && <ConfusionCard t={t} />}
        {t.history && t.history.length > 0 && <HistoryCard t={t} />}
      </div>
    </section>
  );
}

function LossCard({ t }: { t: RookieTraining }) {
  const ys = t.curve.flatMap((c) => [c.train, c.test ?? c.train]);
  const yMax = Math.max(...ys), yMin = Math.min(...ys);
  return (
    <section className="card reveal">
      <h2>Error while it trained</h2>
      <p className="note flush">Each step nudges the weights to fit the training positions better (gradient descent with Adam). If the held-back line falls with the training line, it is learning something general, not memorising.</p>
      <Lines series={[{ name: "Training error", cls: "a", pts: t.curve.map((c) => [c.step, c.train]) },
        ...(t.curve[0].test !== null ? [{ name: "Held-back error", cls: "b", pts: t.curve.map((c) => [c.step, c.test as number] as [number, number]) }] : [])]}
        xs={[0, 100, 200, 300, 400].map((v) => ({ v, label: v === 0 ? "start" : `step ${v}` }))} yMin={Math.max(0, yMin - 0.02)} yMax={yMax + 0.02} fmt={(v) => v.toFixed(2)} />
    </section>
  );
}

/** One small chart per piece: its weight at each step, all on one scale so they compare. */
function GrowthCard({ t }: { t: RookieTraining }) {
  const pts = t.curve.filter((c) => c.weights);
  const all = pts.flatMap((c) => c.weights!);
  const lo = Math.min(0, ...all), hi = Math.max(0.1, ...all);
  const W = 150, H = 70, P = 4;
  const sx = (s: number) => P + (s / 400) * (W - 2 * P);
  const sy = (v: number) => H - P - ((v - lo) / (hi - lo)) * (H - 2 * P);
  return (
    <section className="card reveal" style={{ "--i": 1 } as CSSProperties}>
      <h2>How each value grew</h2>
      <p className="note flush">Every weight starts at 0. Watch which pieces it decides matter, and how fast. Every panel shares one scale; the dashed line is 0.</p>
      <div className="growth">
        {NAMES.map((n, i) => {
          const end = pts[pts.length - 1].weights![i];
          return (
            <figure key={n}>
              <figcaption><span className="pv-icon"><ChessPiece kind={KIND[i]} white /></span>{n}<span className="mono">{end.toFixed(2)}</span></figcaption>
              <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${n} weight from 0 to ${end.toFixed(2)} over 400 steps`}>
                <line className="zero" x1={P} x2={W - P} y1={sy(0)} y2={sy(0)} />
                <path className="ln a" d={pts.map((c, k) => `${k ? "L" : "M"}${sx(c.step)} ${sy(c.weights![i])}`).join(" ")} />
              </svg>
            </figure>
          );
        })}
      </div>
    </section>
  );
}

function EvidenceCard({ t }: { t: RookieTraining }) {
  const cell = (o: { n: number; score: number | null }) => (o.n === 0 || o.score === null ? <span className="muted">—</span>
    : <><span className="mono">{pct(o.score)}</span> <small className="muted">of {o.n.toLocaleString()}</small></>);
  return (
    <section className="card reveal" style={{ "--i": 2 } as CSSProperties}>
      <h2>Where it learned it</h2>
      <p className="note flush">White's score in the file (a win 1, a draw ½), split by whether White had more of each piece than Black, the same, or fewer. The wider the gap between ahead and behind, the more that piece decides games, and the bigger its weight.</p>
      <div className="scroll">
        <table className="tbl dense">
          <thead><tr><th>Piece</th><th>White ahead</th><th>Level</th><th>White behind</th></tr></thead>
          <tbody>{t.evidence!.map((e, i) => (
            <tr key={e.piece}><td>{NAMES[i]}</td><td>{cell(e.up)}</td><td>{cell(e.level)}</td><td>{cell(e.down)}</td></tr>
          ))}</tbody>
        </table>
      </div>
    </section>
  );
}

function CalibrationCard({ t }: { t: RookieTraining }) {
  const W = 300, H = 230, L = 40, R = 10, T = 10, B = 34;
  const sx = (v: number) => L + v * (W - L - R), sy = (v: number) => T + (1 - v) * (H - T - B);
  const bins = t.calibration!;
  const nMax = Math.max(...bins.map((b) => b.n));
  return (
    <section className="card reveal" style={{ "--i": 3 } as CSSProperties}>
      <h2>Are its chances honest?</h2>
      <p className="note flush">Held-back positions grouped by the chance it gave White. When it says 70%, White should score about 70% there: dots on the diagonal mean its percentages can be trusted. Bigger dots are bigger groups.</p>
      <svg className="chart calib" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Predicted chance against White's real score, by group">
        {[0, 0.5, 1].map((v) => <g key={v}>
          <line className="grid" x1={L} x2={W - R} y1={sy(v)} y2={sy(v)} /><text className="ax" x={L - 6} y={sy(v) + 4} textAnchor="end">{pct(v)}</text>
          <text className="ax" x={sx(v)} y={H - 18} textAnchor="middle">{pct(v)}</text>
        </g>)}
        <text className="ax" x={(L + W - R) / 2} y={H - 3} textAnchor="middle">its predicted chance for White</text>
        <line className="diag" x1={sx(0)} y1={sy(0)} x2={sx(1)} y2={sy(1)} />
        {bins.map((b) => (
          <circle key={b.from} className="calib-dot" cx={sx(b.predicted)} cy={sy(b.actual)} r={3 + 7 * Math.sqrt(b.n / nMax)}>
            <title>{`Predicted ${pct(b.predicted)}, White scored ${pct(b.actual)} (${b.n} positions)`}</title>
          </circle>
        ))}
      </svg>
      <details className="tview"><summary>Show as a table</summary>
        <table className="tbl dense"><thead><tr><th>Group</th><th>Predicted</th><th>White scored</th><th>Positions</th></tr></thead>
          <tbody>{bins.map((b) => <tr key={b.from}><td>{pct(b.from)}–{pct(b.to)}</td><td className="mono">{pct(b.predicted)}</td><td className="mono">{pct(b.actual)}</td><td className="mono">{b.n}</td></tr>)}</tbody></table>
      </details>
    </section>
  );
}

function ConfusionCard({ t }: { t: RookieTraining }) {
  const c = t.confusion!;
  const total = c.white_white + c.white_black + c.black_white + c.black_black;
  const box = (n: number, right: boolean) => (
    <div className={`rk-cm ${right ? "right" : "wrong"}`}><b className="mono">{n.toLocaleString()}</b><span>{total ? pct(n / total) : "—"} · {right ? "right" : "wrong"}</span></div>
  );
  return (
    <section className="card reveal" style={{ "--i": 4 } as CSSProperties}>
      <h2>Right and wrong calls</h2>
      <p className="note flush">Held-back positions from games somebody won: who it favoured, against who really won.{c.even ? ` ${c.even.toLocaleString()} more looked exactly even to it, so it made no call.` : ""}</p>
      <div className="confusion" role="table" aria-label="Predicted winner against real winner">
        <span /><span className="cm-h">White won</span><span className="cm-h">Black won</span>
        <span className="cm-h cm-row">It favoured White</span>{box(c.white_white, true)}{box(c.white_black, false)}
        <span className="cm-h cm-row">It favoured Black</span>{box(c.black_white, false)}{box(c.black_black, true)}
      </div>
      <p className="note">{t.accuracy !== null ? `Right ${pct(t.accuracy)} of the time` : "No calls made"}{t.baseline != null ? `; always naming the commoner winner would be right ${pct(t.baseline)} of the time.` : "."}</p>
    </section>
  );
}

function HistoryCard({ t }: { t: RookieTraining }) {
  return (
    <section className="card reveal wide-card" style={{ "--i": 5 } as CSSProperties}>
      <h2>Your training runs</h2>
      <p className="note flush">Each run starts again from zero, so the data alone decides what it learns. Newest first.</p>
      <div className="scroll">
        <table className="tbl dense">
          <thead><tr><th>When</th><th>File</th><th>Positions</th>{NAMES.map((n) => <th key={n}>{n}</th>)}<th>Test error</th><th>Winner right</th></tr></thead>
          <tbody>{t.history!.map((r) => (
            <tr key={r.at + r.file}>
              <td className="mono">{new Date(r.at).toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" })}</td>
              <td>{r.file}</td><td className="mono">{r.positions.toLocaleString()}</td>
              {NAMES.map((n, i) => <td key={n} className="mono">{r.values ? r.values[i].toFixed(1) : <span className="muted">{r.weights[i].toFixed(2)}</span>}</td>)}
              <td className="mono">{r.loss_after.toFixed(3)}</td><td className="mono">{r.accuracy === null ? "—" : pct(r.accuracy)}</td>
            </tr>
          ))}</tbody>
        </table>
      </div>
      <p className="note">Piece values are in pawns. Grey numbers are raw weights, shown when the pawn's weight was not above 0.</p>
    </section>
  );
}
