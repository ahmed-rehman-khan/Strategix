import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { useSettings } from "../settings";
import { ChessPiece } from "./ChessPiece";

/** The home page's scroll-told introduction. A position stays pinned while scrolling walks through how the AI
 *  thinks: it searches, weighs each line, learns, and explains. Nothing moves unless the reader scrolls; with
 *  reduced motion it is shown finished, as plain sections. */

const clamp = (x: number) => Math.max(0, Math.min(1, x));
const seg = (p: number, a: number, b: number) => clamp((p - a) / (b - a));
const STAGES = 6;
const at = (n: number) => n / STAGES;

// 1.e4 e5 2.Nf3 Nc6 3.Bb5 a6: White to move. Squares a1 = 0.
const BOARD: Record<number, number> = {
  0: 4, 1: 2, 2: 3, 3: 5, 4: 6, 7: 4, 8: 1, 9: 1, 10: 1, 11: 1, 13: 1, 14: 1, 15: 1, 21: 2, 28: 1, 33: 3,
  36: -1, 40: -1, 42: -2, 49: -1, 50: -1, 51: -1, 53: -1, 54: -1, 55: -1, 56: -4, 58: -3, 59: -5, 60: -6, 61: -3, 62: -2, 63: -4,
};
// The engine's tree: its three candidate moves, your replies, and the score of each line for White, in pawns.
const TREE = [
  { move: "Bxc6", x: 90, replies: [["dxc6", 0.1], ["bxc6", 0.3]] },
  { move: "Ba4", x: 260, replies: [["Nf6", 0.3], ["b5", 0.2], ["d6", 0.4]], best: true },
  { move: "O-O", x: 430, replies: [["axb5", -2.8], ["Nf6", 0.2]] },
] as const;
const VALUES = [["Pawn", 1, 1], ["Knight", 2, 3.7], ["Bishop", 3, 2.7], ["Rook", 4, 3.6], ["Queen", 5, 7.6]] as const;
const fmt = (v: number) => (v > 0 ? `+${v.toFixed(1)}` : v.toFixed(1));

const CAPTIONS: { kicker: string; title: string; body: ReactNode }[] = [
  { kicker: "Strategix", title: "Play against minds you can inspect.", body: "Search and learning algorithms you can play, watch and question. Scroll to see how one of them thinks." },
  { kicker: "1 · Search", title: "It looks ahead.", body: "From this position it tries each of its moves, then each of your replies, and builds a tree of possible futures." },
  { kicker: "2 · Judgement", title: "It weighs every line.", body: "Each line gets a score. It assumes you will answer with your best reply, so a move is only as good as its worst case. Castling here would lose the bishop to axb5." },
  { kicker: "3 · Learning", title: "It learns from experience.", body: "Rookie starts out thinking every piece is worth nothing. Give it 5,724 positions from real games and it works out their values in under a tenth of a second." },
  { kicker: "4 · Explanation", title: "It tells you why.", body: "A coach turns the engine's reasons into plain words. Every claim is checked against the engine before you see it." },
  { kicker: "Your move", title: "Now play it.", body: "Three games, five kinds of opponent, and every decision open to inspection." },
];

function Visual({ p, still = false }: { p: number; still?: boolean }) {
  const grow = seg(p, at(1), at(1.8));
  const leaves = seg(p, at(2), at(2.5));
  const backed = seg(p, at(2.45), at(2.9));
  const dim = still ? 1 : 1 - 0.85 * seg(p, at(3), at(3.25));
  const bars = seg(p, at(3.1), at(3.8));
  const learnOn = still ? 1 : seg(p, at(3), at(3.2)) * (1 - seg(p, at(4), at(4.2)));
  const coachOn = seg(p, at(4), at(4.25));
  const showBest = backed > 0.6;
  return (
    <div className={`story-visual${still ? " still" : ""}`} aria-hidden="true">
      <div className="story-board">
        {Array.from({ length: 64 }, (_, i) => {
          const sq = (7 - Math.floor(i / 8)) * 8 + (i % 8);
          const v = BOARD[sq];
          const hl = showBest && (sq === 33 || sq === 24);
          return <span key={i} className={`${(Math.floor(i / 8) + i) % 2 ? "d" : "l"}${hl ? " hl" : ""}`}>{v ? <ChessPiece kind={Math.abs(v)} white={v > 0} /> : null}</span>;
        })}
      </div>
      <svg className="story-tree" viewBox="0 0 520 250" style={{ opacity: dim }}>
        {TREE.map((t, i) => {
          const g = clamp(grow * 1.6 - i * 0.25);
          const worst = Math.min(...t.replies.map((r) => r[1]));
          const best = "best" in t && showBest;
          return (
            <g key={t.move} opacity={g > 0 ? 1 : 0}>
              <path d={`M260 6 C260 40 ${t.x} 34 ${t.x} 70`} pathLength={1} className={`st-edge${best ? " on" : ""}`} style={{ strokeDashoffset: 1 - g }} />
              <circle cx={t.x} cy={76} r={7} className={`st-node${best ? " on" : ""}`} opacity={g} />
              <text x={t.x} y={100} className="st-move" opacity={g}>{t.move}</text>
              <text x={t.x} y={58} className={`st-val${worst < -1 ? " bad" : ""}`} opacity={backed}>{fmt(worst)}</text>
              {t.replies.map(([r, v], j) => {
                const n = t.replies.length;
                const x = t.x + (j - (n - 1) / 2) * 50;
                const gg = clamp(grow * 2 - 0.6 - i * 0.2 - j * 0.1);
                return (
                  <g key={r} opacity={gg}>
                    <path d={`M${t.x} 106 L${x} 150`} pathLength={1} className="st-edge thin" style={{ strokeDashoffset: 1 - gg }} />
                    <circle cx={x} cy={156} r={5} className="st-leaf" />
                    <text x={x} y={178} className="st-move sm">{r}</text>
                    <text x={x} y={198} className={`st-val sm${v < -1 ? " bad" : ""}`} opacity={leaves}>{fmt(v)}</text>
                  </g>
                );
              })}
            </g>
          );
        })}
        <circle cx={260} cy={6} r={6} className="st-node on" opacity={grow > 0 ? 1 : 0} />
        <text x={260} y={232} className="st-note" opacity={backed}>Best: Ba4 (+0.2). Its worst case is better than the others'.</text>
      </svg>
      <div className="story-card learn" style={{ opacity: learnOn, transform: `translateY(${(1 - learnOn) * 14}px)` }}>
        <b>What Rookie learned</b>
        {VALUES.map(([name, kind, v]) => (
          <div className="st-bar" key={name}>
            <span className="st-pc"><ChessPiece kind={kind} white /></span><span>{name}</span>
            <span className="track"><i style={{ width: `${(v / 8) * 100 * bars}%` }} /></span>
            <span className="mono">{(v * bars).toFixed(1)}</span>
          </div>
        ))}
      </div>
      <div className="story-card coach" style={{ opacity: coachOn, transform: `translateY(${(1 - coachOn) * 14}px)` }}>
        <b>Coach</b>
        <p>Retreat with <span className="mono">Ba4</span>. The bishop on b5 is attacked by the pawn on a6. If you castle instead, <span className="mono">axb5</span> wins it.</p>
        <small>Checked against the engine: Ba4 +0.2, O-O −2.8.</small>
      </div>
    </div>
  );
}

export function Story({ onSkip, actions }: { onSkip: () => void; actions: ReactNode }) {
  const { s } = useSettings();
  const runway = useRef<HTMLElement>(null);
  const [p, setP] = useState(0);
  const still = s.motion === "reduced";

  useEffect(() => {
    if (still) return;
    let raf = 0;
    const read = () => {
      raf = 0;
      const el = runway.current;
      if (!el) return;
      const r = el.getBoundingClientRect();
      const total = r.height - window.innerHeight;
      setP(total > 0 ? clamp(-r.top / total) : 0);
    };
    const on = () => { if (!raf) raf = requestAnimationFrame(read); };
    read();
    window.addEventListener("scroll", on, { passive: true });
    window.addEventListener("resize", on);
    return () => { window.removeEventListener("scroll", on); window.removeEventListener("resize", on); cancelAnimationFrame(raf); };
  }, [still]);

  if (still) {
    return (
      <section className="story still" aria-label="How Strategix thinks">
        <div className="story-still-grid">
          <div>{CAPTIONS.map((c, i) => (
            <div className="story-cap static" key={c.title}>
              <p className="kicker">{c.kicker}</p>{i === 0 ? <h1>{c.title}</h1> : <h2>{c.title}</h2>}<p className="lede">{c.body}</p>
              {i === CAPTIONS.length - 1 && <div className="row">{actions}</div>}
            </div>
          ))}</div>
          <Visual p={1} still />
        </div>
      </section>
    );
  }

  const stage = Math.min(STAGES - 1, Math.floor(p * STAGES));
  return (
    <section ref={runway} className="story" aria-label="How Strategix thinks">
      <div className="story-sticky">
        <div className="story-caps">
          {CAPTIONS.map((c, i) => {
            const a = at(i), b = at(i + 1), w = b - a;
            const vis = i === 0 ? 1 - seg(p, b - w * 0.3, b) : i === STAGES - 1 ? seg(p, a, a + w * 0.4) : seg(p, a, a + w * 0.3) * (1 - seg(p, b - w * 0.3, b));
            return (
              <div key={c.title} className="story-cap" style={{ opacity: vis, transform: `translateY(${(1 - vis) * 16}px)`, visibility: vis < 0.02 ? "hidden" : "visible", pointerEvents: vis > 0.5 ? "auto" : "none" } as CSSProperties}
                aria-hidden={stage !== i}>
                <p className="kicker">{c.kicker}</p>{i === 0 ? <h1>{c.title}</h1> : <h2>{c.title}</h2>}<p className="lede">{c.body}</p>
                {i === 0 && <p className="story-hint">Scroll<span /></p>}
                {i === STAGES - 1 && <div className="row">{actions}</div>}
              </div>
            );
          })}
          <div className="story-dots" aria-hidden="true">{CAPTIONS.map((c, i) => <i key={c.title} className={i === stage ? "on" : ""} />)}</div>
        </div>
        <Visual p={p} />
        <button className="story-skip link" onClick={onSkip} style={{ opacity: 1 - seg(p, 0.9, 0.98) }}>Skip intro</button>
      </div>
    </section>
  );
}
