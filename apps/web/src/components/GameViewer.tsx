import { useEffect, useState } from "react";
import type { ArenaGame } from "../api";
import type { GameRec } from "../arenaStats";
import { buildGrid, C4Board } from "./C4Board";
import { Mark } from "./Mark";

const tone = (score: number) => (score === 1 ? "pa" : score === 0 ? "pb" : "pd");

function TttBoard({ moves, aMark }: { moves: number[]; aMark: number }) {
  const cells = Array<number>(9).fill(0);
  moves.forEach((c, i) => { cells[c] = i % 2 === 0 ? 1 : 2; });
  return (
    <div className="board flat" role="img" aria-label="Tic-Tac-Toe position">
      {cells.map((v, i) => <div key={i} className="cell static">{v !== 0 && <Mark mark={v} mine={v === aMark} />}</div>)}
    </div>
  );
}

/** Pick any game from a list and step through it move by move. Player A is drawn in terracotta, player B in green. */
export function GameViewer({ game, games, nameA, nameB, title = "Game viewer" }: { game: ArenaGame; games: GameRec[]; nameA: string; nameB: string; title?: string }) {
  const [sel, setSel] = useState(0);
  const [step, setStep] = useState(0);
  const [playing, setPlaying] = useState(false);
  const rec = games[Math.min(sel, games.length - 1)];
  useEffect(() => { setSel(0); }, [games.length === 0]);
  useEffect(() => { if (rec) { setStep(rec.moves.length); setPlaying(false); } }, [sel, rec?.index]);
  useEffect(() => {
    if (!playing || !rec) return;
    if (step >= rec.moves.length) { setPlaying(false); return; }
    const id = window.setTimeout(() => setStep((s) => s + 1), 550);
    return () => window.clearTimeout(id);
  }, [playing, step, rec]);
  if (!rec) return null;

  const aMark = rec.a_first ? 1 : 2;
  const where = (m: number) => (game === "connect4" ? `col ${m + 1}` : `cell ${m + 1}`);
  const aMoved = (i: number) => (i % 2 === 0) === rec.a_first;
  const result = rec.score === 0.5 ? `Draw after ${rec.plies} moves` : `${rec.score === 1 ? nameA : nameB} won in ${rec.plies} moves`;
  const moves = rec.moves.slice(0, step);

  return (
    <section className="card viewer reveal">
      <h2>{title}</h2>
      <p className="note flush">Pick a game to replay it. Squares are coloured by the winner.</p>
      <div className="gridpick" role="listbox" aria-label="Games">
        {games.map((g, i) => (
          <button key={g.index} role="option" aria-selected={i === sel} className={`gcell ${tone(g.score)} ${i === sel ? "on" : ""}`} onClick={() => setSel(i)}
            title={`Game ${i + 1}: ${g.score === 0.5 ? "draw" : (g.score === 1 ? nameA : nameB) + " won"}`}>{i + 1}</button>
        ))}
      </div>
      <p className="legend"><span className="lg"><i className="k pa" />{nameA} won</span><span className="lg"><i className="k pd" />Draw</span><span className="lg"><i className="k pb" />{nameB} won</span></p>
      <div className="viewer-main">
        <div className="viewer-board">
          {game === "connect4" ? <C4Board grid={buildGrid(moves)} mine={aMark} /> : <TttBoard moves={moves} aMark={aMark} />}
        </div>
        <div>
          <p className="why">Game {sel + 1}: {result}</p>
          <p className="note flush">{nameA} moved {rec.a_first ? "first" : "second"}. The first {rec.opening} move{rec.opening === 1 ? " was" : "s were"} chosen at random.</p>
          <div className="row">
            <button className="btn" onClick={() => setStep(Math.max(0, step - 1))} disabled={step === 0}>Previous</button>
            <button className="btn" onClick={() => { if (step >= rec.moves.length) setStep(0); setPlaying((p) => !p); }}>{playing ? "Pause" : step >= rec.moves.length ? "Replay" : "Play"}</button>
            <button className="btn" onClick={() => setStep(Math.min(rec.moves.length, step + 1))} disabled={step >= rec.moves.length}>Next</button>
          </div>
          <input className="range" type="range" min={0} max={rec.moves.length} value={step} onChange={(e) => { setPlaying(false); setStep(Number(e.target.value)); }} aria-label="Move" />
          <h3>Moves</h3>
          <div className="movelist">
            {rec.moves.map((m, i) => (
              <button key={i} className={`mv ${aMoved(i) ? "pa" : "pb"} ${i < rec.opening ? "rand" : ""} ${i + 1 === step ? "on" : ""}`} onClick={() => { setPlaying(false); setStep(i + 1); }}
                title={`${aMoved(i) ? nameA : nameB}${i < rec.opening ? " (random opening)" : ""}`}>{i + 1}. {where(m)}</button>
            ))}
          </div>
        </div>
      </div>
    </section>
  );
}
