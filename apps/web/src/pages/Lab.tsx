import { useEffect, useRef, useState } from "react";
import { labCsp, labSearch, type Cell, type CspLab, type CspRun, type Heuristic, type SearchLab } from "../api";
import { MazeCanvas } from "../components/MazeCanvas";
import { Seg } from "../components/Seg";
import { useSettings } from "../settings";

const SPEEDS = [{ id: 0.6, label: "Slow" }, { id: 1.5, label: "Normal" }, { id: 5, label: "Fast" }];
const HEURISTICS: { id: Heuristic; label: string }[] = [
  { id: "manhattan", label: "Manhattan" }, { id: "euclidean", label: "Euclidean" }, { id: "weighted", label: "Overestimate ×3" },
];
const FAILED = "Could not reach the engine. Check your connection and try again.";
const CSP_FRAMES = 500;
const randomSeed = () => Math.floor(Math.random() * 100000);

interface Fullscreen { full: boolean; toggle: () => void }

function usePlayback(total: number, speed: number) {
  const [step, setStep] = useState(0);
  const [playing, setPlaying] = useState(false);
  useEffect(() => {
    if (!playing) return;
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
  }, [playing, total, speed]);
  return { step, setStep, playing, setPlaying };
}

function Transport(p: { ready: boolean; playing: boolean; step: number; total: number; speed: number; fs: Fullscreen;
  onSpeed: (v: number) => void; onPlay: () => void; onReplay: () => void; onScrub: (v: number) => void }) {
  return (
    <>
      <button className="btn" onClick={p.onReplay} disabled={!p.ready}>Replay</button>
      <button className="btn" onClick={p.onPlay} disabled={!p.ready || p.step >= p.total}>{p.playing ? "Pause" : "Play"}</button>
      <Seg label="Speed" value={p.speed} options={SPEEDS} onChange={p.onSpeed} />
      <button className="btn" onClick={p.fs.toggle}>{p.fs.full ? "Exit full screen" : "Full screen"}</button>
      {p.ready && <input className="range scrub" type="range" min={0} max={p.total} step="any" value={Math.min(p.step, p.total)} onChange={(e) => p.onScrub(Number(e.target.value))} aria-label="Scrub through the animation" />}
    </>
  );
}

function PathfindingLab({ fs }: { fs: Fullscreen }) {
  const { s: settings } = useSettings();
  const [seed, setSeed] = useState(7);
  const [mud, setMud] = useState(true);
  const [heuristic, setHeuristic] = useState<Heuristic>("manhattan");
  const [speed, setSpeed] = useState(1.5);
  const [data, setData] = useState<SearchLab | null>(null);
  const [error, setError] = useState("");
  const total = data ? Math.max(...data.results.map((r) => Math.max(r.expanded.length, r.expanded_back.length))) + 20 : 0;
  const pb = usePlayback(total, speed);

  useEffect(() => {
    setData(null); setError("");
    labSearch({ size: 21, seed, mud: mud ? 0.25 : 0, heuristic })
      .then((d) => {
        setData(d);
        const still = settings.motion === "reduced";
        pb.setStep(still ? Infinity : 0);
        pb.setPlaying(!still);
      })
      .catch(() => setError(FAILED));
  }, [seed, mud, heuristic]);

  const best = data ? Math.min(...data.results.filter((r) => r.found).map((r) => r.cost)) : 0;
  return (
    <>
      <section className="card bar-card">
        <div className="ctrl first">
          <button className="btn primary" onClick={() => setSeed(randomSeed())}>New maze</button>
          <Transport ready={!!data} playing={pb.playing} step={pb.step} total={total} speed={speed} fs={fs} onSpeed={setSpeed}
            onPlay={() => pb.setPlaying((v) => !v)} onReplay={() => { pb.setStep(0); pb.setPlaying(true); }}
            onScrub={(v) => { pb.setPlaying(false); pb.setStep(v); }} />
        </div>
        <div className="ctrl">
          <span className="ctrl-label">Heuristic (informed searches)</span>
          <Seg label="Heuristic" value={heuristic} options={HEURISTICS} onChange={setHeuristic} />
          <label className="check"><input type="checkbox" checked={mud} onChange={(e) => setMud(e.target.checked)} />Muddy terrain</label>
        </div>
        {heuristic === "weighted" && <p className="note">Overestimate ×3 multiplies the estimate by three, so it is not admissible: A*, IDA* and Weighted A* may now return a costlier route than uniform-cost search.</p>}
        <details className="about"><summary>About this lab</summary>
          <p className="note">Eight search algorithms solve the same maze at once. Tinted cells are what each one has explored, and the finished route is drawn in terracotta. Grey-brown cells are mud: entering one costs 5, any other open cell costs 1. Uniform-cost search and Dijkstra's algorithm are the same procedure on a graph like this (both expand the cheapest frontier cell first), so they share one panel. Weighted A* and Bidirectional search are widely used in practice but are not part of the course.</p>
        </details>
      </section>
      {error && <p className="err" role="alert">{error}</p>}
      {!data && !error && <p className="note">Generating maze…</p>}
      {data && (
        <>
          <div className="lab-grid six">
            {data.results.map((r) => {
              const shown = Math.min(Math.floor(pb.step), r.expanded.length);
              const shownBack = Math.min(Math.floor(pb.step), r.expanded_back.length);
              const done = shown >= r.expanded.length && shownBack >= r.expanded_back.length;
              return (
                <section key={r.name} className="card lab-card">
                  <h2>{r.name}</h2>
                  <MazeCanvas grid={data.grid} start={data.start} goal={data.goal} expanded={r.expanded} shown={shown} expandedBack={r.expanded_back} shownBack={shownBack} path={done ? r.path : null}
                    label={`${r.name}: ${shown} cells explored${done ? `, route cost ${r.cost}` : ""}`} />
                  <p className="stat">{done ? `${r.nodes.toLocaleString()} expansions · cost ${r.cost}` : `${shown} cells explored…`}</p>
                </section>
              );
            })}
          </div>
          <p className="legend"><i className="k ra" />Start <i className="k s1" />Goal <i className="k expl" />Explored <i className="k path" />Route <i className="k mud" />Mud (cost 5) <i className="k back" />Explored from the goal</p>
          <section className="card">
            <h2>Results</h2>
            <div className="scroll">
              <table className="tbl">
                <thead><tr><th>Algorithm</th><th>Route cost</th><th>Steps</th><th>Expansions</th><th>Peak frontier</th><th>ms</th><th>Verdict</th></tr></thead>
                <tbody>
                  {data.results.map((r) => (
                    <tr key={r.name}>
                      <td className="name">{r.name}</td><td>{r.cost}</td><td>{r.path.length - 1}</td><td>{r.nodes.toLocaleString()}</td><td>{r.max_frontier}</td><td>{r.ms}</td>
                      <td className={r.cost === best ? "ok" : "bad"}>{r.cost === best ? "Optimal" : `+${r.cost - best} cost`}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="note">Breadth-first finds the fewest steps but ignores mud. Depth-first is quick but gives no guarantee. Uniform-cost, A* (admissible heuristic), IDA* and Bidirectional search all find the cheapest route; A* needs fewer expansions than uniform-cost because the heuristic points it at the goal, and Bidirectional search meets in the middle, so each half searches a smaller area. IDA* keeps only the current route in memory but re-expands cells every iteration, so its expansion count is far above its distinct cells. Greedy best-first follows the heuristic alone: fast, but often costlier. Weighted A* trades some optimality for speed, and its route costs at most twice the optimum.</p>
          </section>
        </>
      )}
    </>
  );
}

function replay(trace: number[][], k: number, n: number) {
  const cells: (Cell | null)[] = Array<Cell | null>(n).fill(null);
  let placed = 0, deepest = 0, retreats = 0;
  for (let i = 0; i < k; i++) {
    const [kind, v, r, c] = trace[i];
    if (kind === 0) {
      if (!cells[v]) placed++;
      cells[v] = [r, c];
      deepest = Math.max(deepest, placed);
    } else {
      if (cells[v]) placed--;
      cells[v] = null;
      retreats++;
    }
  }
  return { cells, placed, deepest, retreats };
}

function DomainChart({ before, node, after }: { before: number[]; node: number[]; after: number[] }) {
  const W = 520, H = 150, P = 8, B = 22;
  const max = Math.max(...before);
  const bw = (W - 2 * P) / before.length;
  const h = (v: number) => (v / max) * (H - B - 8);
  const bar = (cls: string, i: number, v: number) => (
    <rect className={cls} x={P + i * bw + 1} y={H - B - h(v)} width={bw - 2} height={Math.max(h(v), 1)} rx="2" />
  );
  return (
    <svg className="chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Candidate cells per step before pruning, after node consistency and after AC-3">
      {before.map((b, i) => <g key={i}>{bar("bar-before", i, b)}{bar("bar-node", i, node[i])}{bar("bar-after", i, after[i])}</g>)}
      <text className="ax" x={P} y={H - 6}>step 0</text>
      <text className="ax" x={W - P} y={H - 6} textAnchor="end">step {before.length - 1}</text>
    </svg>
  );
}

function StrategyCard({ run, data, progress }: { run: CspRun; data: CspLab; progress: number }) {
  const n = data.length + 1;
  const k = Math.floor(progress * run.trace.length);
  const done = k >= run.trace.length;
  const { cells: a, placed, deepest, retreats } = replay(run.trace, k, n);
  const prefix: Cell[] = [];
  for (const cell of a) { if (!cell) break; prefix.push(cell); }
  const dots = a.slice(prefix.length).filter((c): c is Cell => c !== null);
  const result = run.solved ? "Solved" : run.timed_out ? "Gave up" : "No solution";
  return (
    <section className="card lab-card">
      <h2>{run.name}</h2>
      <MazeCanvas grid={data.grid} start={data.start} goal={data.goal} path={prefix} dots={dots}
        label={`${run.name}: ${placed} of ${n} steps assigned`} />
      <p className="stat">
        {done ? <><b className={run.solved ? "ok" : "bad"}>{result}</b> · {run.nodes.toLocaleString()} nodes · {run.backtracks.toLocaleString()} backtracks{run.truncated ? " · animation cut short" : ""}</>
          : `${placed}/${n} placed · deepest ${deepest} · ${retreats.toLocaleString()} retreats`}
      </p>
    </section>
  );
}

function CspSection({ fs }: { fs: Fullscreen }) {
  const { s: settings } = useSettings();
  const [seed, setSeed] = useState(1);
  const [slack, setSlack] = useState(1);
  const [speed, setSpeed] = useState(1.5);
  const [data, setData] = useState<CspLab | null>(null);
  const [error, setError] = useState("");
  const pb = usePlayback(CSP_FRAMES, speed);

  useEffect(() => {
    setData(null); setError("");
    labCsp({ size: 13, seed, slack })
      .then((d) => {
        setData(d);
        const still = settings.motion === "reduced";
        pb.setStep(still ? CSP_FRAMES : 0);
        pb.setPlaying(!still);
      })
      .catch(() => setError(FAILED));
  }, [seed, slack]);

  const before = data ? data.domain_sizes.before.reduce((a, b) => a + b, 0) : 0;
  const after = data ? data.domain_sizes.after.reduce((a, b) => a + b, 0) : 0;
  const progress = Math.min(1, pb.step / CSP_FRAMES);
  return (
    <>
      <section className="card bar-card">
        <div className="ctrl first">
          <button className="btn primary" onClick={() => setSeed(randomSeed())}>New maze</button>
          <Transport ready={!!data} playing={pb.playing} step={pb.step} total={CSP_FRAMES} speed={speed} fs={fs} onSpeed={setSpeed}
            onPlay={() => pb.setPlaying((v) => !v)} onReplay={() => { pb.setStep(0); pb.setPlaying(true); }}
            onScrub={(v) => { pb.setPlaying(false); pb.setStep(v); }} />
        </div>
        <div className="ctrl">
          <span className="ctrl-label">Route length</span>
          <Seg label="Route length" value={slack} onChange={setSlack} options={[0, 1, 2, 3, 4].map((k) => ({ id: k, label: k === 0 ? "Shortest" : `+${2 * k} steps` }))} />
        </div>
        <details className="about"><summary>About this lab</summary>
          <p className="note"><b>Variables:</b> the cell visited at each step. <b>Domains:</b> every open cell. <b>Constraints:</b> the start and goal are fixed (unary), consecutive cells are neighbours and no cell repeats (binary). The task is a route of exactly the chosen length. Each panel shows one strategy searching live: the terracotta line is the route built so far, and when it shrinks the search has hit a dead end and is backtracking. Plain backtracking can retreat a long way, so its route may grow and collapse many times before it completes. All panels finish together, so compare the counters, not the speed.</p>
        </details>
      </section>
      {error && <p className="err" role="alert">{error}</p>}
      {!data && !error && <p className="note">Solving…</p>}
      {data && (
        <>
          <div className="lab-grid six">
            <section className="card lab-card">
              <h2>AC-3: where a {data.length}-step route can go</h2>
              <MazeCanvas grid={data.grid} start={data.start} goal={data.goal} heat={data.support} path={data.solution}
                label="Heat map of cells that remain possible after AC-3, with the solution route" />
              <p className="stat">Brighter cells fit more steps. Dimmed cells are eliminated.</p>
            </section>
            {data.runs.map((r) => <StrategyCard key={r.name} run={r} data={data} progress={progress} />)}
            <section className="card lab-card">
              <h2>AC-3 pruning</h2>
              <p className="why">{after} of {before} candidates remain</p>
              <DomainChart before={data.domain_sizes.before} node={data.domain_sizes.node} after={data.domain_sizes.after} />
              <p className="legend"><i className="k b0" />Before <i className="k nc" />Node consistency <i className="k a" />AC-3 · one bar per step</p>
              <p className="stat">Node consistency (step parity) keeps {data.domain_sizes.node.reduce((x, y) => x + y, 0)} of {before}; AC-3 then reduces that to {after} in {data.ac3.revisions.toLocaleString()} arc revisions ({data.ac3.ms} ms).</p>
              {!data.solution && <p className="err">{data.runs.every((r) => !r.timed_out) ? `No route of exactly ${data.length} steps exists in this maze.` : "No route found within the search limit."}</p>}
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
            <p className="note">Plain backtracking assigns steps in order and undoes the last choice at every dead end. Preprocessing with AC-3 (after node consistency) removes cells that can never be part of a route, so the same search has far fewer dead ends. Running AC-3 again after every assignment is constraint propagation inside the search: whole stretches of the route snap into place at once and it rarely backtracks.</p>
          </section>
        </>
      )}
    </>
  );
}

export default function Lab() {
  const [tab, setTab] = useState<"search" | "csp">("search");
  const root = useRef<HTMLDivElement>(null);
  const [full, setFull] = useState(false);
  useEffect(() => {
    const on = () => setFull(document.fullscreenElement === root.current);
    document.addEventListener("fullscreenchange", on);
    return () => document.removeEventListener("fullscreenchange", on);
  }, []);
  const fs: Fullscreen = {
    full,
    toggle: () => { if (document.fullscreenElement) void document.exitFullscreen(); else void root.current?.requestFullscreen(); },
  };
  return (
    <div ref={root} className="lab-root">
      <h1>Algorithm Lab</h1>
      <p className="sub">Watch the search and constraint algorithms from the course work on a maze.</p>
      <div className="stack">
        <Seg label="Lab" value={tab} onChange={setTab} options={[{ id: "search", label: "Pathfinding" }, { id: "csp", label: "Constraint satisfaction" }]} />
        {tab === "search" ? <PathfindingLab fs={fs} /> : <CspSection fs={fs} />}
      </div>
    </div>
  );
}
