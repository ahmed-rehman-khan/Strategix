const GAMES = [
  {
    id: "tictactoe", name: "Tic-Tac-Toe", ready: true, tech: "Minimax, alpha-beta pruning",
    text: "A solved game, so a perfect opponent exists. Pick a level and watch how the search decides.",
    glyph: <path d="M12 4v24M20 4v24M4 12h24M4 20h24" />,
  },
  {
    id: "connect4", name: "Connect Four", ready: false, tech: "Alpha-beta, MCTS, learned evaluation",
    text: "Deeper tactics against an engine that learns its own way of judging a position.",
    glyph: <><circle cx="10" cy="10" r="4" /><circle cx="22" cy="10" r="4" /><circle cx="10" cy="22" r="4" /><circle cx="22" cy="22" r="4" /></>,
  },
  {
    id: "chess", name: "Chess", ready: false, tech: "Alpha-beta, learned evaluation",
    text: "A full engine with iterative deepening, and an evaluation trained from games.",
    glyph: <path d="M4 4h12v12H4zM16 16h12v12H16z" />,
  },
];

export default function Home() {
  return (
    <>
      <h1>Choose a game</h1>
      <p className="sub">Every opponent is a real search or learning algorithm, and you can see how it decides.</p>
      <div className="games">
        {GAMES.map((g) => (
          <article key={g.id} className="card game">
            <svg className="glyph" viewBox="0 0 32 32" aria-hidden="true">{g.glyph}</svg>
            <h2>{g.name}</h2>
            <p>{g.text}</p>
            <p className="tech">{g.tech}</p>
            {g.ready ? (
              <a className="btn primary" href={`#/${g.id}`}>Play</a>
            ) : (
              <span className="btn" aria-disabled="true">Coming soon</span>
            )}
          </article>
        ))}
      </div>
    </>
  );
}
