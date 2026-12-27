import { useEffect, useRef, useState } from "react";
import { askCoach, c4Move, recordC4, type C4Result, type CoachResult, type Evaluation, type Level, type MoveLog } from "../api";
import { buildGrid, C4Board, findFour, ROWS } from "../components/C4Board";
import { Seg } from "../components/Seg";
import { MoveWhy } from "../components/MoveWhy";
import { setReplayTarget } from "../replayTarget";
import { useSettings } from "../settings";
import { AdaptiveNote, useAdaptive } from "../components/AdaptiveNote";
import { CoachCard } from "../components/Coach";
import { useNotice } from "../components/Notice";

const LEVELS: { id: Level; label: string }[] = [
  { id: "easy", label: "Easy" }, { id: "medium", label: "Medium" }, { id: "hard", label: "Hard" }, { id: "adaptive", label: "Adaptive" },
];
const NOTES: Record<Level, string> = {
  easy: "Looks two moves ahead and plays a random move about a third of the time.",
  medium: "Looks four moves ahead and slips up now and then.",
  hard: "Searches as deep as it can in 1.5 seconds, usually nine or ten moves. Expect a tough game.",
  adaptive: "",
};
const EVALS: { id: Evaluation; label: string }[] = [{ id: "hand", label: "Hand-written" }, { id: "learned", label: "With learned correction" }];
const EVAL_NOTES: Record<Evaluation, string> = {
  hand: "Scores positions with rules written by hand: open lines of two and three discs, and the centre column.",
  learned: "Adds a small correction learned offline from 67,557 perfect-play positions and 6,000 self-play games. About as strong as the hand-written scoring; the ML Lab has the evidence.",
};
const ERROR = "The engine did not respond. Check your connection, then retry.";

export default function ConnectFour() {
  const [log, setLog] = useState<MoveLog[]>([]);
  const [human, setHuman] = useState<1 | 2>(1);
  const [level, setLevel] = useState<Level>("medium");
  const [evaluation, setEvaluation] = useState<Evaluation>("hand");
  const { adaptive, failed: adaptiveFailed, refresh: refreshAdaptive, challenge } = useAdaptive("connect4", level === "adaptive");
  const [busy, setBusy] = useState(false);
  const notice = useNotice();
  const [info, setInfo] = useState<C4Result | null>(null);
  const [hint, setHint] = useState<number | null>(null);
  const [error, setError] = useState("");
  const [dismissed, setDismissed] = useState(false);
  const [coach, setCoach] = useState<CoachResult | null>(null);
  const [coachError, setCoachError] = useState("");
  const [coaching, setCoaching] = useState(false);
  const gen = useRef(0);
  const recorded = useRef(false);
  const { s: settings } = useSettings();

  const moves = log.map((m) => m.cell);
  const grid = buildGrid(moves);
  const four = findFour(grid);
  const over = !!four || moves.length === 42;
  const humanTurn = (moves.length % 2 === 0 ? 1 : 2) === human;
  const label = `Search AI · ${level === "adaptive" ? `adaptive ${Math.round(challenge ?? 50)}` : level}${evaluation === "learned" ? " · learned eval" : ""}`;

  const [savedId, setSavedId] = useState<string | null>(null);
  const [saveFailed, setSaveFailed] = useState(false);
  const save = () => {
    recorded.current = true;
    setSaveFailed(false);
    recordC4({ agent: "search", label, human_mark: human, moves: log }).then((s) => { setSavedId(s.id); }).catch(() => { recorded.current = false; setSaveFailed(true); });
  };
  useEffect(() => { if (over && !recorded.current && log.length > 0) save(); }, [over, log]);
  const goAnalyse = () => {
    if (!savedId) return;
    setReplayTarget({ id: savedId, analyse: true });
    window.location.hash = "#/history";
  };

  async function aiTurn(current: MoveLog[]) {
    const id = ++gen.current;
    setBusy(true); setError(""); setHint(null);
    try {
      const [res] = await Promise.all([c4Move(current.map((m) => m.cell), level, evaluation, level === "adaptive" ? challenge : undefined), new Promise<void>((r) => setTimeout(r, 300))]);
      if (id !== gen.current) return;
      setInfo(res);
      setLog([...current, { cell: res.move, by: "ai", value: res.value, reason: res.reason, nodes: res.nodes, time_ms: res.time_ms }]);
    } catch {
      if (id === gen.current) setError(ERROR);
    } finally {
      if (id === gen.current) setBusy(false);
    }
  }

  function newGame(mark: 1 | 2 = human) {
    gen.current++;
    setLog([]); setInfo(null); setHint(null); setError(""); setDismissed(false); setBusy(false);
    setCoach(null); setCoachError(""); setCoaching(false);
    recorded.current = false; setSavedId(null); setSaveFailed(false);
    refreshAdaptive();
    if (mark === 2) void aiTurn([]);
  }

  function play(c: number) {
    if (busy || over || !humanTurn || grid[ROWS - 1][c] !== 0) return;
    const next: MoveLog[] = [...log, { cell: c, by: "human", ...(coach ? { reason: "coached" } : {}) }];
    setLog(next); setHint(null); setDismissed(false); setCoach(null); setCoachError("");
    if (!findFour(buildGrid(next.map((m) => m.cell))) && next.length < 42) void aiTurn(next);
  }

  async function getCoach() {
    if (busy || over || !humanTurn) return;
    const id = gen.current;
    setBusy(true); setCoaching(true); setCoachError("");
    try {
      const res = await askCoach("connect4", moves, human === 1);
      if (id === gen.current) { setCoach(res); setHint(res.hint); }
    } catch { if (id === gen.current) setCoachError("The coach did not respond. Check your connection, then ask again."); }
    finally { if (id === gen.current) { setBusy(false); setCoaching(false); } }
  }

  const status = over
    ? four ? (four.mark === human ? "You won" : "The AI won") : "Draw"
    : coaching ? "The coach is looking at the position…" : busy ? "The AI is thinking…" : humanTurn ? "Your move" : "Waiting for the engine";

  return (
    <>
      <h1>Connect Four</h1>
      <p className="sub" aria-live="polite">{status}</p>
      <div className="play c4play">
        <div className="stage">
          <C4Board grid={grid} mine={human} onColumn={play} disabled={busy || over || !humanTurn} win={four?.cells} hint={hint}
            onBlocked={() => notice.show(over ? "The game is over. Start a new game to play again." : "Wait for the AI's move.")} />
          {notice.node}
        </div>
        <div className="side-cards">
          <section className="card">
            <h2>Opponent</h2>
            <Seg label="Difficulty" value={level} options={LEVELS} onChange={setLevel} />
            {level === "adaptive" ? <AdaptiveNote a={adaptive} failed={adaptiveFailed} /> : <p className="note">{NOTES[level]}</p>}
            <h3>Evaluation</h3>
            <Seg label="Evaluation" value={evaluation} options={EVALS} onChange={setEvaluation} />
            <p className="note">{EVAL_NOTES[evaluation]}</p>
            <h3>You play</h3>
            <Seg label="Turn order" value={human} options={[{ id: 1, label: "First" }, { id: 2, label: "Second" }]}
              onChange={(m) => { setHuman(m as 1 | 2); newGame(m as 1 | 2); }} />
            <div className="row">
              <button className="btn primary" onClick={() => newGame()}>New game</button>
              {over ? <button className="btn" onClick={goAnalyse} disabled={!savedId}>Analyse game</button> : <button className="btn" onClick={getCoach} disabled={busy || !humanTurn}>Ask the coach</button>}
            </div>
            {error && (
              <p className="err" role="alert">{error}{" "}
                {!humanTurn && <button className="link" onClick={() => void aiTurn(log)}>Retry</button>}
              </p>
            )}
          </section>
          <CoachCard result={coach} error={coachError} busy={coaching} moves={moves} humanFirst={human === 1} />
          {settings.aiPanel && (
            <section className="card">
              <h2>Why the AI chose its move</h2>
              {info ? (
                <>
                  <MoveWhy reason={info.reason} facts={info.facts} />
                  <p className="note">Looked {info.depth} moves ahead, searching {info.nodes.toLocaleString()} positions in {info.time_ms} ms.</p>
                </>
              ) : <p className="note">Drop a disc and the AI will explain its reply.</p>}
            </section>
          )}
        </div>
      </div>
      {over && !dismissed && (
        <div className="scrim">
          <div className="dialog" role="dialog" aria-modal="true" aria-labelledby="res">
            <h2 id="res">{status}</h2>
            <p className="note">{four ? (four.mark === human ? "Nicely played." : "The engine found the line first.") : "The board is full."}</p>
            <div className="row">
              {savedId ? <button className="btn primary" onClick={goAnalyse}>Analyse game</button>
                : saveFailed ? <button className="btn primary" onClick={save}>Retry saving</button>
                : <button className="btn primary loading" disabled>Saving game…</button>}
              <button className="btn" onClick={() => newGame()}>Play again</button>
              <button className="btn" onClick={() => setDismissed(true)}>Review board</button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
