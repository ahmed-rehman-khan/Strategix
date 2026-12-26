import { useEffect, useRef, useState } from "react";
import { askCoach, recordGame, tttMove, type Agent, type CoachResult, type Level, type MoveLog, type MoveResult, type Version } from "../api";
import { Mark } from "../components/Mark";
import { addDecision, clearDecisions } from "../decisions";
import { REASONS } from "../reasons";
import { setReplayTarget } from "../replayTarget";
import { Seg } from "../components/Seg";
import { useSettings } from "../settings";
import { AdaptiveNote, useAdaptive } from "../components/AdaptiveNote";
import { CoachCard } from "../components/Coach";
import { useNotice } from "../components/Notice";

const LINES = [[0, 1, 2], [3, 4, 5], [6, 7, 8], [0, 3, 6], [1, 4, 7], [2, 5, 8], [0, 4, 8], [2, 4, 6]];
const LEVELS: { id: Level; label: string }[] = [
  { id: "easy", label: "Easy" }, { id: "medium", label: "Medium" }, { id: "hard", label: "Hard" }, { id: "adaptive", label: "Adaptive" },
];
const NOTES: Record<Level, string> = {
  easy: "Sees an immediate win but not a threat, and plays a random move half the time. Beatable.",
  medium: "Looks three moves ahead and slips up now and then. A fair game.",
  hard: "Searches the whole game and never makes a mistake. The best you can do is draw.",
  adaptive: "",
};
const AGENTS: { id: Agent; label: string }[] = [
  { id: "search", label: "Search AI" }, { id: "learner", label: "Learning AI" }, { id: "reflex", label: "Reflex AI" },
];
const VERSIONS: { id: Version; label: string }[] = [
  { id: "v1", label: "v1" }, { id: "v2", label: "v2" }, { id: "v3", label: "v3" },
];
const VERSION_NOTES: Record<Version, string> = {
  v1: "Trained on 300 self-play games. It has barely started learning.",
  v2: "Trained on 5,000 self-play games. It plays sensibly but still falls for traps.",
  v3: "Trained on 100,000 self-play games. It has learned never to lose.",
};
const EMPTY = Array<number>(9).fill(0);
const ERROR = "The engine did not respond. Check your connection, then retry.";

function findWinner(b: number[]) {
  for (const [a, c, d] of LINES) if (b[a] && b[a] === b[c] && b[a] === b[d]) return { mark: b[a], line: [a, c, d] };
  return null;
}

export default function TicTacToe() {
  const [board, setBoard] = useState<number[]>(EMPTY);
  const [human, setHuman] = useState<1 | 2>(1);
  const [level, setLevel] = useState<Level>("medium");
  const [agent, setAgent] = useState<Agent>("search");
  const [version, setVersion] = useState<Version>("v3");
  const [busy, setBusy] = useState(false);
  const notice = useNotice();
  const [info, setInfo] = useState<MoveResult | null>(null);
  const [hint, setHint] = useState<number | null>(null);
  const [error, setError] = useState("");
  const [dismissed, setDismissed] = useState(false);
  const [moves, setMoves] = useState<MoveLog[]>([]);
  const [coach, setCoach] = useState<CoachResult | null>(null);
  const [coachError, setCoachError] = useState("");
  const [coaching, setCoaching] = useState(false);
  const gen = useRef(0);
  const recorded = useRef(false);
  const { s: settings } = useSettings();
  const { adaptive, failed: adaptiveFailed, refresh: refreshAdaptive, challenge } = useAdaptive("tictactoe", agent === "search" && level === "adaptive");

  const ai = human === 1 ? 2 : 1;
  const win = findWinner(board);
  const over = !!win || board.every(Boolean);
  const humanTurn = (board.filter((v) => v === 1).length === board.filter((v) => v === 2).length ? 1 : 2) === human;

  const label = agent === "search" ? (level === "adaptive" ? `Search AI · adaptive ${Math.round(challenge ?? 50)}` : `Search AI · ${level}`) : agent === "learner" ? `Learning AI · ${version}` : "Reflex AI";

  const [savedId, setSavedId] = useState<string | null>(null);
  const [saveFailed, setSaveFailed] = useState(false);
  const save = () => {
    recorded.current = true;
    setSaveFailed(false);
    recordGame({ agent, label, human_mark: human, moves }).then((s) => { setSavedId(s.id); clearDecisions(); }).catch(() => { recorded.current = false; setSaveFailed(true); });
  };
  useEffect(() => { if (over && !recorded.current && moves.length > 0) save(); }, [over, moves]);
  const goAnalyse = () => {
    if (!savedId) return;
    setReplayTarget({ id: savedId, analyse: true });
    window.location.hash = "#/history";
  };

  async function aiTurn(b: number[], aiMark: number) {
    const id = ++gen.current;
    setBusy(true); setError(""); setHint(null);
    try {
      const [res] = await Promise.all([tttMove(b, { agent, level, version, challenge: level === "adaptive" ? challenge : undefined }), new Promise<void>((r) => setTimeout(r, 350))]);
      if (id !== gen.current) return;
      setInfo(res);
      addDecision({
        agent: label,
        board: b, aiMark, result: res,
      });
      setBoard(b.map((v, i) => (i === res.move ? aiMark : v)));
      setMoves((m) => [...m, { cell: res.move, by: "ai", value: res.value, reason: res.reason, nodes: res.nodes, time_ms: res.time_ms, scores: res.scores }]);
    } catch {
      if (id === gen.current) setError(ERROR);
    } finally {
      if (id === gen.current) setBusy(false);
    }
  }

  function newGame(mark: 1 | 2 = human) {
    gen.current++;
    setBoard(EMPTY); setInfo(null); setHint(null); setError(""); setDismissed(false); setBusy(false);
    setCoach(null); setCoachError(""); setCoaching(false);
    setMoves([]); recorded.current = false; clearDecisions(); setSavedId(null); setSaveFailed(false);
    refreshAdaptive();
    if (mark === 2) void aiTurn(EMPTY, 1);
  }

  function play(i: number) {
    if (busy || over || board[i] || !humanTurn) return;
    const next = board.map((v, k) => (k === i ? human : v));
    setBoard(next); setHint(null); setDismissed(false); setCoach(null); setCoachError("");
    setMoves((m) => [...m, { cell: i, by: "human", ...(coach ? { reason: "coached" } : {}) }]);
    if (!findWinner(next) && next.some((v) => !v)) void aiTurn(next, ai);
  }

  async function getCoach() {
    if (busy || over || !humanTurn) return;
    const id = gen.current;
    setBusy(true); setCoaching(true); setCoachError("");
    try {
      const res = await askCoach("tictactoe", moves.map((m) => m.cell), human === 1);
      if (id === gen.current) { setCoach(res); setHint(res.hint); }
    } catch { if (id === gen.current) setCoachError("The coach did not respond. Check your connection, then ask again."); }
    finally { if (id === gen.current) { setBusy(false); setCoaching(false); } }
  }

  const status = over
    ? win ? (win.mark === human ? "You won" : "The AI won") : "Draw"
    : coaching ? "The coach is looking at the position…" : busy ? "The AI is thinking…" : humanTurn ? "Your move" : "Waiting for the engine";

  return (
    <>
      <h1>Tic-Tac-Toe</h1>
      <p className="sub" aria-live="polite">{status}</p>
      <div className="play">
        <div className="stage">
          <div className="board" role="grid" aria-label="Tic-Tac-Toe board">
            {board.map((v, i) => {
              const cls = ["cell", hint === i ? "hint" : "", win?.line.includes(i) ? `win ${win.mark === human ? "h" : "a"}` : ""].join(" ");
              return (
                <button key={i} className={cls} onClick={() => (over ? notice.show("The game is over. Start a new game to play again.") : busy ? notice.show("Wait for the AI's move.") : play(i))}
                  disabled={!!v} aria-disabled={busy || over || undefined}
                  aria-label={`Row ${Math.floor(i / 3) + 1}, column ${(i % 3) + 1}, ${v === 0 ? "empty" : v === 1 ? "X" : "O"}`}>
                  {v !== 0 && <Mark mark={v} mine={v === human} />}
                </button>
              );
            })}
          </div>
          {notice.node}
        </div>

        <div className="side-cards">
          <section className="card">
            <h2>Opponent</h2>
            <Seg label="Opponent type" value={agent} options={AGENTS} onChange={setAgent} />
            {agent === "search" && (
              <>
                <Seg label="Difficulty" value={level} options={LEVELS} onChange={setLevel} />
                {level === "adaptive" ? <AdaptiveNote a={adaptive} failed={adaptiveFailed} /> : <p className="note">{NOTES[level]}</p>}
              </>
            )}
            {agent === "learner" && (
              <>
                <Seg label="Model version" value={version} options={VERSIONS} onChange={setVersion} />
                <p className="note">{VERSION_NOTES[version]}</p>
              </>
            )}
            {agent === "reflex" && <p className="note">Follows fixed rules: win if it can, block if it must, then centre, corners, sides.</p>}
            <h3>You play</h3>
            <Seg label="Your mark" value={human} options={[{ id: 1, label: "X, moves first" }, { id: 2, label: "O, moves second" }]}
              onChange={(m) => { setHuman(m as 1 | 2); newGame(m as 1 | 2); }} />
            <div className="row">
              <button className="btn primary" onClick={() => newGame()}>New game</button>
              {over ? <button className="btn" onClick={goAnalyse} disabled={!savedId}>Analyse game</button> : <button className="btn" onClick={getCoach} disabled={busy || !humanTurn}>Ask the coach</button>}
            </div>
            {error && (
              <p className="err" role="alert">{error}{" "}
                {!humanTurn && <button className="link" onClick={() => void aiTurn(board, ai)}>Retry</button>}
              </p>
            )}
          </section>

          <CoachCard result={coach} error={coachError} busy={coaching} moves={moves.map((m) => m.cell)} humanFirst={human === 1} />

          {settings.aiPanel && (
            <section className="card">
              <h2>Why the AI chose its move</h2>
              {info ? (
                <>
                  <p className="why">{REASONS[info.reason] ?? REASONS.solid}</p>
                  <p className="note">Searched {info.nodes.toLocaleString()} positions in {info.time_ms} ms.</p>
                </>
              ) : (
                <p className="note">Make a move and the AI will explain its reply.</p>
              )}
            </section>
          )}
        </div>
      </div>

      {over && !dismissed && (
        <div className="scrim">
          <div className="dialog" role="dialog" aria-modal="true" aria-labelledby="res">
            <h2 id="res">{status}</h2>
            <p className="note">{win ? (win.mark === human ? "Nicely played." : "The engine found the line first.") : "Neither side could force a win."}</p>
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
