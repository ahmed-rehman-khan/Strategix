import { useEffect, useState, type CSSProperties, type FormEvent } from "react";
import { cancelRoom, createRoom, fetchRoom, joinRoom, myRooms, quickMatch, type OnlineGame, type Room, type Seat } from "../api";
import { C4Board, buildGrid, findFour } from "../components/C4Board";
import { Mark } from "../components/Mark";
import { Seg } from "../components/Seg";
import { usable, useRoomSocket, type Link } from "../online";
import { usePlayer } from "../session";

const GAMES: { id: OnlineGame; label: string }[] = [{ id: "tictactoe", label: "Tic-Tac-Toe" }, { id: "connect4", label: "Connect Four" }];
const NAME: Record<OnlineGame, string> = { tictactoe: "Tic-Tac-Toe", connect4: "Connect Four" };
const LINES = [[0, 1, 2], [3, 4, 5], [6, 7, 8], [0, 3, 6], [1, 4, 7], [2, 5, 8], [0, 4, 8], [2, 4, 6]];
const go = (code: string) => { window.location.hash = `#/play/${code}`; };

export default function Online({ code }: { code: string | null }) {
  return code ? <RoomPage key={code} code={code} /> : <Lobby />;
}

function Lobby() {
  const player = usePlayer();
  const [game, setGame] = useState<OnlineGame>("tictactoe");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [typed, setTyped] = useState("");
  const [rooms, setRooms] = useState<Room[] | null>(null);
  useEffect(() => { if (player) myRooms().then(setRooms).catch(() => setRooms([])); }, [player]);

  const start = (f: (g: OnlineGame) => Promise<Room>) => {
    setBusy(true); setError(null);
    f(game).then((r) => go(r.code)).catch((e: Error) => { setError(e.message); setBusy(false); });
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
          <div className="row">
            <button className="btn primary" disabled={busy || !player} onClick={() => start(quickMatch)}>Quick match</button>
            <button className="btn" disabled={busy || !player} onClick={() => start(createRoom)}>Invite a friend</button>
          </div>
          <p className="note">Quick match pairs you with the next person looking for the same game. An invite gives you a link to send.</p>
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
        {rooms && rooms.length > 0 && (
          <section className="card reveal" style={{ "--i": 2 } as CSSProperties}>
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
  const myTurn = room.status === "playing" && room.to_play === you && usable(link);
  const [confirm, setConfirm] = useState(false);
  const [copied, setCopied] = useState(false);
  const url = `${window.location.origin}${window.location.pathname}#/play/${room.code}`;
  const asked = room.players[you]?.rematch ?? false;

  const status = room.status === "waiting" ? (room.public ? "Looking for an opponent…" : "Waiting for your friend to open the link…")
    : room.status === "cancelled" ? "This invite was cancelled."
    : room.status === "over" ? (room.winner === null ? "Draw" : room.winner === you ? (room.reason === "resign" ? `${them?.name} resigned. You won` : "You won") : room.reason === "resign" ? "You resigned" : `${them?.name} won`)
    : myTurn ? "Your move" : `${them?.name}'s move`;
  const copy = () => { void navigator.clipboard?.writeText(url).then(() => { setCopied(true); window.setTimeout(() => setCopied(false), 1800); }); };

  return (
    <>
      <h1>Online · {NAME[room.game]}</h1>
      <p className="sub" aria-live="polite">{status}{!usable(link) && <span className="link-state"> · Reconnecting…</span>}</p>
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
      <div className={`play reveal ${room.game === "connect4" ? "c4play" : ""}`}>
        <div className="stage">
          {room.game === "tictactoe"
            ? <TttBoard moves={room.moves} mine={mine} enabled={myTurn} onPlay={(i) => send({ type: "move", move: i })} />
            : (() => { const grid = buildGrid(room.moves); return <C4Board grid={grid} mine={mine} onColumn={(c) => send({ type: "move", move: c })} disabled={!myTurn} win={findFour(grid)?.cells} />; })()}
        </div>
        <div className="side-cards">
          <section className="card">
            <h2>Players</h2>
            <ul className="seats">
              {room.players.map((p, i) => <SeatRow key={i} p={p} n={i as 0 | 1} you={you} game={room.game} turn={room.to_play === i} />)}
            </ul>
            {error && <p className="err" role="alert">{error}</p>}
            {link === "backup" && <p className="note">Using the backup connection: this browser or network blocks the live one, so moves can take a second to appear.</p>}
            {room.status === "playing" && (
              <div className="row">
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

function SeatRow({ p, n, you, game, turn }: { p: Seat | null; n: 0 | 1; you: 0 | 1; game: OnlineGame; turn: boolean }) {
  const first = game === "tictactoe" ? (n === 0 ? "X, moves first" : "O") : (n === 0 ? "moves first" : "moves second");
  return (
    <li className={turn ? "turn" : ""}>
      <span className={`seat-mark ${n === you ? "h" : "a"}`} aria-hidden="true">
        {game === "tictactoe" ? <Mark mark={n + 1} mine={n === you} /> : <i className={`disc ${n === you ? "h" : "a"}`} />}
      </span>
      <span className="who">
        <b>{p ? p.name : "Waiting…"}{n === you && " (you)"}</b>
        <small>{first}{p?.guest ? " · guest" : ""}{p && !p.online ? " · disconnected" : ""}{p?.rematch && n !== you ? " · wants a rematch" : ""}</small>
      </span>
      {p && <i className={`dot ${p.online ? "on" : ""}`} title={p.online ? "Connected" : "Disconnected"} />}
    </li>
  );
}

function TttBoard({ moves, mine, enabled, onPlay }: { moves: number[]; mine: number; enabled: boolean; onPlay: (i: number) => void }) {
  const board = Array<number>(9).fill(0);
  moves.forEach((m, i) => { board[m] = i % 2 === 0 ? 1 : 2; });
  const line = LINES.find(([a, b, c]) => board[a] && board[a] === board[b] && board[a] === board[c]);
  const winMark = line ? board[line[0]] : 0;
  return (
    <div className="board" role="grid" aria-label="Tic-Tac-Toe board">
      {board.map((v, i) => (
        <button key={i} className={["cell", line?.includes(i) ? `win ${winMark === mine ? "h" : "a"}` : ""].join(" ")} onClick={() => onPlay(i)} disabled={!enabled || !!v}
          aria-label={`Row ${Math.floor(i / 3) + 1}, column ${(i % 3) + 1}, ${v === 0 ? "empty" : v === 1 ? "X" : "O"}`}>
          {v !== 0 && <Mark mark={v} mine={v === mine} />}
        </button>
      ))}
    </div>
  );
}
