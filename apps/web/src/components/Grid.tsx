export function Grid(p: { board: number[]; pick?: number; pickMark?: number; scores?: Record<string, number> | null }) {
  return (
    <div className="mini" role="img" aria-label="Board">
      {p.board.map((v, i) => {
        const chosen = i === p.pick;
        const mark = chosen ? p.pickMark ?? v : v;
        const score = p.scores?.[i];
        return (
          <span key={i} className={`${mark === 1 ? "x" : mark === 2 ? "o" : ""} ${chosen ? "pick" : ""}`}>
            {mark === 1 ? "X" : mark === 2 ? "O" : score !== undefined ? score.toFixed(1) : ""}
          </span>
        );
      })}
    </div>
  );
}
