import { useEffect, useRef, useState, type CSSProperties } from "react";
import { chessPosition, fetchRookie, resetRookie, rookieMove, trainRookie, type ChessView, type RookieMove, type RookieState } from "../api";
import { ChessBoard } from "../components/ChessBoard";
import { ChessPiece } from "../components/ChessPiece";
import { Lines } from "./MlLab";

const NAMES = ["Pawn", "Knight", "Bishop", "Rook", "Queen"];
const KIND = [1, 2, 3, 4, 5];
// 1.e4 e5 2.Ba6?? : White's bishop stands where Black can take it for nothing (bxa6 or Nxa6).
const FREE_BISHOP = [12 * 64 + 28, 52 * 64 + 36, 5 * 64 + 40];
const SAMPLE = "rookie-sample.csv";
const pct = (x: number) => `${Math.round(x * 100)}%`;

/** Rookie: a chess agent that starts knowing only the rules. Train it on a file of positions with results and watch
 *  it learn what the pieces are worth, then play the same position again. */
export default function Rookie() {
  const [brain, setBrain] = useState<RookieState | null>(null);
  const [moves, setMoves] = useState<number[]>([]);
  const [pos, setPos] = useState<ChessView | null>(null);
  const [why, setWhy] = useState<RookieMove | null>(null);
  const [busy, setBusy] = useState<"" | "think" | "train" | "reset">("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const file = useRef<HTMLInputElement>(null);

  useEffect(() => {
    fetchRookie().then(setBrain).catch(() => setError("Could not load Rookie. Check your connection."));
    chessPosition([]).then(setPos).catch(() => setError("Could not draw the board."));
  }, []);

  const ask = async (before: number[]) => {
    setBusy("think"); setError(null);
    try {
      const r = await rookieMove(before);
      setMoves([...before, r.move]); setPos(r.position); setWhy(r);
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

  const newGame = async (start: number[] = []) => {
    setWhy(null); setNotice(null); setMoves(start);
    if (start.length % 2 === 1) await ask(start);
    else setPos(await chessPosition(start));
  };

  const upload = async (f: File) => {
    setBusy("train"); setError(null); setNotice(null);
    try {
      const b = await trainRookie(f.name, await f.text());
      setBrain(b);
      setNotice(`Trained on ${b.training!.positions.toLocaleString()} positions in ${(b.training!.ms / 1000).toFixed(2)} s. Play the same position again to see what changed.`);
    } catch (e) { setError(e instanceof Error ? e.message : "Training failed."); }
    setBusy("");
    if (file.current) file.current.value = "";
  };

  const reset = async () => {
    setBusy("reset"); setError(null);
    try { setBrain(await resetRookie()); setNotice("Rookie is untrained again: every piece is worth 0 to it."); }
    catch { setError("Could not reset Rookie."); }
    setBusy("");
  };

  const lastWasRookie = moves.length > 0 && moves.length % 2 === 0 && why !== null;
  const last = moves.length ? { from: Math.floor(moves[moves.length - 1] / 64) % 64, to: moves[moves.length - 1] % 64 } : null;
  const mated = pos?.outcome?.reason === "checkmate" ? pos.board.indexOf(pos.turn === 0 ? 6 : -6) : null;
  const t = brain?.training;

  return (
    <>
      <h1>Teach Rookie</h1>
      <p className="sub">A chess agent that starts knowing only the rules. Untrained, every piece is worth nothing to it. Give it a file of games and it learns what the pieces are worth, on the server, in seconds.</p>
      <div className="play c4play chess-play">
        <div className="stage">
          {pos ? <ChessBoard board={pos.board} mine={1} legal={busy || pos.outcome || pos.turn !== 0 ? [] : pos.legal} onMove={play}
            last={last} check={pos.check} turn={pos.turn} mated={mated} /> : <div className="chess skeleton" aria-busy="true" />}
          <p className="note" aria-live="polite">{busy === "think" ? "Rookie is thinking…" : pos?.outcome ? pos.outcome.text : pos?.turn === 0 ? "Your move (White)." : ""}</p>
          <div className="row">
            <button className="btn" onClick={() => newGame()} disabled={!!busy}>New game</button>
            <button className="btn" onClick={() => newGame(FREE_BISHOP)} disabled={!!busy}>Offer it a free piece</button>
            <button className="btn primary" onClick={() => ask(moves.slice(0, -1))} disabled={!!busy || !lastWasRookie}>Same position again</button>
          </div>
        </div>
        <div className="side-cards">
          <section className="card reveal">
            <div className="between"><h2>What Rookie has learned</h2><span className={`chip ${brain?.trained ? "good" : ""}`}>{brain?.trained ? "Trained" : "Untrained"}</span></div>
            {brain && <PieceValues brain={brain} />}
            <p className="note flush">{brain?.trained && t
              ? `Learned from ${t.file}. Values are in pawns (a pawn is 1).`
              : "Every piece is worth 0, so every position looks like an even game and every move looks the same."}</p>
          </section>
          <section className="card reveal" style={{ "--i": 1 } as CSSProperties}>
            <h2>Train it</h2>
            <p className="note">Upload a CSV of positions, one per line as <span className="mono">FEN,result</span> (1-0, 0-1 or 1/2-1/2). The server fits the piece values to the results by logistic regression.</p>
            <input ref={file} type="file" accept=".csv,text/csv,text/plain" hidden onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} />
            <div className="row">
              <button className="btn primary" onClick={() => file.current?.click()} disabled={!!busy}>{busy === "train" ? "Training…" : "Upload training file"}</button>
              <a className="btn" href={SAMPLE} download>Download sample file</a>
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
        {t && <TrainingCard t={t} />}
      </div>
    </>
  );
}

function PieceValues({ brain }: { brain: RookieState }) {
  const values = brain.values ?? brain.weights;
  const top = Math.max(9, ...values);
  return (
    <div className="piece-values">
      {NAMES.map((n, i) => (
        <div className="hrow" key={n}>
          <span className="pv-name"><span className="pv-icon"><ChessPiece kind={KIND[i]} white /></span>{n}</span>
          <span className="track"><i style={{ width: `${Math.max(0, (values[i] / top) * 100)}%` }} /></span>
          <span className="mono">{values[i].toFixed(1)}</span>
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
        : `It looked two moves ahead (its move, then your best reply) at all ${why.considered} moves, and this one kept its chance of winning highest.`}</p>
      <div className="piece-values">
        {why.options.map((o) => (
          <div className={`hrow ${o.played ? "played" : ""}`} key={o.san}>
            <span className="mono">{o.san}{o.played ? " ✓" : ""}</span>
            <span className="track"><i style={{ width: pct(o.chance) }} /></span>
            <span className="mono">{pct(o.chance)}</span>
          </div>
        ))}
      </div>
      <p className="note">Its predicted chance of winning after each move, assuming your best reply. Thought for {why.ms < 1000 ? `${Math.round(why.ms)} ms` : `${(why.ms / 1000).toFixed(1)} s`}.</p>
    </>
  );
}

function TrainingCard({ t }: { t: NonNullable<RookieState["training"]> }) {
  const ys = t.curve.flatMap((c) => [c.train, c.test ?? c.train]);
  const yMax = Math.max(...ys), yMin = Math.min(...ys);
  return (
    <section className="card reveal" style={{ "--i": 1 } as CSSProperties}>
      <h2>The last training run</h2>
      <dl className="facts plain">
        <dt>File</dt><dd>{t.file}</dd>
        <dt>Positions</dt><dd>{t.positions.toLocaleString()} ({t.train_positions.toLocaleString()} to learn from, {t.test_positions.toLocaleString()} held back to test)</dd>
        <dt>Results in the file</dt><dd>White won {t.results.white.toLocaleString()}, Black won {t.results.black.toLocaleString()}, drawn {t.results.draw.toLocaleString()}</dd>
        <dt>Training time</dt><dd>{(t.ms / 1000).toFixed(2)} s on the server</dd>
        <dt>Error on held-back positions</dt><dd>{t.loss_before.toFixed(3)} → {t.loss_after.toFixed(3)} (log loss; 0.693 is guessing)</dd>
        {t.accuracy !== null && <><dt>Winner predicted correctly</dt><dd>{pct(t.accuracy)} of {t.decided.toLocaleString()} held-back decisive positions with a material difference</dd></>}
      </dl>
      <p className="note">Error over the 400 training steps:</p>
      <Lines series={[{ name: "Training error", cls: "a", pts: t.curve.map((c) => [c.step, c.train]) },
        ...(t.curve[0].test !== null ? [{ name: "Held-back error", cls: "b", pts: t.curve.map((c) => [c.step, c.test as number] as [number, number]) }] : [])]}
        xs={[0, 100, 200, 300, 400].map((v) => ({ v, label: v === 0 ? "start" : String(v) }))} yMin={Math.max(0, yMin - 0.02)} yMax={yMax + 0.02} fmt={(v) => v.toFixed(2)} />
    </section>
  );
}
