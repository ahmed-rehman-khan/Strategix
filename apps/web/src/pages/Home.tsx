const cell = (c: number, r: number) => ({ x: c * 92, y: r * 92 });
const centre = (c: number, r: number) => ({
  x: 70 + (c * 92 + 42) - 0.234 * (r * 92 + 42),
  y: 120 + 0.72 * (r * 92 + 42),
});
const MARKS: [number, number, "x" | "o"][] = [[0, 0, "x"], [1, 1, "o"], [2, 0, "x"], [0, 1, "o"]];
const TREE = [
  { x: 90, to: centre(1, 0), cls: "win" },
  { x: 190, to: centre(0, 2), cls: "draw" },
  { x: 290, to: centre(2, 1), cls: "loss" },
];

function HeroArt() {
  return (
    <svg className="hero-art" viewBox="0 0 420 330" role="img" aria-label="A decision tree branching down onto a Tic-Tac-Toe board">
      <g transform="translate(70 120) skewX(-18) scale(1 .72)">
        {[0, 1, 2].flatMap((r) => [0, 1, 2].map((c) => {
          const p = cell(c, r);
          return <rect key={`${c}${r}`} x={p.x} y={p.y} width="84" height="84" rx="14" fill="var(--panel-2)" stroke="var(--line)" />;
        }))}
        {MARKS.map(([c, r, m]) => {
          const p = cell(c, r);
          return m === "x"
            ? <path key={`${c}${r}`} d={`M${p.x + 24} ${p.y + 24}L${p.x + 60} ${p.y + 60}M${p.x + 60} ${p.y + 24}L${p.x + 24} ${p.y + 60}`} stroke="var(--human)" strokeWidth="7" strokeLinecap="round" />
            : <circle key={`${c}${r}`} cx={p.x + 42} cy={p.y + 42} r="19" fill="none" stroke="var(--ai)" strokeWidth="7" />;
        })}
      </g>
      {TREE.map((t) => (
        <g key={t.x}>
          <path d={`M190 26C190 60 ${t.x} 52 ${t.x} 84`} fill="none" stroke="var(--line)" strokeWidth="1.6" />
          <line x1={t.x} y1="84" x2={t.to.x} y2={t.to.y} stroke="var(--muted)" strokeWidth="1.2" strokeDasharray="3 5" />
          <circle className={`node ${t.cls}`} cx={t.x} cy="84" r="8" />
        </g>
      ))}
      <circle cx="190" cy="22" r="9" fill="var(--accent)" />
    </svg>
  );
}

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
  return (
    <>
      <section className="hero">
        <div>
          <h1>Play against minds you can inspect.</h1>
          <p className="lede">Strategix pits you against search and learning algorithms, and shows you how each one reached its move.</p>
          <a className="btn primary lg" href="#/tictactoe">Play Tic-Tac-Toe</a>
        </div>
        <HeroArt />
      </section>
      <h2 className="section">Games</h2>
      <div className="games">
        {GAMES.map((g) => (
          <article key={g.id} className={`card game ${g.ready ? "" : "locked"}`}>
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
