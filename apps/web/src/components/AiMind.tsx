import type { MoveResult } from "../api";

const tone = (v: number) => (v > 0 ? "win" : v < 0 ? "loss" : "draw");

export default function AiMind({ info }: { info: MoveResult | null }) {
  if (!info) return <p className="note">Make a move and the AI will draw how it chose its reply.</p>;
  const cands = Object.entries(info.scores)
    .map(([c, v]) => ({ cell: Number(c), v }))
    .sort((a, b) => b.v - a.v || a.cell - b.cell);
  const step = 360 / cands.length;

  return (
    <>
      <svg key={`${info.nodes}-${info.move}`} className="mind" viewBox="0 0 360 170" role="img"
           aria-label={`The AI compared ${cands.length} moves and chose cell ${info.move + 1}.`}>
        {cands.map((c, i) => {
          const x = step * i + step / 2;
          const picked = c.cell === info.move;
          return (
            <g key={c.cell}>
              <path className="edge" pathLength={1} d={`M180 24 C180 80 ${x} 74 ${x} 116`} />
              <circle className={`node ${tone(c.v)} ${picked ? "pick" : ""}`} cx={x} cy={124} r={picked ? 10 : 7} />
              <text className="lbl" x={x} y={154} textAnchor="middle">{c.cell + 1}</text>
            </g>
          );
        })}
        <circle cx="180" cy="18" r="8" fill="var(--accent)" />
      </svg>
      <p className="legend">
        <i className="k win" />wins <i className="k draw" />draws <i className="k loss" />loses · the ring marks its choice
      </p>
    </>
  );
}
