import { useEffect, useRef, useState } from "react";
import { chessMove, chessPosition, recordChess, type ChessLevel, type ChessReply, type ChessView, type MoveLog } from "../api";
import { ChessBoard } from "../components/ChessBoard";
import { ChessPiece } from "../components/ChessPiece";
import { useNotice } from "../components/Notice";
import { Seg } from "../components/Seg";
import { setReplayTarget } from "../replayTarget";
import { useSettings } from "../settings";
import { playSound } from "../sound";

const LEVELS: { id: ChessLevel; label: string }[] = [{ id: "easy", label: "Easy" }, { id: "medium", label: "Medium" }, { id: "hard", label: "Hard" }];
const NOTES: Record<ChessLevel, string> = {
  easy: "Looks one move ahead (plus any captures that follow) and plays a random move about a third of the time. Takebacks allowed.",
  medium: "Looks two moves ahead plus captures, and slips up now and then. Takebacks allowed.",
  hard: "Searches as deep as it can in 2 seconds, usually four or five moves with every capture sequence played out. No takebacks.",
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
const WHY_END: Record<string, string> = {
  stalemate: "The side to move has no legal move but is not in check.",
  material: "Neither side has enough pieces left to checkmate.",
  repetition: "The same position appeared three times.",
  fifty: "Fifty moves each without a capture or a pawn move.",
};
const ERROR = "The engine did not respond. Check your connection, then retry.";
const ENGINE_PAUSE_MS = 350; // the engine's reply never lands before your own move has finished sliding
const START: Record<number, number> = { 1: 8, 2: 2, 3: 2, 4: 2, 5: 1 };
const WORTH: Record<number, number> = { 1: 1, 2: 3, 3: 3, 4: 5, 5: 9 };
const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));

/** Pieces each colour has lost (promotions can make this negative; those are shown as none) and the material balance. */
function captured(board: number[]) {
  const lost = (sign: 1 | -1) => [5, 4, 3, 2, 1].flatMap((k) => Array(Math.max(0, START[k] - board.filter((v) => v === sign * k).length)).fill(k) as number[]);
  const material = (sign: 1 | -1) => board.reduce((t, v) => t + (Math.sign(v) === sign ? WORTH[Math.abs(v)] ?? 0 : 0), 0);
  return { white: lost(1), black: lost(-1), diff: material(1) - material(-1) };
}

type Pending = { kind: "level"; value: ChessLevel } | { kind: "colour"; value: 1 | 2 };

export default function Chess() {
  const [log, setLog] = useState<MoveLog[]>([]);
  const [sans, setSans] = useState<string[]>([]);
  const [pos, setPos] = useState<ChessView | null>(null);
  const [human, setHuman] = useState<1 | 2>(1); // 1 = white
  const [level, setLevel] = useState<ChessLevel>("medium");
  const [busy, setBusy] = useState(false);
  const [info, setInfo] = useState<ChessReply | null>(null);
  const [error, setError] = useState<"" | "engine" | "start">("");
  const [resigned, setResigned] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const [pending, setPending] = useState<Pending | null>(null);
  const [hideCard, setHideCard] = useState(false);
  const [savedId, setSavedId] = useState<string | null>(null);
  const [saveFailed, setSaveFailed] = useState(false);
  const gen = useRef(0);
  const levelRef = useRef<ChessLevel>("medium"); // read by aiTurn, so a level change applies at once
  const recorded = useRef(false);
  const listEnd = useRef<HTMLOListElement>(null);
  const { s: settings } = useSettings();
  const notice = useNotice();

  const humanSide = human === 1 ? 0 : 1;
  const over = !!pos?.outcome || resigned;
  const humanTurn = !!pos && pos.turn === humanSide && !over;
  const label = `Search AI · ${level}`;
  const lastMove = log.length ? log[log.length - 1].cell : null;
  const last = lastMove !== null ? { from: Math.floor(lastMove / 64) % 64, to: lastMove % 64 } : null;
  const canTakeBack = level !== "hard" && !over && !busy && log.some((m) => m.by === "human");

  const sound = (san: string, end = false) => { if (settings.sound) playSound(end ? "end" : san.includes("x") ? "capture" : "move"); };

  const aiTurn = async (list: MoveLog[], g: number) => {
    setBusy(true); setError("");
    try {
      const [r] = await Promise.all([chessMove(list.map((m) => m.cell), levelRef.current), wait(ENGINE_PAUSE_MS)]);
      if (g !== gen.current) return;
      setLog([...list, { cell: r.move, by: "ai", value: r.value, reason: r.reason, nodes: r.nodes, time_ms: r.time_ms }]);
      setSans((s) => [...s, r.san]);
      setPos(r.position);
      setInfo(r);
      sound(r.san, !!r.position.outcome);
    } catch {
      if (g === gen.current) setError("engine");
    } finally {
      if (g === gen.current) setBusy(false);
    }
  };

  const newGame = (mark: 1 | 2 = human) => {
    const g = ++gen.current;
    setLog([]); setSans([]); setInfo(null); setError(""); setResigned(false); setConfirm(false); setPending(null); setHideCard(false);
    setSavedId(null); setSaveFailed(false); recorded.current = false;
    setPos(null);
    chessPosition([]).then((p) => {
      if (g !== gen.current) return;
      setPos(p);
      if (mark === 2) void aiTurn([], g);
    }).catch(() => { if (g === gen.current) setError("start"); });
  };
  useEffect(() => { newGame(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { listEnd.current?.lastElementChild?.scrollIntoView({ block: "nearest" }); }, [sans]);

  const play = (m: number) => {
    if (!pos || !humanTurn || busy) return;
    const san = pos.legal.find((x) => x.move === m)?.san ?? "";
    const list: MoveLog[] = [...log, { cell: m, by: "human" }];
    const g = gen.current;
    setLog(list);
    setSans((s) => [...s, san]);
    setBusy(true);
    sound(san, san.endsWith("#"));
    chessPosition(list.map((x) => x.cell)).then((p) => {
      if (g !== gen.current) return;
      setPos(p);
      if (p.outcome) setBusy(false); else void aiTurn(list, g);
    }).catch(() => { if (g === gen.current) { setError("engine"); setBusy(false); } });
  };

  // Take back your last move and the engine's reply to it (Easy and Medium only).
  const takeBack = () => {
    let cut = log.length;
    while (cut > 0 && log[cut - 1].by === "ai") cut--;
    cut--; // your own move
    if (cut < 0) return;
    const list = log.slice(0, cut);
    const g = ++gen.current;
    setBusy(true); setError("");
    chessPosition(list.map((x) => x.cell)).then((p) => {
      if (g !== gen.current) return;
      setLog(list); setSans((s) => s.slice(0, cut)); setPos(p); setInfo(null);
      notice.show("Move taken back");
    }).catch(() => { if (g === gen.current) setError("engine"); }).finally(() => { if (g === gen.current) setBusy(false); });
  };

  const blocked = () => {
    if (over) notice.show("The game is over. Start a new game, or replay this one from History.");
    else if (busy) notice.show("Wait for the engine's move.");
    else if (error) notice.show("The engine did not reply. Press Retry below.");
  };

  // Changing difficulty or colour restarts the game, so ask first once moves have been made.
  const change = (c: Pending) => {
    if (log.length > 0 && !over) { setPending(c); return; }
    apply(c);
  };
  const apply = (c: Pending) => {
    if (c.kind === "level") { setLevel(c.value); levelRef.current = c.value; newGame(human); }
    else { setHuman(c.value); newGame(c.value); }
  };

  const save = () => {
    recorded.current = true;
    setSaveFailed(false);
    recordChess({ agent: "search", label, human_mark: human, moves: log, ...(resigned ? { resigned: true } : {}) })
      .then((s) => setSavedId(s.id)).catch(() => { recorded.current = false; setSaveFailed(true); });
  };
  useEffect(() => { if (over && !recorded.current && log.length > 0) save(); }, [over, log]); // eslint-disable-line react-hooks/exhaustive-deps

  const outcome = pos?.outcome ?? null;
  const won = !resigned && outcome?.winner === humanSide;
  const lostGame = resigned || (outcome !== null && outcome.winner !== null && outcome.winner !== humanSide);
  const headline = resigned ? "You resigned" : !outcome ? "" : outcome.winner === null ? (outcome.reason === "stalemate" ? "Stalemate" : "Draw")
    : won ? "Checkmate. You won" : "Checkmate. The engine won";
  const detail = resigned ? "The engine takes the game." : !outcome ? "" : outcome.winner === null ? WHY_END[outcome.reason] ?? outcome.text
    : won ? "The engine's king is in check and has no way out." : "Your king is in check and has no way out.";
  const mated = outcome?.reason === "checkmate" && pos ? pos.board.indexOf(pos.turn === 0 ? 6 : -6) : null;

  const status = over ? `${headline}. ${detail}` : !pos ? (error ? "Could not reach the engine." : "Setting up the board…")
    : busy ? "The engine is thinking…" : humanTurn ? (pos.check ? "Your move: you are in check" : "Your move") : "Waiting for the engine";
  const pairs = Array.from({ length: Math.ceil(sans.length / 2) }, (_, i) => [sans[2 * i], sans[2 * i + 1]]);
  const caps = pos ? captured(pos.board) : null;
  const mine = human === 1 ? 1 : -1;
  const tray = (colour: 1 | -1) => {
    if (!caps) return null;
    const pieces = colour === 1 ? caps.black : caps.white; // pieces this colour has taken
    const lead = colour * caps.diff;
    return (
      <div className="captured" aria-label={`${colour === 1 ? "White" : "Black"} has taken ${pieces.length} pieces`}>
        {pieces.map((k, i) => <ChessPiece key={i} kind={k} white={colour !== 1} />)}
        {lead > 0 && <b>+{lead}</b>}
      </div>
    );
  };

  const card = over && !hideCard && (
    <div className={`result-card ${won ? "win" : lostGame ? "loss" : ""}`} role="dialog" aria-labelledby="result-h">
      <h2 id="result-h">{headline}</h2>
      <p>{detail}</p>
      <div className="row">
        <button className="btn primary" onClick={() => newGame()}>New game</button>
        <button className="btn" disabled={!savedId} onClick={() => { if (savedId) { setReplayTarget({ id: savedId }); window.location.hash = "#/history"; } }}>Replay</button>
        <button className="btn" onClick={() => setHideCard(true)}>View board</button>
      </div>
      {!savedId && !saveFailed && <p className="note flush">Saving to History…</p>}
    </div>
  );

  return (
    <>
      <h1>Chess</h1>
      <p className="sub" aria-live="polite">{status}</p>
      <div className="play c4play chess-play">
        <div className="stage">
          {tray(mine === 1 ? -1 : 1)}
          {pos ? (
            <ChessBoard board={pos.board} mine={mine} legal={humanTurn && !busy ? pos.legal : []} onMove={play} onBlocked={blocked}
              last={last} check={pos.check} turn={pos.turn} mated={mated}
              thinking={busy && !humanTurn && !over ? "Engine thinking…" : null} overlay={card} />
          ) : <div className="chess skeleton" aria-busy="true" />}
          {tray(mine)}
          {notice.node}
          {error && (
            <p className="err" role="alert">
              {error === "start" ? "Could not reach the engine to set up the board." : ERROR}{" "}
              <button className="link" onClick={() => (error === "start" || !pos ? newGame() : !humanTurn ? void aiTurn(log, gen.current) : setError(""))}>Retry</button>
            </p>
          )}
        </div>
        <div className="side-cards">
          <section className="card">
            <h2>Opponent</h2>
            <Seg label="Difficulty" value={level} options={LEVELS} onChange={(v) => change({ kind: "level", value: v })} />
            <p className="note">{NOTES[level]}</p>
            <h3>You play</h3>
            <Seg label="Your colour" value={human} options={[{ id: 1, label: "White, moves first" }, { id: 2, label: "Black" }]}
              onChange={(m) => change({ kind: "colour", value: m as 1 | 2 })} />
            {pending && (
              <div className="confirm-row reveal" role="alertdialog" aria-label="Start a new game?">
                <p>This starts a new game. Continue?</p>
                <div className="row">
                  <button className="btn primary" onClick={() => apply(pending)}>Start new game</button>
                  <button className="btn" onClick={() => setPending(null)}>Keep playing</button>
                </div>
              </div>
            )}
            <div className="row">
              <button className="btn primary" onClick={() => newGame()}>New game</button>
              {level !== "hard" && !over && <button className="btn" onClick={takeBack} disabled={!canTakeBack}>Take back</button>}
              {over ? <button className="btn" disabled={!savedId} onClick={() => { if (savedId) { setReplayTarget({ id: savedId }); window.location.hash = "#/history"; } }}>Replay game</button>
                : confirm ? <><button className="btn danger" onClick={() => { setResigned(true); setConfirm(false); sound("", true); }}>Yes, resign</button><button className="btn" onClick={() => setConfirm(false)}>Keep playing</button></>
                  : <button className="btn" onClick={() => setConfirm(true)} disabled={log.length === 0}>Resign</button>}
            </div>
            {saveFailed && <p className="err" role="alert">Could not save the game. <button className="link" onClick={save}>Try again</button></p>}
          </section>
          <section className="card">
            <h2>Moves <span className="chip">You: {human === 1 ? "White" : "Black"}</span></h2>
            {pairs.length === 0 ? <p className="note flush">{human === 1 ? "You have white: make the first move." : "The engine has white and moves first."}</p> : (
              <ol className="san-list" ref={listEnd}>{pairs.map(([w, b], i) => (
                <li key={i}>
                  <span className={2 * i === sans.length - 1 ? "latest" : ""}>{w}</span>
                  <span className={2 * i + 1 === sans.length - 1 ? "latest" : ""}>{b ?? ""}</span>
                </li>
              ))}</ol>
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
