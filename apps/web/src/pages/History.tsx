import { useEffect, useState } from "react";
import { fetchGame, fetchHistory, fetchStats, type GameDetail, type GameSummary, type Stats } from "../api";
import { buildGrid, C4Board } from "../components/C4Board";
import { Grid } from "../components/Grid";
import { Mark } from "../components/Mark";
import { REASONS } from "../reasons";
import { takeReplayTarget } from "../replayTarget";
import { usePlayer } from "../session";

const RESULT = { win: "Win", loss: "Loss", draw: "Draw" };

function Replay({ id, ply, onBack }: { id: string; ply?: number; onBack: () => void }) {
  const [g, setG] = useState<GameDetail | null>(null);
  const [step, setStep] = useState(0);
  useEffect(() => { fetchGame(id).then((d) => { setG(d); setStep(ply === undefined ? d.moves.length : Math.min(d.moves.length, ply + 1)); }).catch(() => onBack()); }, [id, onBack]);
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

  const board = Array<number>(9).fill(0);
  g.moves.slice(0, step).forEach((m, i) => { board[m.cell] = i % 2 === 0 ? 1 : 2; });
  const cur = step > 0 ? g.moves[step - 1] : null;

  return (
    <>
      <div className="between"><h1>Replay</h1><button className="btn" onClick={onBack}>Back to history</button></div>
      <p className="sub">{g.label} · {RESULT[g.result]} · {new Date(g.created_at).toLocaleString()}</p>
      <div className="play">
        {g.game === "connect4" ? (
          <div className="stage"><C4Board grid={buildGrid(g.moves.slice(0, step).map((m) => m.cell))} mine={g.human_mark} /></div>
        ) : (
        <div className="stage">
          <div className="board" role="img" aria-label="Board at the selected move">
            {board.map((v, i) => (
              <div key={i} className={`cell static ${cur?.cell === i ? "hint" : ""}`}>{v !== 0 && <Mark mark={v} mine={v === g.human_mark} />}</div>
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
          </section>
          <section className="card">
            <h2>{cur ? (cur.by === "ai" ? g.label : "You") : "Start"}</h2>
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
    </>
  );
}

export default function History() {
  const player = usePlayer();
  const [games, setGames] = useState<GameSummary[] | null>(null);
  const [stats, setStats] = useState<Stats | null>(null);
  const [open, setOpen] = useState<{ id: string; ply?: number } | null>(() => takeReplayTarget());
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    if (!player) return;
    setFailed(false);
    Promise.all([fetchHistory(), fetchStats()]).then(([g, s]) => { setGames(g); setStats(s); }).catch(() => setFailed(true));
  }, [player?.id]);

  if (open) return <Replay id={open.id} ply={open.ply} onBack={() => setOpen(null)} />;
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
                  <div><b>{g.label}</b><p className="stat">{g.game === "connect4" ? "Connect Four" : "Tic-Tac-Toe"} · {new Date(g.created_at).toLocaleString()} · {g.moves} moves</p></div>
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
