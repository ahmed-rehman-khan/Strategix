import { useEffect, useState } from "react";
import { fetchModels, type ModelsInfo } from "../api";
import { clearDecisions, useDecisions, type Decision } from "../decisions";
import { REASONS } from "../reasons";

const pct = (x: number) => `${Math.round(x * 100)}%`;

function Curve({ curve }: { curve: ModelsInfo["curve"] }) {
  const W = 520, H = 220, L = 40, R = 10, T = 10, B = 30;
  const x = (i: number) => L + (i * (W - L - R)) / (curve.length - 1);
  const y = (v: number) => T + (1 - v) * (H - T - B);
  const line = (k: "win_vs_random" | "loss_vs_perfect") => curve.map((p, i) => `${i ? "L" : "M"}${x(i)} ${y(p[k])}`).join(" ");
  return (
    <>
      <svg className="chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Learning curve: wins against random play rise, losses against perfect play fall to zero">
        {[0, 0.5, 1].map((v) => (
          <g key={v}><line className="grid" x1={L} x2={W - R} y1={y(v)} y2={y(v)} /><text className="ax" x={L - 6} y={y(v) + 4} textAnchor="end">{pct(v)}</text></g>
        ))}
        {curve.map((p, i) => (
          <text key={p.episodes} className="ax" x={x(i)} y={H - 8} textAnchor="middle">{p.episodes >= 1000 ? `${p.episodes / 1000}k` : p.episodes}</text>
        ))}
        <path className="ln a" d={line("win_vs_random")} />
        <path className="ln b" d={line("loss_vs_perfect")} />
      </svg>
      <p className="legend"><i className="k a" />Wins against random play <i className="k b" />Losses against perfect play · x-axis: training games</p>
    </>
  );
}

function Mini({ d }: { d: Decision }) {
  return (
    <div className="mini" role="img" aria-label="Board before the AI moved">
      {d.board.map((v, i) => {
        const chosen = i === d.result.move;
        const mark = chosen ? d.aiMark : v;
        const score = d.result.scores[i];
        return (
          <span key={i} className={`${mark === 1 ? "x" : mark === 2 ? "o" : ""} ${chosen ? "pick" : ""}`}>
            {mark === 1 ? "X" : mark === 2 ? "O" : score !== undefined ? score.toFixed(1) : ""}
          </span>
        );
      })}
    </div>
  );
}

export default function Inspector() {
  const decisions = useDecisions();
  const [models, setModels] = useState<ModelsInfo | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => { fetchModels().then(setModels).catch(() => setFailed(true)); }, []);

  return (
    <>
      <h1>Inspector</h1>
      <p className="sub">What the AI computed, move by move, and how the learning agent was trained.</p>
      <div className="stack">
        <section className="card">
          <h2>Learning agent: training results</h2>
          {models ? (
            <>
              <Curve curve={models.curve} />
              <table className="tbl">
                <thead><tr><th>Version</th><th>Training games</th><th>Wins vs random</th><th>Loses to perfect play</th></tr></thead>
                <tbody>
                  {models.versions.map((v) => (
                    <tr key={v.id}><td>{v.id}</td><td>{v.episodes.toLocaleString()}</td><td>{pct(v.win_vs_random)}</td><td>{pct(v.loss_vs_perfect)}</td></tr>
                  ))}
                </tbody>
              </table>
            </>
          ) : failed ? <p className="err">Could not load training results.</p> : <p className="note">Loading…</p>}
        </section>
        <section className="card">
          <div className="between">
            <h2>Decision log</h2>
            <button className="btn" onClick={clearDecisions} disabled={!decisions.length}>Clear</button>
          </div>
          {decisions.length === 0 ? (
            <p className="note">Play a game and every AI decision appears here, with the value it gave each open cell.</p>
          ) : (
            <ol className="log">
              {decisions.map((d) => (
                <li key={d.id} className="entry">
                  <Mini d={d} />
                  <div>
                    <b>{d.agent}</b>
                    <p className="note">{REASONS[d.result.reason] ?? REASONS.solid}</p>
                    <p className="stat">{d.result.nodes ? `${d.result.nodes.toLocaleString()} positions · ` : ""}{d.result.time_ms} ms</p>
                  </div>
                </li>
              ))}
            </ol>
          )}
        </section>
      </div>
    </>
  );
}
