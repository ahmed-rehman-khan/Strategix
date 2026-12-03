import { useEffect, useState } from "react";
import { labCsp, labSearch, type CspLab, type Heuristic, type SearchLab } from "../api";
import { MazeCanvas } from "../components/MazeCanvas";
import { Seg } from "../components/Seg";
import { useSettings } from "../settings";

const SPEEDS = [{ id: 0.4, label: "Slow" }, { id: 1.5, label: "Normal" }, { id: 5, label: "Fast" }];
const HEURISTICS: { id: Heuristic; label: string }[] = [
  { id: "manhattan", label: "Manhattan" }, { id: "euclidean", label: "Euclidean" }, { id: "weighted", label: "Weighted ×3" },
];
const FAILED = "Could not reach the engine. Check your connection and try again.";
const randomSeed = () => Math.floor(Math.random() * 100000);

function PathfindingLab() {
  const { s: settings } = useSettings();
  const [seed, setSeed] = useState(7);
  const [mud, setMud] = useState(true);
  const [heuristic, setHeuristic] = useState<Heuristic>("manhattan");
  const [speed, setSpeed] = useState(1.5);
  const [data, setData] = useState<SearchLab | null>(null);
  const [error, setError] = useState("");
  const [step, setStep] = useState(0);
  const [playing, setPlaying] = useState(false);
  const total = data ? Math.max(...data.results.map((r) => r.expanded.length)) + 20 : 0;

  useEffect(() => {
    setData(null); setError("");
    labSearch({ size: 21, seed, mud: mud ? 0.25 : 0, heuristic })
      .then((d) => {
        setData(d);
        const still = settings.motion === "reduced";
        setStep(still ? Infinity : 0);
        setPlaying(!still);
      })
      .catch(() => setError(FAILED));
  }, [seed, mud, heuristic]);

  useEffect(() => {
    if (!playing || !data) return;
    let raf = 0;
    const tick = () => {
      setStep((s) => {
        if (s + speed >= total) { setPlaying(false); return total; }
        return s + speed;
      });
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [playing, data, total, speed]);

  const best = data ? Math.min(...data.results.filter((r) => r.found).map((r) => r.cost)) : 0;
  return (
    <>
      <section className="card">
        <p className="note flush">Four search algorithms solve the same maze. Cells they explore are tinted; the finished route is drawn in sand. Muddy cells (darker) cost 5 to enter, ordinary cells cost 1.</p>
        <div className="ctrl">
          <button className="btn primary" onClick={() => setSeed(randomSeed())}>New maze</button>
          <button className="btn" onClick={() => { setStep(0); setPlaying(true); }} disabled={!data}>Replay</button>
          <button className="btn" onClick={() => setPlaying((p) => !p)} disabled={!data || step >= total}>{playing ? "Pause" : "Play"}</button>
          <Seg label="Speed" value={speed} options={SPEEDS} onChange={setSpeed} />
          <label className="check"><input type="checkbox" checked={mud} onChange={(e) => setMud(e.target.checked)} />Muddy terrain</label>
        </div>
        <div className="ctrl">
          <span className="ctrl-label">A* heuristic</span>
          <Seg label="A* heuristic" value={heuristic} options={HEURISTICS} onChange={setHeuristic} />
        </div>
        {heuristic === "weighted" && <p className="note">Weighted ×3 overestimates the remaining cost, so it is not admissible: A* may now return a costlier path than uniform-cost search.</p>}
        {data && <input className="range" type="range" min={0} max={total} value={Math.min(step, total)} onChange={(e) => { setPlaying(false); setStep(Number(e.target.value)); }} aria-label="Step through the search" />}
      </section>
      {error && <p className="err" role="alert">{error}</p>}
      {!data && !error && <p className="note">Generating maze…</p>}
      {data && (
        <>
          <div className="lab-grid">
            {data.results.map((r) => {
              const shown = Math.min(Math.floor(step), r.expanded.length);
              const done = shown >= r.expanded.length;
              return (
                <section key={r.name} className="card lab-card">
                  <h2>{r.name === "A*" ? `A* (${heuristic})` : r.name}</h2>
                  <MazeCanvas grid={data.grid} start={data.start} goal={data.goal} expanded={r.expanded} shown={shown} path={done ? r.path : null}
                    label={`${r.name}: ${shown} cells explored${done ? `, path cost ${r.cost}` : ""}`} />
                  <p className="stat">{done ? `${r.expanded.length} cells explored · cost ${r.cost}` : `${shown} cells explored…`}</p>
                </section>
              );
            })}
          </div>
          <p className="legend"><i className="k a" />Start <i className="k warn" />Goal <i className="k expl" />Explored <i className="k path" />Route <i className="k mud" />Mud</p>
          <section className="card">
            <h2>Results</h2>
            <div className="scroll">
              <table className="tbl">
                <thead><tr><th>Algorithm</th><th>Route cost</th><th>Steps</th><th>Cells explored</th><th>Peak frontier</th><th>ms</th><th>Verdict</th></tr></thead>
                <tbody>
                  {data.results.map((r) => (
                    <tr key={r.name}>
                      <td className="name">{r.name}</td><td>{r.cost}</td><td>{r.path.length - 1}</td><td>{r.expanded.length}</td><td>{r.max_frontier}</td><td>{r.ms}</td>
                      <td className={r.cost === best ? "ok" : "bad"}>{r.cost === best ? "Optimal" : `+${r.cost - best} cost`}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="note">Breadth-first finds the route with the fewest steps but ignores mud. Depth-first finds a route quickly, with no guarantee about its length. Uniform-cost and A* with an admissible heuristic find the cheapest route, and A* explores fewer cells because the heuristic points it at the goal.</p>
          </section>
        </>
      )}
    </>
  );
}

function DomainChart({ before, after }: { before: number[]; after: number[] }) {
  const W = 520, H = 150, P = 8, B = 22;
  const max = Math.max(...before);
  const bw = (W - 2 * P) / before.length;
  const h = (v: number) => (v / max) * (H - B - 8);
  return (
    <svg className="chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Candidate cells per step before and after AC-3">
      {before.map((b, i) => (
        <g key={i}>
          <rect className="bar-before" x={P + i * bw + 1} y={H - B - h(b)} width={bw - 2} height={h(b)} rx="2" />
          <rect className="bar-after" x={P + i * bw + 1} y={H - B - h(after[i])} width={bw - 2} height={Math.max(h(after[i]), 1)} rx="2" />
        </g>
      ))}
      <text className="ax" x={P} y={H - 6}>step 0</text>
      <text className="ax" x={W - P} y={H - 6} textAnchor="end">step {before.length - 1}</text>
    </svg>
  );
}

function CspSection() {
  const [seed, setSeed] = useState(1);
  const [slack, setSlack] = useState(1);
  const [data, setData] = useState<CspLab | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    setData(null); setError("");
    labCsp({ size: 13, seed, slack }).then(setData).catch(() => setError(FAILED));
  }, [seed, slack]);

  const before = data ? data.domain_sizes.before.reduce((a, b) => a + b, 0) : 0;
  const after = data ? data.domain_sizes.after.reduce((a, b) => a + b, 0) : 0;
  return (
    <>
      <section className="card">
        <p className="note flush">The maze becomes a constraint satisfaction problem. <b>Variables:</b> the cell visited at each step. <b>Domains:</b> every open cell. <b>Constraints:</b> start and goal are fixed, consecutive cells are neighbours, and no cell is visited twice. The task is a route of exactly the chosen length.</p>
        <div className="ctrl">
          <button className="btn primary" onClick={() => setSeed(randomSeed())}>New maze</button>
          <Seg label="Route length" value={slack} onChange={setSlack} options={[0, 1, 2, 3, 4].map((k) => ({ id: k, label: k === 0 ? "Shortest" : `+${2 * k}` }))} />
        </div>
      </section>
      {error && <p className="err" role="alert">{error}</p>}
      {!data && !error && <p className="note">Solving…</p>}
      {data && (
        <>
          <div className="lab-grid">
            <section className="card lab-card">
              <h2>Where a {data.length}-step route can go</h2>
              <MazeCanvas grid={data.grid} start={data.start} goal={data.goal} heat={data.support} path={data.solution} label="Heat map of cells that remain possible after AC-3, with the solution route" />
              <p className="stat">Brighter cells are possible at more steps. Dimmed cells were eliminated by AC-3.</p>
            </section>
            <section className="card lab-card">
              <h2>AC-3 domain reduction</h2>
              <p className="why">{after} of {before} candidates remain</p>
              <p className="note">{Math.round((1 - after / before) * 100)}% of the possible (step, cell) pairs were removed in {data.ac3.revisions.toLocaleString()} arc revisions, in {data.ac3.ms} ms, before any search began.</p>
              <DomainChart before={data.domain_sizes.before} after={data.domain_sizes.after} />
              <p className="legend"><i className="k b0" />Before <i className="k a" />After AC-3 · one bar per step</p>
              {!data.solution && <p className="err">{data.ac3.wipeout || data.runs.every((r) => !r.timed_out) ? `No route of exactly ${data.length} steps exists in this maze.` : "No route found within the search limit."}</p>}
            </section>
          </div>
          <section className="card">
            <h2>Search strategies</h2>
            <div className="scroll">
              <table className="tbl">
                <thead><tr><th>Strategy</th><th>Search nodes</th><th>Backtracks</th><th>ms</th><th>Result</th></tr></thead>
                <tbody>
                  {data.runs.map((r) => (
                    <tr key={r.name}>
                      <td className="name">{r.name}</td><td>{r.nodes.toLocaleString()}</td><td>{r.backtracks.toLocaleString()}</td><td>{r.ms}</td>
                      <td className={r.solved ? "ok" : "bad"}>{r.solved ? "Solved" : r.timed_out ? "Gave up" : "No solution"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="note">Plain backtracking assigns steps in order and retreats when stuck. MRV picks the step with the fewest candidates first. Running AC-3 first removes impossible cells up front. MAC runs AC-3 again after every assignment and combines it with MRV, which usually finds the route with almost no backtracking.</p>
          </section>
        </>
      )}
    </>
  );
}

export default function Lab() {
  const [tab, setTab] = useState<"search" | "csp">("search");
  return (
    <>
      <h1>Algorithm Lab</h1>
      <p className="sub">Watch the search and constraint algorithms from the course work on a maze.</p>
      <div className="stack">
        <Seg label="Lab" value={tab} onChange={setTab} options={[{ id: "search", label: "Pathfinding" }, { id: "csp", label: "Constraint satisfaction" }]} />
        {tab === "search" ? <PathfindingLab /> : <CspSection />}
      </div>
    </>
  );
}
