import { useEffect, useRef, useState } from "react";
import { chessMove, chessPosition, recordChess, type ChessLevel, type ChessReply, type ChessView, type MoveLog } from "../api";
import { ChessBoard } from "../components/ChessBoard";
import { Seg } from "../components/Seg";
import { setReplayTarget } from "../replayTarget";
import { useSettings } from "../settings";

const LEVELS: { id: ChessLevel; label: string }[] = [{ id: "easy", label: "Easy" }, { id: "medium", label: "Medium" }, { id: "hard", label: "Hard" }];
const NOTES: Record<ChessLevel, string> = {
  easy: "Looks one move ahead (plus any captures that follow) and plays a random move about a third of the time.",
  medium: "Looks two moves ahead plus captures, and slips up now and then.",
  hard: "Searches as deep as it can in 2 seconds, usually four or five moves with every capture sequence played out.",
};
const WHY: Record<string, string> = {
  slip: "A deliberate slip: at this level the engine sometimes plays a random move.",
  forced_win: "It has found a forced checkmate.",
  lost: "It sees that it is getting mated and is making the best of it.",
  capture: "It takes material: the search found the exchange works out in its favour.",
  promote: "It promotes a pawn.",
  check: "It gives check, the best move the search found.",
  solid: "The best move its search found: it improves its pieces without giving anything away.",
};
const ERROR = "The engine did not respond. Check your connection, then retry.";

export default function Chess() {
  const [log, setLog] = useState<MoveLog[]>([]);
  const [sans, setSans] = useState<string[]>([]);
  const [pos, setPos] = useState<ChessView | null>(null);
  const [human, setHuman] = useState<1 | 2>(1); // 1 = white
  const [level, setLevel] = useState<ChessLevel>("medium");
  const [busy, setBusy] = useState(false);
  const [info, setInfo] = useState<ChessReply | null>(null);
  const [error, setError] = useState("");
  const [resigned, setResigned] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const [savedId, setSavedId] = useState<string | null>(null);
  const [saveFailed, setSaveFailed] = useState(false);
  const gen = useRef(0);
  const recorded = useRef(false);
  const { s: settings } = useSettings();

  const humanSide = human === 1 ? 0 : 1;
  const over = !!pos?.outcome || resigned;
  const humanTurn = !!pos && pos.turn === humanSide && !over;
  const label = `Search AI · ${level}`;
  const last = log.length ? { from: Math.floor(log[log.length - 1].cell / 64) % 64, to: log[log.length - 1].cell % 64 } : null;

  const aiTurn = async (list: MoveLog[], g: number) => {
    setBusy(true); setError("");
    try {
      const r = await chessMove(list.map((m) => m.cell), level);
      if (g !== gen.current) return;
      setLog([...list, { cell: r.move, by: "ai", value: r.value, reason: r.reason, nodes: r.nodes, time_ms: r.time_ms }]);
      setSans((s) => [...s, r.san]);
      setPos(r.position);
      setInfo(r);
    } catch {
      if (g === gen.current) setError(ERROR);
    } finally {
      if (g === gen.current) setBusy(false);
    }
  };

  const newGame = (mark: 1 | 2 = human) => {
    const g = ++gen.current;
    setLog([]); setSans([]); setInfo(null); setError(""); setResigned(false); setConfirm(false);
    setSavedId(null); setSaveFailed(false); recorded.current = false;
    setPos(null);
    chessPosition([]).then((p) => {
      if (g !== gen.current) return;
      setPos(p);
      if (mark === 2) void aiTurn([], g);
    }).catch(() => setError(ERROR));
  };
  useEffect(() => { newGame(); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const play = (m: number) => {
    if (!pos || !humanTurn || busy) return;
    const san = pos.legal.find((x) => x.move === m)?.san ?? "";
    const list: MoveLog[] = [...log, { cell: m, by: "human" }];
    const g = gen.current;
    setLog(list);
    setSans((s) => [...s, san]);
    setBusy(true);
    chessPosition(list.map((x) => x.cell)).then((p) => {
      if (g !== gen.current) return;
      setPos(p);
      if (p.outcome) setBusy(false); else void aiTurn(list, g);
    }).catch(() => { if (g === gen.current) { setError(ERROR); setBusy(false); } });
  };

  const save = () => {
    recorded.current = true;
    setSaveFailed(false);
    recordChess({ agent: "search", label, human_mark: human, moves: log, ...(resigned ? { resigned: true } : {}) })
      .then((s) => setSavedId(s.id)).catch(() => { recorded.current = false; setSaveFailed(true); });
  };
  useEffect(() => { if (over && !recorded.current && log.length > 0) save(); }, [over, log]); // eslint-disable-line react-hooks/exhaustive-deps

  const result = resigned ? "You resigned" : pos?.outcome
    ? pos.outcome.winner === null ? pos.outcome.text : pos.outcome.winner === humanSide ? "Checkmate. You won" : "Checkmate. The engine won"
    : null;
  const status = result ?? (!pos ? "Setting up the board…" : busy ? "The engine is thinking…" : humanTurn ? (pos.check ? "Your move: you are in check" : "Your move") : "Waiting for the engine");
  const pairs = Array.from({ length: Math.ceil(sans.length / 2) }, (_, i) => [sans[2 * i], sans[2 * i + 1]]);

  return (
    <>
      <h1>Chess</h1>
      <p className="sub" aria-live="polite">{status}</p>
      <div className="play c4play chess-play">
        <div className="stage">
          {pos ? <ChessBoard board={pos.board} mine={human === 1 ? 1 : -1} legal={humanTurn && !busy ? pos.legal : []} onMove={play} last={last} check={pos.check} turn={pos.turn} />
            : <div className="chess skeleton" aria-busy="true" />}
        </div>
        <div className="side-cards">
          <section className="card">
            <h2>Opponent</h2>
            <Seg label="Difficulty" value={level} options={LEVELS} onChange={setLevel} />
            <p className="note">{NOTES[level]}</p>
            <h3>You play</h3>
            <Seg label="Your colour" value={human} options={[{ id: 1, label: "White, moves first" }, { id: 2, label: "Black" }]}
              onChange={(m) => { setHuman(m as 1 | 2); newGame(m as 1 | 2); }} />
            <div className="row">
              <button className="btn primary" onClick={() => newGame()}>New game</button>
              {over ? <button className="btn" disabled={!savedId} onClick={() => { if (savedId) { setReplayTarget({ id: savedId }); window.location.hash = "#/history"; } }}>Replay game</button>
                : confirm ? <><button className="btn danger" onClick={() => { setResigned(true); setConfirm(false); }}>Yes, resign</button><button className="btn" onClick={() => setConfirm(false)}>Keep playing</button></>
                  : <button className="btn" onClick={() => setConfirm(true)} disabled={log.length === 0}>Resign</button>}
            </div>
            {saveFailed && <p className="err" role="alert">Could not save the game. <button className="link" onClick={save}>Try again</button></p>}
            {error && <p className="err" role="alert">{error} {!humanTurn && !over && <button className="link" onClick={() => void aiTurn(log, gen.current)}>Retry</button>}</p>}
          </section>
          <section className="card">
            <h2>Moves <span className="chip">You: {human === 1 ? "White" : "Black"}</span></h2>
            {pairs.length === 0 ? <p className="note flush">{human === 1 ? "You have white: make the first move." : "The engine has white and moves first."}</p> : (
              <ol className="san-list">{pairs.map(([w, b], i) => <li key={i}><span>{w}</span><span>{b ?? ""}</span></li>)}</ol>
            )}
          </section>
          {settings.aiPanel && (
            <section className="card">
              <h2>Why the engine chose its move</h2>
              {info ? (
                <>
                  <p className="why"><b>{info.san}</b>. {WHY[info.reason] ?? WHY.solid}</p>
                  <p className="note">Searched {info.nodes.toLocaleString()} positions to depth {info.depth} in {Math.round(info.time_ms)} ms · {Math.abs(info.value) >= 99_000 ? "checkmate found" : `evaluation ${(info.value / 100).toFixed(2)} pawns for the engine`}.</p>
                </>
              ) : <p className="note">Make a move and the engine will explain its reply.</p>}
            </section>
          )}
        </div>
      </div>
    </>
  );
}
