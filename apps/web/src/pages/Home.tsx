import { useRef, type CSSProperties } from "react";
import { Story } from "../components/Story";

function Art({ id }: { id: string }) {
  if (id === "tictactoe") return (
    <svg viewBox="0 0 120 80" aria-hidden="true"><g transform="translate(26 14) skewX(-14) scale(1 .8)" fill="none" strokeLinecap="round" strokeWidth="3">
      <path d="M22 0v66M44 0v66M2 22h62M2 44h62" stroke="var(--line)" />
      <path d="M6 6l12 12M18 6 6 18" stroke="var(--human)" /><circle cx="33" cy="33" r="7" stroke="var(--ai)" /><path d="M48 48l12 12M60 48 48 60" stroke="var(--human)" />
    </g></svg>
  );
  if (id === "connect4") return (
    <svg viewBox="0 0 120 80" aria-hidden="true"><rect x="22" y="10" width="76" height="62" rx="10" fill="var(--ai-soft)" stroke="var(--line)" />
      {[0, 1, 2, 3].flatMap((c) => [0, 1, 2].map((r) => (
        <circle key={`${c}${r}`} cx={36 + c * 16} cy={26 + r * 17} r="6" fill={r === 2 && c < 3 ? (c === 1 ? "var(--ai)" : "var(--human)") : "var(--bg)"} />
      )))}</svg>
  );
  return (
    <svg viewBox="0 0 120 80" aria-hidden="true">{[0, 1, 2, 3, 4].flatMap((c) => [0, 1, 2].map((r) => (
      <rect key={`${c}${r}`} x={20 + c * 16} y={14 + r * 16} width="16" height="16" fill={(c + r) % 2 ? "var(--line)" : "var(--panel-2)"} />
    )))}<path d="M60 22v16M54 28h12M56 46c0-8 8-8 8 0z" stroke="var(--human)" strokeWidth="3" strokeLinecap="round" fill="none" /></svg>
  );
}

const GAMES = [
  { id: "tictactoe", name: "Tic-Tac-Toe", ready: true, tech: "Minimax, alpha-beta pruning", text: "A solved game, so a perfect opponent exists. Pick a level and watch how it searches." },
  { id: "connect4", name: "Connect Four", ready: true, tech: "Alpha-beta, iterative deepening", text: "Deeper tactics against an engine that learns its own way of judging a position." },
  { id: "chess", name: "Chess", ready: true, tech: "Alpha-beta, quiescence, transposition table", text: "A full chess engine written for Strategix, with its own rules checked against the standard perft counts." },
];

export default function Home() {
  const games = useRef<HTMLHeadingElement>(null);
  const toGames = () => games.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  return (
    <>
      <Story onSkip={toGames} actions={<>
        <a className="btn primary lg" href="#/chess">Play chess</a>
        <a className="btn lg" href="#/rookie">Teach Rookie</a>
        <button className="btn lg" onClick={toGames}>All games</button>
      </>} />
      <h2 className="section" ref={games}>Games</h2>
      <div className="games">
        {GAMES.map((g, i) => (
          <article key={g.id} className={`card game reveal ${g.ready ? "" : "locked"}`} style={{ "--i": i } as CSSProperties}>
            <div className="art"><Art id={g.id} /></div>
            <h2>{g.name}</h2>
            <p>{g.text}</p>
            <p className="tech">{g.tech}</p>
            {g.ready ? <a className="btn primary" href={`#/${g.id}`}>Play</a> : <span className="btn" aria-disabled="true">Coming soon</span>}
          </article>
        ))}
      </div>
    </>
  );
}
