import { useEffect, useState } from "react";
import { compareSearch, fetchBenchmark, fetchRegression, type BenchRow, type Compare, type Metric, type Regression } from "../api";
import { clearDecisions, useDecisions, type Decision } from "../decisions";
import { REASONS } from "../reasons";
import { Seg } from "../components/Seg";

const pct = (x: number) => `${Math.round(x * 100)}%`;
const PRESET = [0, 0, 0, 0, 1, 0, 0, 0, 0];

function Grid(p: { board: number[]; pick?: number; pickMark?: number; scores?: Record<string, number> }) {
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

function Kpis({ log }: { log: Decision[] }) {
  const n = log.length;
  const avg = (f: (d: Decision) => number) => (n ? log.reduce((a, d) => a + f(d), 0) / n : 0);
  const tiles: [string, string][] = [
    ["Decisions this session", String(n)],
    ["Avg positions searched", n ? Math.round(avg((d) => d.result.nodes)).toLocaleString() : "–"],
    ["Avg time per move", n ? `${avg((d) => d.result.time_ms).toFixed(1)} ms` : "–"],
    ["Deliberate slips", String(log.filter((d) => d.result.reason === "slip").length)],
  ];
  return <div className="kpis">{tiles.map(([k, v]) => <div key={k} className="kpi"><b>{v}</b><span>{k}</span></div>)}</div>;
}

function Benchmark() {
  const [rows, setRows] = useState<BenchRow[] | null>(null);
  useEffect(() => { fetchBenchmark().then(setRows).catch(() => setRows([])); }, []);
  return (
    <section className="card">
      <h2>Agent benchmark</h2>
      <p className="note">Every opponent played 500 games against a random player and 60 against perfect play (minimax). A perfect player can only be held to a draw, so losses against it are the real strength test.</p>
      {rows === null ? <p className="note">Loading…</p> : rows.length === 0 ? <p className="err">Could not load the benchmark.</p> : (
        <div className="scroll">
          <table className="tbl">
            <thead><tr><th>Agent</th><th>Wins vs random</th><th>Loses to perfect play</th><th>Positions / move</th><th>ms / move</th></tr></thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id}>
                  <td className="name">{r.label}</td>
                  <td><span className="bar"><i style={{ width: pct(r.win_vs_random) }} /></span>{pct(r.win_vs_random)}</td>
                  <td>{pct(r.loss_vs_perfect)}</td><td>{r.avg_nodes.toLocaleString()}</td><td>{r.avg_ms}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function RegressionChart({ reg }: { reg: Regression }) {
  const W = 520, H = 240, L = 44, R = 12, T = 12, B = 34;
  const x0 = Math.min(...reg.x), x1 = Math.max(...reg.x);
  const sx = (v: number) => L + ((v - x0) / (x1 - x0)) * (W - L - R);
  const sy = (v: number) => T + (1 - Math.min(Math.max(v, -0.05), 1.05)) * (H - T - B);
  const ticks = [3, 4, 5].filter((t) => t >= x0 && t <= x1);
  return (
    <svg className="chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Polynomial regression of degree ${reg.degree} fitted to the learning curve`}>
      {[0, 0.5, 1].map((v) => (
        <g key={v}><line className="grid" x1={L} x2={W - R} y1={sy(v)} y2={sy(v)} /><text className="ax" x={L - 6} y={sy(v) + 4} textAnchor="end">{pct(v)}</text></g>
      ))}
      {ticks.map((t) => <text key={t} className="ax" x={sx(t)} y={H - 10} textAnchor="middle">{`${10 ** t / 1000}k`}</text>)}
      <path className="ln a" d={reg.fit.map((p, i) => `${i ? "L" : "M"}${sx(p.x)} ${sy(p.y)}`).join(" ")} />
      {reg.x.map((x, i) => <circle key={i} className="pt" cx={sx(x)} cy={sy(reg.y[i])} r="3.5" />)}
    </svg>
  );
}

function RegressionLab() {
  const [metric, setMetric] = useState<Metric>("win_vs_random");
  const [degree, setDegree] = useState(3);
  const [reg, setReg] = useState<Regression | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    setFailed(false);
    fetchRegression(degree, metric).then(setReg).catch(() => setFailed(true));
  }, [degree, metric]);

  const insight = !reg ? "" : degree > reg.best_degree
    ? `Degree ${degree} hugs the training points more tightly than degree ${reg.best_degree}, but predicts the held-out points worse: overfitting.`
    : degree < reg.best_degree
      ? `Degree ${degree} is too simple to follow the curve: underfitting. Cross-validation prefers degree ${reg.best_degree}.`
      : `Degree ${degree} gives the lowest cross-validation error: the best balance of fit and generalisation.`;

  return (
    <section className="card">
      <h2>Learning curve and polynomial regression</h2>
      <p className="note">Each dot is the Q-learning agent after a number of self-play games (log scale). The line is a polynomial least-squares fit to those dots.</p>
      <Seg label="Metric" value={metric} onChange={setMetric} options={[{ id: "win_vs_random", label: "Wins vs random" }, { id: "loss_vs_perfect", label: "Losses vs perfect play" }]} />
      <Seg label="Polynomial degree" value={degree} onChange={setDegree} options={[1, 2, 3, 4, 5].map((d) => ({ id: d, label: `Degree ${d}` }))} />
      {reg ? (
        <>
          <RegressionChart reg={reg} />
          <p className="legend">Training games on the x-axis · {reg.x.length} measurements · R² {reg.r2.toFixed(3)} · leave-one-out error {reg.loo_rmse.toFixed(3)}</p>
          <p className="insight">{insight}</p>
          <table className="tbl">
            <thead><tr><th>Degree</th><th>Training R²</th><th>Cross-validation error</th></tr></thead>
            <tbody>
              {reg.table.map((r) => (
                <tr key={r.degree} className={r.degree === reg.best_degree ? "best" : ""}>
                  <td>{r.degree}{r.degree === reg.best_degree ? " · best" : ""}</td><td>{r.r2.toFixed(3)}</td><td>{r.loo_rmse.toFixed(3)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      ) : failed ? <p className="err">Could not load the regression.</p> : <p className="note">Loading…</p>}
    </section>
  );
}

function SearchLab({ board }: { board: number[] }) {
  const [res, setRes] = useState<Compare | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  async function run() {
    setBusy(true); setErr("");
    try { setRes(await compareSearch(board)); } catch { setErr("Could not run the comparison."); } finally { setBusy(false); }
  }
  return (
    <section className="card">
      <h2>Search lab: minimax vs alpha-beta</h2>
      <p className="note">Both searches solve the same position to the end of the game. Alpha-beta must reach the same answer with less work.</p>
      <div className="entry"><Grid board={board} /><div><b>Position</b><p className="note">The last position the AI faced, or an opening position if you have not played yet.</p></div></div>
      <div className="row"><button className="btn primary" onClick={run} disabled={busy}>{busy ? "Searching…" : "Run comparison"}</button></div>
      {err && <p className="err" role="alert">{err}</p>}
      {res && (
        <>
          <div className="cmp">
            <div><span>Plain minimax</span><span className="track dim"><i style={{ width: "100%" }} /></span><span>{res.minimax.nodes.toLocaleString()}</span></div>
            <div><span>Alpha-beta</span><span className="track"><i style={{ width: `${(res.alphabeta.nodes / res.minimax.nodes) * 100}%` }} /></span><span>{res.alphabeta.nodes.toLocaleString()}</span></div>
          </div>
          <p className="insight">Alpha-beta skipped {pct(res.pruned)} of the positions and {res.same_value ? "reached the same evaluation" : "DISAGREED with minimax (a bug)"}. Time: {res.alphabeta.ms} ms against {res.minimax.ms} ms.</p>
        </>
      )}
    </section>
  );
}

export default function Inspector() {
  const log = useDecisions();
  const last = log[0];
  return (
    <>
      <h1>Inspector</h1>
      <p className="sub">What the AI computed, how its agents compare, and how the learning agent was trained.</p>
      <div className="stack">
        <Kpis log={log} />
        <Benchmark />
        <RegressionLab />
        <SearchLab board={last ? last.board : PRESET} />
        <section className="card">
          <div className="between">
            <h2>Decision log</h2>
            <button className="btn" onClick={clearDecisions} disabled={!log.length}>Clear</button>
          </div>
          {log.length === 0 ? <p className="note">Play a game and every AI decision appears here, with the value it gave each open cell.</p> : (
            <ol className="log">
              {log.map((d) => (
                <li key={d.id} className="entry">
                  <Grid board={d.board} pick={d.result.move} pickMark={d.aiMark} scores={d.result.scores} />
                  <div>
                    <b>{d.agent}</b>
                    <p className="note">{REASONS[d.result.reason] ?? REASONS.solid}</p>
                    <p className="stat">eval {d.result.value.toFixed(2)} · {d.result.nodes ? `${d.result.nodes.toLocaleString()} positions · ` : ""}{d.result.time_ms} ms</p>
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
