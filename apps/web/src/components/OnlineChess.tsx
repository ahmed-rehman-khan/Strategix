import { useEffect, useRef, useState } from "react";
import { chessPosition, chessReplay, type ChessView } from "../api";
import { useSettings } from "../settings";
import { playSound } from "../sound";
import { ChessBoard } from "./ChessBoard";

/** The board for an online chess game. The server holds the moves and checks them; this only draws the position
 *  (fetched from the same rules service the AI games use) and sends the move the player makes. */
export function OnlineChess({ moves, you, myTurn, error, onMove, onBlocked }: { moves: number[]; you: 0 | 1; myTurn: boolean; error: string | null; onMove: (m: number) => void; onBlocked: () => void }) {
  const [pos, setPos] = useState<ChessView | null>(null);
  const [sans, setSans] = useState<string[]>([]);
  const [failed, setFailed] = useState(false);
  const [sent, setSent] = useState(false); // a move is on its way: no second one until the server answers
  const asked = useRef(0);
  const listEnd = useRef<HTMLOListElement>(null);
  const { s: settings } = useSettings();
  const key = moves.join(",");

  useEffect(() => {
    const id = ++asked.current;
    setFailed(false);
    Promise.all([chessPosition(moves), chessReplay(moves)]).then(([p, frames]) => {
      if (id !== asked.current) return;
      const before = sans.length;
      setPos(p); setSent(false);
      const list = frames.slice(1).map((f) => f.san ?? "");
      setSans(list);
      if (settings.sound && list.length === before + 1) { const s = list[list.length - 1]; playSound(p.outcome ? "end" : s.includes("x") ? "capture" : "move"); }
    }).catch(() => { if (id === asked.current) setFailed(true); });
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  // A refused move (an error from the server) or no answer within a few seconds unlocks the board again.
  useEffect(() => { setSent(false); }, [error]);
  useEffect(() => { if (!sent) return; const t = window.setTimeout(() => setSent(false), 5000); return () => window.clearTimeout(t); }, [sent]);
  useEffect(() => { listEnd.current?.lastElementChild?.scrollIntoView({ block: "nearest" }); }, [sans]);

  if (!pos) return failed ? <p className="err" role="alert">Could not draw the board. Check your connection.</p> : <div className="chess skeleton" aria-busy="true" />;
  const last = moves.length ? { from: Math.floor(moves[moves.length - 1] / 64) % 64, to: moves[moves.length - 1] % 64 } : null;
  const mated = pos.outcome?.reason === "checkmate" ? pos.board.indexOf(pos.turn === 0 ? 6 : -6) : null;
  const playable = myTurn && !sent && !pos.outcome;
  const pairs = Array.from({ length: Math.ceil(sans.length / 2) }, (_, i) => [sans[2 * i], sans[2 * i + 1]]);
  return (
    <div className="chess-wrap">
      <ChessBoard board={pos.board} mine={you === 0 ? 1 : -1} legal={playable ? pos.legal : []} onBlocked={onBlocked}
        onMove={(m) => { setSent(true); onMove(m); }} last={last} check={pos.check} turn={pos.turn} mated={mated} />
      {pairs.length > 0 && (
        <ol className="san-list online-san" ref={listEnd} aria-label="Moves">{pairs.map(([w, b], i) => (
          <li key={i}>
            <span className={2 * i === sans.length - 1 ? "latest" : ""}>{w}</span>
            <span className={2 * i + 1 === sans.length - 1 ? "latest" : ""}>{b ?? ""}</span>
          </li>
        ))}</ol>
      )}
    </div>
  );
}
