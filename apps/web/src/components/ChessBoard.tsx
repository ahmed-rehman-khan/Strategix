import { useEffect, useState } from "react";
import type { ChessLegal } from "../api";

// Filled glyphs for both sides (coloured by CSS); U+FE0E asks for the text form, not an emoji, on phones.
const GLYPH: Record<number, string> = { 1: "♟\uFE0E", 2: "♞\uFE0E", 3: "♝\uFE0E", 4: "♜\uFE0E", 5: "♛\uFE0E", 6: "♚\uFE0E" };
const NAME: Record<number, string> = { 1: "pawn", 2: "knight", 3: "bishop", 4: "rook", 5: "queen", 6: "king" };
const PROMOS = [5, 4, 3, 2];
export const squareName = (s: number) => "abcdefgh"[s & 7] + String((s >> 3) + 1);

/** A chess board. `board` lists the 64 squares from a1 (white pieces positive). `mine` is the player's colour
 *  (1 white, -1 black): their pieces are drawn in the player colour and the board is turned so they sit at the
 *  bottom. With `legal` and `onMove` it is playable: pick a piece, then a highlighted square. */
export function ChessBoard(p: {
  board: number[];
  mine: 1 | -1;
  legal?: ChessLegal[];
  onMove?: (m: number) => void;
  last?: { from: number | null; to: number | null } | null;
  check?: boolean;
  turn?: 0 | 1;
  hint?: { from: number; to: number } | null;
}) {
  const [sel, setSel] = useState<number | null>(null);
  const [promo, setPromo] = useState<ChessLegal[] | null>(null);
  useEffect(() => { setSel(null); setPromo(null); }, [p.board, p.legal]);
  const playable = !!p.onMove && !!p.legal && p.legal.length > 0;
  const from = new Set(p.legal?.map((m) => m.from));
  const targets = sel === null ? [] : (p.legal ?? []).filter((m) => m.from === sel);
  const targetSet = new Set(targets.map((m) => m.to));
  const kingInCheck = p.check && p.turn !== undefined ? p.board.indexOf(p.turn === 0 ? 6 : -6) : -1;
  const order = Array.from({ length: 64 }, (_, i) => {
    const row = Math.floor(i / 8), col = i % 8;
    return p.mine === 1 ? (7 - row) * 8 + col : row * 8 + (7 - col);
  });

  const click = (s: number) => {
    if (!playable) return;
    if (sel !== null && targetSet.has(s)) {
      const options = targets.filter((m) => m.to === s);
      if (options.length > 1) { setPromo(options); return; }
      p.onMove!(options[0].move);
      setSel(null);
      return;
    }
    setSel(from.has(s) && sel !== s ? s : null);
  };

  return (
    <div className="chess-wrap">
      <div className="chess" role="grid" aria-label="Chess board">
        {order.map((s) => {
          const v = p.board[s];
          const dark = ((s & 7) + (s >> 3)) % 2 === 0;
          const cls = ["sq", dark ? "dark" : "light", sel === s ? "sel" : "", targetSet.has(s) ? (v ? "target cap" : "target") : "",
            p.last && (p.last.from === s || p.last.to === s) ? "last" : "", kingInCheck === s ? "check" : "",
            p.hint && (p.hint.from === s || p.hint.to === s) ? "hint" : "", playable && (from.has(s) || targetSet.has(s)) ? "can" : ""].join(" ");
          const side = v > 0 ? 1 : -1;
          const label = `${squareName(s)}${v ? `, ${side === 1 ? "white" : "black"} ${NAME[Math.abs(v)]}` : ""}`;
          return (
            <button key={s} className={cls} onClick={() => click(s)} disabled={!playable} aria-label={label} aria-pressed={sel === s}>
              {v !== 0 && <span className={`pc ${side === p.mine ? "h" : "a"}`} aria-hidden="true">{GLYPH[Math.abs(v)]}</span>}
              {(s & 7) === (p.mine === 1 ? 0 : 7) && <i className="rank" aria-hidden="true">{(s >> 3) + 1}</i>}
              {(s >> 3) === (p.mine === 1 ? 0 : 7) && <i className="file" aria-hidden="true">{"abcdefgh"[s & 7]}</i>}
            </button>
          );
        })}
      </div>
      {promo && (
        <div className="promo reveal" role="dialog" aria-label="Choose a piece to promote to">
          <p>Promote to</p>
          <div className="row">
            {PROMOS.map((k) => {
              const m = promo.find((x) => x.promo === k)!;
              return <button key={k} className="btn" onClick={() => { setPromo(null); setSel(null); p.onMove!(m.move); }} aria-label={NAME[k]}><span className="pc h">{GLYPH[k]}</span></button>;
            })}
            <button className="btn" onClick={() => setPromo(null)}>Cancel</button>
          </div>
        </div>
      )}
    </div>
  );
}
