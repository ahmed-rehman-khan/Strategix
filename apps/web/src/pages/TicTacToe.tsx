import { useRef, useState } from "react";
import { tttMove, type Level, type MoveResult } from "../api";
import { Seg } from "../components/Seg";
import { useSettings } from "../settings";

const LINES = [[0, 1, 2], [3, 4, 5], [6, 7, 8], [0, 3, 6], [1, 4, 7], [2, 5, 8], [0, 4, 8], [2, 4, 6]];
const LEVELS: { id: Level; label: string }[] = [
  { id: "beginner", label: "Beginner" }, { id: "easy", label: "Easy" }, { id: "medium", label: "Medium" },
  { id: "hard", label: "Hard" }, { id: "master", label: "Master" },
];
const NOTES: Record<Level, string> = {
  beginner: "Looks one move ahead and plays at random most of the time.",
  easy: "Sees immediate wins and threats, but often plays a random move.",
  medium: "Looks three moves ahead and slips up now and then.",
  hard: "Looks four moves ahead and rarely makes a mistake.",
  master: "Searches the whole game and never makes a mistake.",
};
const REASONS: Record<string, string> = {
  win: "It took the winning move.",
  block: "It blocked your winning move.",
  forced_win: "It has found a forced win and is closing it out.",
  lost: "It sees the position is lost with best play, and is playing on.",
  solid: "It chose the strongest move it could find.",
  slip: "It played a weaker move on purpose at this difficulty.",
};
const EMPTY = Array<number>(9).fill(0);
const ERROR = "The engine did not respond. Check your connection, then retry.";

function findWinner(b: number[]) {
  for (const [a, c, d] of LINES) if (b[a] && b[a] === b[c] && b[a] === b[d]) return { mark: b[a], line: [a, c, d] };
  return null;
}

function Mark({ mark, mine }: { mark: number; mine: boolean }) {
  return (
    <svg className={`mark ${mine ? "h" : "a"}`} viewBox="0 0 100 100" aria-hidden="true">
      {mark === 1 ? (
        <><path d="M24 24 76 76" pathLength={1} /><path d="M76 24 24 76" pathLength={1} /></>
      ) : (
        <circle cx="50" cy="50" r="27" pathLength={1} />
      )}
    </svg>
  );
}

export default function TicTacToe() {
  const [board, setBoard] = useState<number[]>(EMPTY);
  const [human, setHuman] = useState<1 | 2>(1);
  const [level, setLevel] = useState<Level>("hard");
  const [busy, setBusy] = useState(false);
  const [info, setInfo] = useState<MoveResult | null>(null);
  const [hint, setHint] = useState<number | null>(null);
  const [error, setError] = useState("");
  const [dismissed, setDismissed] = useState(false);
  const gen = useRef(0);
  const { s: settings } = useSettings();

  const ai = human === 1 ? 2 : 1;
  const win = findWinner(board);
  const over = !!win || board.every(Boolean);
  const humanTurn = (board.filter((v) => v === 1).length === board.filter((v) => v === 2).length ? 1 : 2) === human;

  async function aiTurn(b: number[], aiMark: number) {
    const id = ++gen.current;
    setBusy(true); setError(""); setHint(null);
    try {
      const [res] = await Promise.all([tttMove(b, level), new Promise<void>((r) => setTimeout(r, 350))]);
      if (id !== gen.current) return;
      setInfo(res);
      setBoard(b.map((v, i) => (i === res.move ? aiMark : v)));
    } catch {
      if (id === gen.current) setError(ERROR);
    } finally {
      if (id === gen.current) setBusy(false);
    }
  }

  function newGame(mark: 1 | 2 = human) {
    gen.current++;
    setBoard(EMPTY); setInfo(null); setHint(null); setError(""); setDismissed(false); setBusy(false);
    if (mark === 2) void aiTurn(EMPTY, 1);
  }

  function play(i: number) {
    if (busy || over || board[i] || !humanTurn) return;
    const next = board.map((v, k) => (k === i ? human : v));
    setBoard(next); setHint(null); setDismissed(false);
    if (!findWinner(next) && next.some((v) => !v)) void aiTurn(next, ai);
  }

  async function getHint() {
    if (busy || over || !humanTurn) return;
    setBusy(true); setError("");
    try { setHint((await tttMove(board, "master")).move); }
    catch { setError(ERROR); }
    finally { setBusy(false); }
  }

  const status = over
    ? win ? (win.mark === human ? "You won" : "The AI won") : "Draw"
    : busy ? "The AI is thinking…" : humanTurn ? "Your move" : "Waiting for the engine";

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
                <button key={i} className={cls} onClick={() => play(i)} disabled={busy || over || !!v}
                  aria-label={`Row ${Math.floor(i / 3) + 1}, column ${(i % 3) + 1}, ${v === 0 ? "empty" : v === 1 ? "X" : "O"}`}>
                  {v !== 0 && <Mark mark={v} mine={v === human} />}
                </button>
              );
            })}
          </div>
        </div>

        <div className="side-cards">
          <section className="card">
            <h2>Opponent</h2>
            <Seg label="Difficulty" value={level} options={LEVELS} onChange={setLevel} />
            <p className="note">{NOTES[level]}</p>
            <h3>You play</h3>
            <Seg label="Your mark" value={human} options={[{ id: 1, label: "X, moves first" }, { id: 2, label: "O, moves second" }]}
              onChange={(m) => { setHuman(m as 1 | 2); newGame(m as 1 | 2); }} />
            <div className="row">
              <button className="btn primary" onClick={() => newGame()}>New game</button>
              <button className="btn" onClick={getHint} disabled={busy || over || !humanTurn}>Show a hint</button>
            </div>
            {error && (
              <p className="err" role="alert">{error}{" "}
                {!humanTurn && <button className="link" onClick={() => void aiTurn(board, ai)}>Retry</button>}
              </p>
            )}
          </section>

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
              <button className="btn primary" onClick={() => newGame()}>Play again</button>
              <button className="btn" onClick={() => setDismissed(true)}>Review board</button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
