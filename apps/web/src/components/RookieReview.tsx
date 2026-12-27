import { useEffect, useState } from "react";
import type { RookiePly, RookieReview as Review, RookieVerdict } from "../api";
import { ChessBoard } from "./ChessBoard";
import { ChessPiece } from "./ChessPiece";

/** Rookie's review of a game: every move judged by its own search, with the weights it has now. Step through the
 *  game and see, for each move, what it counted, what it compared and what it concluded. */

const NAMES = ["Pawn", "Knight", "Bishop", "Rook", "Queen"];
const VERDICT: Record<RookieVerdict, { label: string; chip: string; tone: string }> = {
  pick: { label: "Rookie's pick", chip: "best", tone: "var(--good)" },
  fine: { label: "Fine", chip: "good", tone: "var(--c-ai)" },
  inaccuracy: { label: "Inaccuracy", chip: "inaccuracy", tone: "var(--warn)" },
  mistake: { label: "Mistake", chip: "mistake", tone: "var(--c-human)" },
  blunder: { label: "Blunder", chip: "blunder", tone: "var(--bad)" },
};
const ORDER: RookieVerdict[] = ["pick", "fine", "inaccuracy", "mistake", "blunder"];
const pct = (x: number) => `${Math.round(x * 100)}%`;
const points = (x: number) => `${Math.round(x * 100)} points`;
const ms = (v: number) => (v < 1000 ? `${Math.round(v)} ms` : `${(v / 1000).toFixed(1)} s`);
const sq = (m: number) => ({ from: Math.floor(m / 64) % 64, to: m % 64 });

export function RookieReview({ r, you = "white" }: { r: Review; you?: "white" | "black" }) {
  const moves = r.plies.filter((p) => !p.final);
  const [k, setK] = useState(0); // index of the move being looked at
  const cur = moves[k];

  useEffect(() => {
    const on = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLElement && ["INPUT", "TEXTAREA", "SELECT"].includes(e.target.tagName)) return;
      if (e.key === "ArrowRight") setK((x) => Math.min(moves.length - 1, x + 1));
      if (e.key === "ArrowLeft") setK((x) => Math.max(0, x - 1));
    };
    window.addEventListener("keydown", on);
    return () => window.removeEventListener("keydown", on);
  }, [moves.length]);

  const mine = you === "white" ? r.white : r.black, its = you === "white" ? r.black : r.white;
  return (
    <section className="card reveal rk-review" aria-label="Rookie's review of the game">
      <div className="between">
        <h2>Game review by Rookie</h2>
        <span className={`chip ${r.trained ? "good" : ""}`}>{r.trained ? `Judged with what it learned from ${r.file}` : "Judged untrained: every move looks equal"}</span>
      </div>
      <p className="note flush">Before every move, Rookie ran its own search with the weights it has now and decided which move it would have played. A move is marked by how much winning chance it gave away in Rookie's eyes. Train it on different data and the same game is judged differently.</p>

      <div className="kpis rk-kpis">
        <div className="kpi"><b>{mine.agreement === null ? "—" : pct(mine.agreement)}</b><span>Your moves Rookie agreed with ({mine.moves})</span></div>
        <div className="kpi"><b>{points(mine.lost)}</b><span>Winning chance you gave away, in total</span>{its.moves > 0 && <small>Rookie's own moves: {points(its.lost)}</small>}</div>
        <div className="kpi"><b>{r.nodes.toLocaleString()}</b><span>Positions it examined, in {ms(r.ms)}</span></div>
        <div className="kpi"><b>{r.biggest ? r.biggest.san : "—"}</b><span>{r.biggest ? `Biggest slip: move ${Math.floor(r.biggest.ply / 2) + 1}, −${points(r.biggest.lost)}` : "No move gave anything away"}</span></div>
      </div>

      <div className="rk-sides">
        {(["white", "black"] as const).map((s) => (
          <div key={s} className="rk-side">
            <b>{s === you ? "You" : "Rookie"} <span className="muted">({s})</span></b>
            <span className="rk-stack" aria-label={ORDER.map((v) => `${r[s].counts[v]} ${VERDICT[v].label}`).join(", ")}>
              {ORDER.map((v) => r[s].counts[v] > 0 && <i key={v} style={{ flex: r[s].counts[v], background: VERDICT[v].tone }} title={`${VERDICT[v].label}: ${r[s].counts[v]}`} />)}
            </span>
            <span className="chips">{ORDER.filter((v) => r[s].counts[v] > 0).map((v) => <span key={v} className={`chip ${VERDICT[v].chip}`}>{VERDICT[v].label}<em>{r[s].counts[v]}</em></span>)}</span>
          </div>
        ))}
      </div>

      <ChanceChart r={r} k={k} onPick={setK} />

      <div className="rk-movelist" role="list" aria-label="Moves">
        {moves.map((m, i) => (
          <button key={i} role="listitem" className={`rk-mv ${i === k ? "on" : ""}`} onClick={() => setK(i)} aria-current={i === k}>
            {m.side === "white" && <span className="muted">{Math.floor(i / 2) + 1}.</span>}
            <i style={{ background: VERDICT[m.verdict!].tone }} aria-hidden="true" />{m.san}
          </button>
        ))}
      </div>

      <div className="rk-stepper">
        <button className="btn" onClick={() => setK(0)} disabled={k === 0} aria-label="First move">⏮</button>
        <button className="btn" onClick={() => setK(k - 1)} disabled={k === 0} aria-label="Previous move">◀</button>
        <span className="mono">Move {Math.floor(k / 2) + 1}{cur.side === "black" ? "…" : "."} {cur.san} · {k + 1} of {moves.length}</span>
        <button className="btn" onClick={() => setK(k + 1)} disabled={k === moves.length - 1} aria-label="Next move">▶</button>
        <button className="btn" onClick={() => setK(moves.length - 1)} disabled={k === moves.length - 1} aria-label="Last move">⏭</button>
        <span className="muted rk-keys">or use ← →</span>
      </div>

      <div className="rk-detail">
        <div className="rk-board">
          <ChessBoard board={cur.board} mine={1} legal={[]} last={sq(cur.move!)} hint={cur.preferred != null ? sq(cur.preferred) : null} animate={false} />
          <p className="legend"><i className="k" style={{ background: "var(--accent)" }} />The move played{cur.preferred != null && <> · outlined squares: a move Rookie liked better</>}</p>
        </div>
        <Thought p={cur} you={you} />
      </div>
    </section>
  );
}

function ChanceChart({ r, k, onPick }: { r: Review; k: number; onPick: (i: number) => void }) {
  const W = 640, H = 170, L = 40, R = 10, T = 10, B = 22;
  const n = r.plies.length - 1;
  const sx = (i: number) => L + (n ? i / n : 0) * (W - L - R);
  const sy = (v: number) => T + (1 - v) * (H - T - B);
  const line = r.plies.map((p, i) => `${i ? "L" : "M"}${sx(i)} ${sy(p.white_chance)}`).join(" ");
  return (
    <figure className="rk-chart">
      <svg className="chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="White's chance of winning after each move, as Rookie sees it">
        {[0, 0.5, 1].map((v) => <g key={v}><line className="grid" x1={L} x2={W - R} y1={sy(v)} y2={sy(v)} /><text className="ax" x={L - 6} y={sy(v) + 4} textAnchor="end">{pct(v)}</text></g>)}
        <line className="mark-line" x1={sx(k + 1)} x2={sx(k + 1)} y1={T} y2={H - B} />
        <path className="ln a" d={line} />
        {r.plies.slice(1).map((p, i) => {
          const m = r.plies[i];
          return (
            <circle key={i} cx={sx(i + 1)} cy={sy(p.white_chance)} r={i === k ? 6 : 3.8} fill={VERDICT[m.verdict!].tone}
              stroke={i === k ? "var(--text)" : "var(--panel)"} strokeWidth="2" className="pt2" onClick={() => onPick(i)}>
              <title>{`${Math.floor(i / 2) + 1}${m.side === "black" ? "…" : "."} ${m.san}: ${VERDICT[m.verdict!].label}; White ${pct(p.white_chance)}`}</title>
            </circle>
          );
        })}
      </svg>
      <figcaption className="note">White's chance of winning after each move, by Rookie's count of the material. Dots are coloured by its verdict on the move; click one to jump there.</figcaption>
    </figure>
  );
}

function Thought({ p, you }: { p: RookiePly; you: "white" | "black" }) {
  const v = VERDICT[p.verdict!];
  const mover = p.side === you ? "You" : "Rookie";
  const z = p.logit;
  return (
    <div className="rk-thought">
      <h3>What Rookie thought</h3>
      <ol className="rk-steps">
        <li>
          <b>It counted the material.</b>
          <div className="rk-mat">
            {NAMES.map((n, i) => (
              <span key={n} className={`rk-matc ${p.material[i] > 0 ? "pos" : p.material[i] < 0 ? "neg" : ""}`} title={`${n}: White minus Black`}>
                <span className="pv-icon"><ChessPiece kind={i + 1} white /></span>{p.material[i] > 0 ? `+${p.material[i]}` : p.material[i]}
              </span>
            ))}
          </div>
          <span className="rk-meter"><i style={{ width: pct(p.white_chance) }} /></span>
          <small className="muted">Weighted sum {z >= 0 ? "+" : ""}{z.toFixed(2)} → White's chance {pct(p.white_chance)}</small>
        </li>
        <li>
          <b>It looked two moves ahead.</b>
          <small className="muted">{p.side === "white" ? "White" : "Black"} had {p.considered} moves. After each it tried every reply: {p.nodes?.toLocaleString()} positions in {ms(p.ms ?? 0)}.</small>
        </li>
        <li>
          <b>It compared the moves by their worst case.</b>
          <div className="scroll">
            <table className="tbl dense why-tbl">
              <thead><tr><th>Move</th><th>Reply it fears</th><th>Chance after</th></tr></thead>
              <tbody>{p.options!.map((o) => (
                <tr key={o.san} className={o.played ? "sel" : ""}>
                  <td className="mono">{o.san}{o.best ? " ★" : ""}{o.played ? " (played)" : ""}</td>
                  <td className="mono">{o.reply ?? "none: the game ends"}</td>
                  <td><span className="chance"><span className="track"><i style={{ width: pct(o.chance) }} /></span><span className="mono">{pct(o.chance)}</span></span></td>
                </tr>
              ))}</tbody>
            </table>
          </div>
          <small className="muted">★ its best {p.tied! > 1 ? `(${p.tied} tied)` : ""}. Chances are for the side to move, after the reply it fears.</small>
        </li>
        <li>
          <b>Its verdict.</b>
          <p className="rk-verdict"><span className={`chip ${v.chip}`}>{v.label}</span>
            {p.verdict === "pick"
              ? p.tied === p.considered ? ` Every move looked the same to it, so ${p.san} is as good as any.` : ` ${mover === "You" ? "You" : "It"} played ${p.san}, ${p.tied! > 1 ? `one of the ${p.tied} moves it rated best` : "the move it rated best"}.`
              : ` ${mover} played ${p.san}; it preferred ${p.best!.join(" or ")}. That gave away ${points(p.lost!)} of winning chance (${pct(p.best_chance!)} → ${pct(p.played_chance!)}).`}
          </p>
        </li>
      </ol>
    </div>
  );
}
