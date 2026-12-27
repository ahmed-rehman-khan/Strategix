import { useEffect, useState, type CSSProperties, type FormEvent } from "react";
import { cancelRoom, createRoom, fetchRoom, joinRoom, myRooms, quickMatch, type BoardEntry, type Control, type OnlineGame, type Room, type Seat, fetchLeaderboard } from "../api";
import { C4Board, buildGrid, findFour } from "../components/C4Board";
import { useNotice } from "../components/Notice";
import { Mark } from "../components/Mark";
import { ChessPiece } from "../components/ChessPiece";
import { OnlineChess } from "../components/OnlineChess";
import { Seg } from "../components/Seg";
import { usable, useRoomSocket, type Link } from "../online";
import { usePlayer } from "../session";

const GAMES: { id: OnlineGame; label: string }[] = [{ id: "tictactoe", label: "Tic-Tac-Toe" }, { id: "connect4", label: "Connect Four" }, { id: "chess", label: "Chess" }];
const NAME: Record<OnlineGame, string> = { tictactoe: "Tic-Tac-Toe", connect4: "Connect Four", chess: "Chess" };
const CONTROLS: { id: Control; label: string }[] = [{ id: "none", label: "No clock" }, { id: "1+1", label: "1 min" }, { id: "3+2", label: "3 min" }, { id: "5+3", label: "5 min" }, { id: "10+5", label: "10 min" }];
const CONTROL_NOTE: Record<Control, string> = { none: "Take as long as you like.", "1+1": "1 minute each, plus 1 second per move, up to the starting time.", "3+2": "3 minutes each, plus 2 seconds per move, up to the starting time.", "5+3": "5 minutes each, plus 3 seconds per move, up to the starting time.", "10+5": "10 minutes each, plus 5 seconds per move, up to the starting time." };
const LINES = [[0, 1, 2], [3, 4, 5], [6, 7, 8], [0, 3, 6], [1, 4, 7], [2, 5, 8], [0, 4, 8], [2, 4, 6]];
const go = (code: string) => { window.location.hash = `#/play/${code}`; };

export default function Online({ code }: { code: string | null }) {
  return code ? <RoomPage key={code} code={code} /> : <Lobby />;
}

function Lobby() {
  const player = usePlayer();
  const [game, setGame] = useState<OnlineGame>("tictactoe");
  const [control, setControl] = useState<Control>("none");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [typed, setTyped] = useState("");
  const [rooms, setRooms] = useState<Room[] | null>(null);
  useEffect(() => { if (player) myRooms().then(setRooms).catch(() => setRooms([])); }, [player]);

  const start = (f: (g: OnlineGame, c: Control) => Promise<Room>) => {
    setBusy(true); setError(null);
    f(game, control).then((r) => go(r.code)).catch((e: Error) => { setError(e.message); setBusy(false); });
  };
  const join = (e: FormEvent) => { e.preventDefault(); const c = typed.trim().toUpperCase().replace(/[\s-]/g, ""); if (c) go(c); };

  return (
    <>
      <h1>Play online</h1>
      <p className="sub">Play a person instead of the AI. The server checks every move with the same rules the AI games use.</p>
      <div className="stack online-lobby">
        <section className="card reveal">
          <h2>New game</h2>
          <Seg label="Game" value={game} options={GAMES} onChange={setGame} />
          <h3>Clock</h3>
          <Seg label="Clock" value={control} options={CONTROLS} onChange={setControl} />
          <p className="note">{CONTROL_NOTE[control]} The clocks start after the first move.</p>
          <div className="row">
            <button className="btn primary" disabled={busy || !player} onClick={() => start(quickMatch)}>Quick match</button>
            <button className="btn" disabled={busy || !player} onClick={() => start(createRoom)}>Invite a friend</button>
          </div>
          <p className="note">Quick match pairs you with the next person looking for the same game and clock. An invite gives you a link to send.</p>
          {error && <p className="err" role="alert">{error}</p>}
        </section>
        <section className="card reveal" style={{ "--i": 1 } as CSSProperties}>
          <h2>Join with a code</h2>
          <form className="code-form" onSubmit={join}>
            <label className="field">Invite code<input className="input" value={typed} onChange={(e) => setTyped(e.target.value)} placeholder="e.g. K7QM2X"
              autoCapitalize="characters" autoComplete="off" spellCheck={false} maxLength={8} /></label>
            <button className="btn" type="submit" disabled={!typed.trim()}>Join</button>
          </form>
        </section>
        <Leaderboard index={2} />
        {rooms && rooms.length > 0 && (
          <section className="card reveal" style={{ "--i": 3 } as CSSProperties}>
            <h2>Your open games</h2>
            <ul className="room-list">
              {rooms.map((r) => {
                const other = r.you === null ? null : r.players[1 - r.you];
                return (
                  <li key={r.code}>
                    <span>{NAME[r.game]} · {r.status === "waiting" ? (r.public ? "looking for an opponent" : "waiting for your friend") : `against ${other?.name ?? "?"}`}</span>
                    <a className="btn" href={`#/play/${r.code}`}>{r.status === "waiting" ? "Open" : "Continue"}</a>
                  </li>
                );
              })}
            </ul>
          </section>
        )}
      </div>
    </>
  );
}

function RoomPage({ code }: { code: string }) {
  const player = usePlayer();
  const [ready, setReady] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  useEffect(() => {
    if (!player) return;
    fetchRoom(code)
      .then((r) => (r.you === null && r.status === "waiting" ? joinRoom(code) : r))
      .then((r) => { if (r.you === null) setLoadError(r.status === "cancelled" ? "This invite was cancelled." : "This game already has two players."); else setReady(true); })
      .catch((e: Error) => setLoadError(e.message));
  }, [code, player]);
  const { room, link, error, fatal, send } = useRoomSocket(code, ready);
  useEffect(() => { if (room?.rematch_code) go(room.rematch_code); }, [room?.rematch_code]);

  const problem = loadError ?? fatal;
  if (problem) {
    return <><h1>Play online</h1><p className="sub">{problem}</p><a className="btn" href="#/play">Back to the lobby</a></>;
  }
  if (!room || room.you === null) {
    return <><h1>Play online</h1><p className="sub" aria-live="polite">{link === "retrying" ? "Can't reach the game server. Retrying…" : "Opening the game…"}</p><div className="card skeleton" style={{ height: 320 }} aria-busy="true" /></>;
  }
  return <Table room={room} link={link} error={error} send={send} />;
}

function Table({ room, link, error, send }: { room: Room; link: Link; error: string | null; send: ReturnType<typeof useRoomSocket>["send"] }) {
  const you = room.you as 0 | 1;
  const mine = you + 1;
  const them = room.players[1 - you];
  const notice = useNotice();
  const myTurn = room.status === "playing" && room.to_play === you && usable(link);
  const blocked = () => notice.show(room.status === "over" ? "The game is over." : !usable(link) ? "Reconnecting: your move will be possible in a moment." : `Wait for ${them?.name ?? "your opponent"}'s move.`);
  const [confirm, setConfirm] = useState(false);
  const [copied, setCopied] = useState(false);
  const url = `${window.location.origin}${window.location.pathname}#/play/${room.code}`;
  const asked = room.players[you]?.rematch ?? false;
  const left = useClock(room);
  const theyOffer = room.draw_offer === 1 - you;
  const [got, setGot] = useState(() => performance.now());
  useEffect(() => setGot(performance.now()), [room]);
  const awayRaw = them && !them.online && room.status === "playing" ? them.away_s + (performance.now() - got) / 1000 : null;
  const awayFor = awayRaw !== null && awayRaw >= 3 ? awayRaw : null; // a quick reload is not worth a warning
  const claimIn = awayFor === null ? null : Math.max(0, Math.ceil(room.abandon_after_s - awayFor));
  const [, tick] = useState(0);
  useEffect(() => { if (awayRaw === null || (claimIn !== null && claimIn <= 0)) return; const t = window.setTimeout(() => tick((n) => n + 1), 1000); return () => window.clearTimeout(t); });

  const status = room.status === "waiting" ? (room.public ? "Looking for an opponent…" : "Waiting for your friend to open the link…")
    : room.status === "cancelled" ? "This invite was cancelled."
    : room.status === "over" ? endText(room, you, them?.name ?? "Your opponent")
    : myTurn ? "Your move" : `${them?.name}'s move`;
  const copy = () => { void navigator.clipboard?.writeText(url).then(() => { setCopied(true); window.setTimeout(() => setCopied(false), 1800); }); };

  return (
    <>
      <div className="between"><h1>Online · {NAME[room.game]}</h1>{room.status !== "waiting" && <span className="chip">{room.rated ? "Rated" : "Casual"}{room.clock ? ` · ${CONTROLS.find((c) => c.id === room.clock!.control)?.label} + ${room.clock.control.split("+")[1]} s` : ""}</span>}</div>
      <p className="sub" aria-live="polite">{status}{room.rating_change && <span className="rating-change"> · rating {signed(room.rating_change.delta[you])} → {room.rating_change.after[you]}</span>}{!usable(link) && <span className="link-state"> · Reconnecting…</span>}</p>
      {room.status === "waiting" ? (
        <div className="stack online-wait">
          <WaitCard room={room} url={url} copied={copied} copy={copy} />
          <section className="card reveal" style={{ "--i": 1 } as CSSProperties}>
            <h2>Players</h2>
            <ul className="seats">
              <li><span className="who"><b>{room.players[you]?.name} (you)</b><small>Who moves first is decided by a coin toss when the game starts.</small></span><i className="dot on" title="Connected" /></li>
              <li><span className="who"><b>Waiting…</b><small>{room.public ? "Looking for an opponent" : "Your friend joins here"}</small></span></li>
            </ul>
          </section>
        </div>
      ) : (
      <div className={`play reveal ${room.game === "connect4" ? "c4play" : room.game === "chess" ? "c4play chess-play" : ""}`}>
        <div className="stage">
          {room.game === "chess"
            ? <OnlineChess moves={room.moves} you={you} myTurn={myTurn} error={error} onMove={(m) => send({ type: "move", move: m })} onBlocked={blocked} />
            : room.game === "tictactoe"
            ? <TttBoard moves={room.moves} mine={mine} enabled={myTurn} onPlay={(i) => send({ type: "move", move: i })} onBlocked={blocked} />
            : (() => { const grid = buildGrid(room.moves); return <C4Board grid={grid} mine={mine} onColumn={(c) => send({ type: "move", move: c })} disabled={!myTurn} win={findFour(grid)?.cells} onBlocked={blocked} />; })()}
          {notice.node}
        </div>
        <div className="side-cards">
          <section className="card">
            <h2>Players</h2>
            <ul className="seats">
              {room.players.map((p, i) => <SeatRow key={i} p={p} n={i as 0 | 1} you={you} game={room.game} turn={room.to_play === i} ms={left?.[i] ?? null} running={room.clock?.running === i} />)}
            </ul>
            {error && <p className="err" role="alert">{error}</p>}
            {link === "backup" && <p className="note">Using the backup connection: this browser or network blocks the live one, so moves can take a second to appear.</p>}
            {theyOffer && room.status === "playing" && (
              <div className="offer reveal">
                <p className="offer-msg">{them?.name} offers a draw.</p>
                <div className="row"><button className="btn primary" onClick={() => send({ type: "draw" })}>Accept draw</button><button className="btn" onClick={() => send({ type: "decline" })}>Decline</button></div>
              </div>
            )}
            {awayFor !== null && (
              <div className="offer reveal">
                <p className="offer-msg">{them?.name} has disconnected.</p>
                {claimIn !== null && claimIn > 0
                  ? <p className="note flush">If they don't come back, you can claim the win in {claimIn} s.</p>
                  : <div className="row"><button className="btn primary" onClick={() => send({ type: "claim" })}>Claim the win</button></div>}
              </div>
            )}
            {room.status === "playing" && (
              <div className="row">
                {!confirm && !theyOffer && <button className="btn" disabled={room.draw_offer === you} onClick={() => send({ type: "draw" })}>{room.draw_offer === you ? "Draw offered" : "Offer a draw"}</button>}
                {confirm
                  ? <><button className="btn danger" onClick={() => { send({ type: "resign" }); setConfirm(false); }}>Yes, resign</button><button className="btn" onClick={() => setConfirm(false)}>Keep playing</button></>
                  : <button className="btn" onClick={() => setConfirm(true)}>Resign</button>}
              </div>
            )}
            {room.status === "over" && (
              <div className="row">
                <button className="btn primary" disabled={asked || !usable(link)} onClick={() => send({ type: "rematch" })}>{asked ? `Waiting for ${them?.name}…` : them?.rematch ? "Accept rematch" : "Play again"}</button>
                <a className="btn" href="#/play">Lobby</a>
              </div>
            )}
          </section>
        </div>
      </div>
      )}
    </>
  );
}

function WaitCard({ room, url, copied, copy }: { room: Room; url: string; copied: boolean; copy: () => void }) {
  return (
    <section className="card reveal">
      {room.public ? (
        <><h2>Quick match</h2><p className="note flush">Keep this page open. The game starts as soon as someone else asks for a {NAME[room.game]} quick match.</p></>
      ) : (
        <>
          <h2>Invite a friend</h2>
          <p className="note flush">Send this link. The game starts when they open it.</p>
          <div className="invite">
            <input className="input" readOnly value={url} aria-label="Invite link" onFocus={(e) => e.target.select()} />
            <button className="btn" onClick={copy}>{copied ? "Copied" : "Copy"}</button>
          </div>
          <p className="note">Or tell them the code <b className="room-code">{room.code}</b> to type in the lobby.</p>
        </>
      )}
      <div className="row"><button className="btn" onClick={() => void cancelRoom(room.code).then(() => { window.location.hash = "#/play"; })}>Cancel</button></div>
    </section>
  );
}

function SeatRow({ p, n, you, game, turn, ms, running }: { p: Seat | null; n: 0 | 1; you: 0 | 1; game: OnlineGame; turn: boolean; ms: number | null; running: boolean }) {
  const first = game === "tictactoe" ? (n === 0 ? "X, moves first" : "O") : game === "chess" ? (n === 0 ? "White, moves first" : "Black") : (n === 0 ? "moves first" : "moves second");
  return (
    <li className={turn ? "turn" : ""}>
      <span className={`seat-mark ${n === you ? "h" : "a"}`} aria-hidden="true">
        {game === "tictactoe" ? <Mark mark={n + 1} mine={n === you} /> : game === "chess" ? <span className="seat-piece"><ChessPiece kind={6} white={n === 0} /></span> : <i className={`disc ${n === you ? "h" : "a"}`} />}
      </span>
      <span className="who">
        <b>{p ? p.name : "Waiting…"}{n === you && " (you)"}</b>
        <small>{first}{p?.guest ? " · guest" : ""}{p && !p.online ? " · disconnected" : ""}{p?.rematch && n !== you ? " · wants a rematch" : ""}</small>
      </span>
      {ms !== null && <span className={`clock ${running ? "run" : ""} ${ms < 10_000 ? "low" : ""}`} aria-label={`${Math.ceil(ms / 1000)} seconds left`}>{fmt(ms)}</span>}
      {p && <i className={`dot ${p.online ? "on" : ""}`} title={p.online ? "Connected" : "Disconnected"} />}
    </li>
  );
}

function TttBoard({ moves, mine, enabled, onPlay, onBlocked }: { moves: number[]; mine: number; enabled: boolean; onPlay: (i: number) => void; onBlocked: () => void }) {
  const board = Array<number>(9).fill(0);
  moves.forEach((m, i) => { board[m] = i % 2 === 0 ? 1 : 2; });
  const line = LINES.find(([a, b, c]) => board[a] && board[a] === board[b] && board[a] === board[c]);
  const winMark = line ? board[line[0]] : 0;
  return (
    <div className="board" role="grid" aria-label="Tic-Tac-Toe board">
      {board.map((v, i) => (
        <button key={i} className={["cell", line?.includes(i) ? `win ${winMark === mine ? "h" : "a"}` : ""].join(" ")} onClick={() => (enabled ? onPlay(i) : onBlocked())} disabled={!!v} aria-disabled={!enabled || undefined}
          aria-label={`Row ${Math.floor(i / 3) + 1}, column ${(i % 3) + 1}, ${v === 0 ? "empty" : v === 1 ? "X" : "O"}`}>
          {v !== 0 && <Mark mark={v} mine={v === mine} />}
        </button>
      ))}
    </div>
  );
}

function endText(room: Room, you: 0 | 1, them: string): string {
  if (room.winner === null) {
    const why: Record<string, string> = { agreed: "Draw by agreement", stalemate: "Stalemate: a draw", material: "Draw: neither side can checkmate",
      repetition: "Draw by threefold repetition", fifty: "Draw by the fifty-move rule" };
    return why[room.reason ?? ""] ?? "Draw";
  }
  const won = room.winner === you;
  switch (room.reason) {
    case "resign": return won ? `${them} resigned. You won` : "You resigned";
    case "time": return won ? `${them} ran out of time. You won` : "You ran out of time";
    case "abandon": return won ? `${them} left the game. You won` : "You left the game, so it was awarded to your opponent";
    case "checkmate": return won ? "Checkmate. You won" : `Checkmate. ${them} won`;
    default: return won ? "You won" : `${them} won`;
  }
}

const fmt = (ms: number) => { const s = Math.ceil(ms / 1000); return s >= 60 ? `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}` : ms < 10_000 ? (ms / 1000).toFixed(1) : `0:${String(s).padStart(2, "0")}`; };

/** Each seat's time left, counting down from the server's figures since they arrived (the browser's own clock is
 *  only used to measure the time since then, so a wrong system time does not matter). */
function useClock(room: Room): [number, number] | null {
  const [since, setSince] = useState(() => performance.now());
  const [now, setNow] = useState(() => performance.now());
  useEffect(() => { const t = performance.now(); setSince(t); setNow(t); }, [room]);
  const running = room.status === "playing" ? room.clock?.running ?? null : null;
  useEffect(() => {
    if (running === null) return;
    const id = window.setInterval(() => setNow(performance.now()), 100);
    return () => window.clearInterval(id);
  }, [running, room]);
  if (!room.clock) return null;
  const spent = running === null ? 0 : now - since;
  return [0, 1].map((s) => Math.max(0, room.clock!.left[s] - (s === running ? spent : 0))) as [number, number];
}

const signed = (n: number) => (n > 0 ? `+${n}` : `${n}`);

function Leaderboard({ index }: { index: number }) {
  const [game, setGame] = useState<OnlineGame>("connect4");
  const [data, setData] = useState<{ top: BoardEntry[]; you: BoardEntry | null; guest: boolean } | null>(null);
  const player = usePlayer();
  useEffect(() => { if (player) { setData(null); fetchLeaderboard(game).then(setData).catch(() => setData({ top: [], you: null, guest: false })); } }, [game, player]);
  const youShown = data?.top.some((e) => e.you);
  return (
    <section className="card reveal" style={{ "--i": index } as CSSProperties}>
      <h2>Leaderboard</h2>
      <Seg label="Leaderboard game" value={game} options={GAMES} onChange={setGame} />
      {!data ? <div className="skeleton" style={{ height: 120, marginTop: 12 }} aria-busy="true" /> : data.top.length === 0 ? (
        <p className="note">No rated {NAME[game]} games yet. Games between two players with accounts are rated.</p>
      ) : (
        <div className="scroll">
          <table className="tbl dense static board-table">
            <thead><tr><th>#</th><th>Player</th><th>Rating</th><th>Games</th><th>W–D–L</th></tr></thead>
            <tbody>
              {[...data.top, ...(data.you && !youShown ? [data.you] : [])].map((e) => (
                <tr key={e.rank} className={e.you ? "sel" : ""}><td>{e.rank}</td><td>{e.name}{e.you ? " (you)" : ""}</td><td>{e.rating}</td><td>{e.games}</td><td>{e.wins}–{e.draws}–{e.losses}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="note">{data?.guest ? "You are playing as a guest: create an account to get a rating. Games against a guest are casual." : "Everyone starts at 1200. A rating moves faster over your first 10 games."}</p>
    </section>
  );
}
