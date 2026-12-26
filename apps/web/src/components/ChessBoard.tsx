import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type KeyboardEvent, type PointerEvent, type ReactNode } from "react";
import type { ChessLegal } from "../api";
import { ChessPiece } from "./ChessPiece";

const NAME: Record<number, string> = { 1: "pawn", 2: "knight", 3: "bishop", 4: "rook", 5: "queen", 6: "king" };
const PROMOS = [5, 4, 3, 2];
export const squareName = (s: number) => "abcdefgh"[s & 7] + String((s >> 3) + 1);

type Slide = { id: number; to: number; dx: number; dy: number; rook?: { to: number; dx: number; dy: number }; ghost?: { sq: number; v: number } };

/** A chess board. `board` lists the 64 squares from a1 (white pieces positive). `mine` is the player's colour
 *  (1 white, -1 black): the board is turned so their pieces sit at the bottom. Pieces are drawn white and black.
 *
 *  Playable when `legal` has moves and `onMove` is set: click a piece then a square, or drag it; the arrow keys move
 *  between squares and Enter picks. When it is not the player's turn the board stays clickable and calls `onBlocked`,
 *  so the page can say why nothing happened. Moves slide in (both rook and king when castling) and captured pieces
 *  fade; all of it is switched off by the "Reduce motion" setting. */
export function ChessBoard(p: {
  board: number[];
  mine: 1 | -1;
  legal?: ChessLegal[];
  onMove?: (m: number) => void;
  onBlocked?: () => void;
  last?: { from: number | null; to: number | null } | null;
  check?: boolean;
  turn?: 0 | 1;
  hint?: { from: number; to: number } | null;
  mated?: number | null; // the square of a checkmated king
  thinking?: string | null;
  overlay?: ReactNode;
  animate?: boolean; // false for jumps (a replay moving several moves at once)
}) {
  const [sel, setSel] = useState<number | null>(null);
  const [promo, setPromo] = useState<ChessLegal[] | null>(null);
  const [shake, setShake] = useState<number | null>(null);
  const [slide, setSlide] = useState<Slide | null>(null);
  const [drag, setDrag] = useState<{ from: number; x: number; y: number; x0: number; y0: number; on: boolean } | null>(null);
  const prev = useRef<number[] | null>(null);
  const dropped = useRef<number | null>(null); // a move just made by dragging: no slide for it
  const suppressClick = useRef(false);
  const wrap = useRef<HTMLDivElement>(null);
  const grid = useRef<HTMLDivElement>(null);
  const ids = useRef(0);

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
  const cell = (s: number) => { const i = order.indexOf(s); return { r: Math.floor(i / 8), c: i % 8 }; };

  // Work out the slide for the newest move by comparing with the board before it.
  useLayoutEffect(() => {
    const before = prev.current;
    prev.current = p.board;
    const l = p.last;
    if (!before || !l || l.from === null || l.to === null || before === p.board) return;
    if (p.animate === false) { setSlide(null); return; }
    if (dropped.current === l.to) { dropped.current = null; setSlide(null); return; }
    const moved = before[l.from];
    if (!moved || p.board[l.from] !== 0) { setSlide(null); return; } // not a single step forward (a jump in a replay)
    const a = cell(l.from), b = cell(l.to);
    const s: Slide = { id: ++ids.current, to: l.to, dx: a.c - b.c, dy: a.r - b.r };
    if (Math.abs(moved) === 6 && Math.abs((l.to & 7) - (l.from & 7)) === 2) {
      const kside = (l.to & 7) > (l.from & 7);
      const rf = kside ? l.from + 3 : l.from - 4, rt = kside ? l.from + 1 : l.from - 1;
      const ra = cell(rf), rb = cell(rt);
      s.rook = { to: rt, dx: ra.c - rb.c, dy: ra.r - rb.r };
    }
    const victim = before[l.to] !== 0 && Math.sign(before[l.to]) !== Math.sign(moved) ? l.to
      : Math.abs(moved) === 1 && (l.to & 7) !== (l.from & 7) && before[l.to] === 0 ? l.to - 8 * Math.sign(moved) : null;
    if (victim !== null) s.ghost = { sq: victim, v: before[victim] };
    setSlide(s);
  }, [p.board]); // eslint-disable-line react-hooks/exhaustive-deps

  const nudge = (s: number) => { setShake(s); window.setTimeout(() => setShake(null), 320); };

  const tryMove = (fromSq: number, to: number, by: "click" | "drag") => {
    const options = (p.legal ?? []).filter((m) => m.from === fromSq && m.to === to);
    if (!options.length) return false;
    if (options.length > 1) { setSel(fromSq); setPromo(options); return true; }
    if (by === "drag") dropped.current = to;
    p.onMove!(options[0].move);
    setSel(null);
    return true;
  };

  const click = (s: number) => {
    if (suppressClick.current) { suppressClick.current = false; return; }
    if (!p.onMove) return;
    if (!playable) { p.onBlocked?.(); return; }
    if (sel !== null && targetSet.has(s)) { tryMove(sel, s, "click"); return; }
    if (from.has(s) && sel !== s) { setSel(s); return; }
    if (sel !== null && s !== sel && !from.has(s)) nudge(sel); // a square that piece cannot reach
    else if (sel === null && p.board[s] !== 0 && Math.sign(p.board[s]) === p.mine) nudge(s); // own piece with no moves
    setSel(null);
  };

  // Drag and drop (mouse and touch). A press that moves less than 5 px is an ordinary click.
  const down = (e: PointerEvent<HTMLButtonElement>, s: number) => {
    if (!playable || !from.has(s) || e.button !== 0) return;
    e.preventDefault(); // no text selection while dragging; focus is set by hand
    e.currentTarget.focus({ preventScroll: true });
    const box = wrap.current!.getBoundingClientRect();
    const x = e.clientX - box.left, y = e.clientY - box.top;
    setDrag({ from: s, x, y, x0: x, y0: y, on: false });
    e.currentTarget.setPointerCapture?.(e.pointerId); // keep receiving the moves even outside the board
  };
  const move = (e: PointerEvent) => {
    if (!drag) return;
    const box = wrap.current!.getBoundingClientRect();
    const x = e.clientX - box.left, y = e.clientY - box.top;
    const on = drag.on || Math.hypot(x - drag.x0, y - drag.y0) > 5;
    if (on && !drag.on) setSel(drag.from);
    setDrag({ ...drag, x, y, on });
  };
  const up = (e: PointerEvent) => {
    if (!drag) return;
    const d = drag;
    setDrag(null);
    if (!d.on) return;
    suppressClick.current = true;
    window.setTimeout(() => { suppressClick.current = false; }, 0);
    const el = document.elementFromPoint(e.clientX, e.clientY)?.closest("[data-sq]") as HTMLElement | null;
    const to = el ? Number(el.dataset.sq) : null;
    if (to === null || to === d.from) { setSel(null); return; }
    if (!tryMove(d.from, to, "drag")) { nudge(d.from); setSel(null); }
  };

  const keys = (e: KeyboardEvent<HTMLDivElement>) => {
    const step = ({ ArrowLeft: -1, ArrowRight: 1, ArrowUp: -8, ArrowDown: 8 } as Record<string, number>)[e.key];
    if (step === undefined) return;
    const btns = Array.from(grid.current!.querySelectorAll<HTMLButtonElement>("button.sq"));
    const i = btns.indexOf(document.activeElement as HTMLButtonElement);
    const j = i < 0 ? 0 : i + step;
    if (j >= 0 && j < 64 && !(Math.abs(step) === 1 && Math.floor(j / 8) !== Math.floor(i / 8))) { btns[j].focus(); e.preventDefault(); }
  };

  const piece = (s: number, v: number) => {
    const off = slide?.to === s ? slide : slide?.rook?.to === s ? slide.rook : null;
    const lifted = drag?.on && drag.from === s;
    return (
      <span key={off ? `s${slide!.id}` : "p"} className={`pw ${off ? "slide" : ""} ${lifted ? "lifted" : ""}`}
        style={off ? ({ "--dx": `${off.dx * 100}%`, "--dy": `${off.dy * 100}%` } as CSSProperties) : undefined}>
        <ChessPiece kind={Math.abs(v)} white={v > 0} />
      </span>
    );
  };

  return (
    <div className={`chess-wrap ${drag?.on ? "dragging" : ""}`} ref={wrap} onPointerMove={move} onPointerUp={up} onPointerCancel={() => setDrag(null)}>
      <div className={`chess ${playable ? "live" : ""}`} role="grid" aria-label="Chess board" ref={grid} onKeyDown={keys}>
        {order.map((s) => {
          const v = p.board[s];
          const dark = ((s & 7) + (s >> 3)) % 2 === 0;
          const cls = ["sq", dark ? "dark" : "light", sel === s ? "sel" : "", targetSet.has(s) ? (v ? "target cap" : "target") : "",
            p.last && (p.last.from === s || p.last.to === s) ? "last" : "", kingInCheck === s ? "check" : "", p.mated === s ? "mated" : "",
            p.hint && (p.hint.from === s || p.hint.to === s) ? "hint" : "", playable && (from.has(s) || targetSet.has(s)) ? "can" : "",
            shake === s ? "shake" : ""].join(" ");
          const side = v > 0 ? 1 : -1;
          const label = `${squareName(s)}${v ? `, ${side === 1 ? "white" : "black"} ${NAME[Math.abs(v)]}` : ""}`;
          return (
            <button key={s} data-sq={s} className={cls} onClick={() => click(s)} onPointerDown={(e) => down(e, s)} disabled={!p.onMove}
              aria-disabled={!playable || undefined} aria-label={label} aria-pressed={sel === s}>
              {v !== 0 && piece(s, v)}
              {slide?.ghost?.sq === s && <span key={`g${slide.id}`} className="pw ghost"><ChessPiece kind={Math.abs(slide.ghost.v)} white={slide.ghost.v > 0} /></span>}
              {(s & 7) === (p.mine === 1 ? 0 : 7) && <i className="rank" aria-hidden="true">{(s >> 3) + 1}</i>}
              {(s >> 3) === (p.mine === 1 ? 0 : 7) && <i className="file" aria-hidden="true">{"abcdefgh"[s & 7]}</i>}
            </button>
          );
        })}
      </div>
      {drag?.on && p.board[drag.from] !== 0 && (
        <span className="pw floating" style={{ left: drag.x, top: drag.y }} aria-hidden="true">
          <ChessPiece kind={Math.abs(p.board[drag.from])} white={p.board[drag.from] > 0} />
        </span>
      )}
      {p.thinking && <span className="board-tag reveal" role="status">{p.thinking}</span>}
      {promo && (
        <div className="promo reveal" role="dialog" aria-label="Choose a piece to promote to">
          <p>Promote to</p>
          <div className="row">
            {PROMOS.map((k) => {
              const m = promo.find((x) => x.promo === k)!;
              return <button key={k} className="btn" onClick={() => { setPromo(null); setSel(null); p.onMove!(m.move); }} aria-label={NAME[k]}><ChessPiece kind={k} white={p.mine === 1} /></button>;
            })}
            <button className="btn" onClick={() => { setPromo(null); setSel(null); }}>Cancel</button>
          </div>
        </div>
      )}
      {p.overlay}
    </div>
  );
}
