import { useEffect, useRef, useState } from "react";
import {
  arenaPlay, arenaRatings, fetchArenaAgents, fetchArenaRun, fetchArenaRuns, saveArenaRun,
  type ArenaAgent, type ArenaGame, type ArenaRating, type ArenaRecord, type ArenaRun, type ArenaRunSummary,
} from "../api";
import { Seg } from "../components/Seg";
import { eloGap, wilson } from "../stats";

const GAME_NAME: Record<ArenaGame, string> = { tictactoe: "Tic-Tac-Toe", connect4: "Connect Four" };
const CHUNK: Record<ArenaGame, number> = { tictactoe: 20, connect4: 10 };
const pct = (x: number, d = 0) => `${(x * 100).toFixed(d)}%`;
const FAILED = "The engine stopped responding. Check your connection and try again.";
interface Acc { moves: number; ms: number; nodes: number }
const zero = (): Acc => ({ moves: 0, ms: 0, nodes: 0 });

function AgentSelect({ label, value, agents, onChange, disabled }: { label: string; value: string; agents: ArenaAgent[]; onChange: (v: string) => void; disabled: boolean }) {
  const agent = agents.find((a) => a.id === value);
  return (
    <label className="field">{label}
      <select className="input" value={value} onChange={(e) => onChange(e.target.value)} disabled={disabled}>
        {agents.map((a) => <option key={a.id} value={a.id}>{a.label}</option>)}
      </select>
      {agent && <span className="hint">{agent.note}</span>}
    </label>
  );
}

function Match({ game, agents, initial, onSaved }: { game: ArenaGame; agents: ArenaAgent[]; initial?: Record<string, unknown>; onSaved: () => void }) {
  const init = initial as { a: string; b: string; total: number; results: number[]; stats: { a: Acc; b: Acc } } | undefined;
  const preferred = game === "tictactoe" ? ["search-medium", "learner-v3"] : ["search-d6", "mcts-400"];
  const pick = (id: string, fallback: number) => agents.find((x) => x.id === id)?.id ?? agents[fallback].id;
  const [a, setA] = useState(init?.a ?? pick(preferred[0], 0));
  const [b, setB] = useState(init?.b ?? pick(preferred[1], 1));
  const [total, setTotal] = useState(init?.total ?? 100);
  const [results, setResults] = useState<number[]>(init?.results ?? []);
  const [acc, setAcc] = useState<{ a: Acc; b: Acc }>(init?.stats ?? { a: zero(), b: zero() });
  const [running, setRunning] = useState(false);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(!!init);
  const stop = useRef(false);
  const label = (id: string) => agents.find((x) => x.id === id)?.label ?? id;

  async function run() {
    stop.current = false;
    setRunning(true); setResults([]); setAcc({ a: zero(), b: zero() }); setError(""); setSaved(false);
    const seed = Math.floor(Math.random() * 1_000_000), local = { a: zero(), b: zero() };
    let offset = 0;
    try {
      while (offset < total && !stop.current) {
        const r = await arenaPlay({ game, a, b, games: Math.min(CHUNK[game], total - offset), seed, offset });
        if (r.played === 0) break;
        for (const s of ["a", "b"] as const) { local[s].moves += r[s].moves; local[s].ms += r[s].total_ms; local[s].nodes += r[s].total_nodes; }
        offset += r.played;
        setResults((prev) => [...prev, ...r.results.map((x) => x.score)]);
        setAcc({ a: { ...local.a }, b: { ...local.b } });
      }
    } catch { setError(FAILED); }
    setRunning(false);
  }

  const n = results.length;
  const wins = results.filter((s) => s === 1).length, draws = results.filter((s) => s === 0.5).length, losses = n - wins - draws;
  const points = wins + draws / 2, share = n ? points / n : 0.5;
  const [lo, hi] = wilson(points, n);
  const verdict = n < 10 ? "Play more games for a verdict." : lo > 0.5 ? `${label(a)} is stronger.` : hi < 0.5 ? `${label(b)} is stronger.` : "No clear difference yet.";
  let running_pts = 0;
  const line = results.map((s, i) => { running_pts += s; return running_pts / (i + 1); });
  const W = 520, H = 170, L = 48, R = 10, T = 10, B = 22;
  const sx = (i: number) => L + (i / Math.max(total, n, 1)) * (W - L - R), sy = (p: number) => T + (1 - p) * (H - T - B);

  async function save() {
    await saveArenaRun({ game, kind: "match", summary: { a: label(a), b: label(b), games: n, share, elo: eloGap(share) },
      data: { a, b, total, results, stats: acc } }).then(() => { setSaved(true); onSaved(); }).catch(() => setError("Could not save this run."));
  }

  return (
    <>
      <section className="card">
        <h2>Choose the players</h2>
        <div className="pair">
          <AgentSelect label="Player A" value={a} agents={agents} onChange={setA} disabled={running} />
          <span className="vs">vs</span>
          <AgentSelect label="Player B" value={b} agents={agents} onChange={setB} disabled={running} />
        </div>
        <div className="ctrl">
          <span className="ctrl-label">Games</span>
          <Seg label="Games" value={total} options={[20, 100, 300].map((v) => ({ id: v, label: String(v) }))} onChange={setTotal} />
          {running
            ? <button className="btn" onClick={() => { stop.current = true; }}>Stop</button>
            : <button className="btn primary" onClick={run}>Start match</button>}
          {!running && n > 0 && !saved && <button className="btn" onClick={save}>Save this run</button>}
          {saved && n > 0 && <span className="chip">Saved</span>}
        </div>
        <p className="note">Colours alternate every game, and each game starts with {game === "tictactoe" ? "one random move" : "two random moves"} so near-deterministic players do not repeat themselves.</p>
        {(running || n > 0) && <div className="progress" role="progressbar" aria-valuenow={n} aria-valuemax={total}><i style={{ width: `${Math.min(100, (n / total) * 100)}%` }} /></div>}
        {error && <p className="err" role="alert">{error}</p>}
      </section>
      {n > 0 && (
        <>
          <section className="card reveal">
            <div className="scoreboard">
              <div><b>{wins}</b><span>{label(a)} wins</span></div>
              <div><b>{draws}</b><span>draws</span></div>
              <div><b>{losses}</b><span>{label(b)} wins</span></div>
            </div>
            <div className="stackbar" aria-hidden="true"><i className="w" style={{ width: pct(wins / n) }} /><i className="d" style={{ width: pct(draws / n) }} /><i className="l" style={{ width: pct(losses / n) }} /></div>
            <p className="why">{label(a)} scores {pct(share, 1)} over {n} games, about {Math.round(eloGap(share))} Elo {eloGap(share) >= 0 ? "ahead of" : "behind"} {label(b)}.</p>
            <p className="note">95% interval for the score: {pct(lo)} to {pct(hi)}. <b>{verdict}</b></p>
          </section>
          <div className="mlgrid">
            <section className="card reveal">
              <h2>Score as the match goes on</h2>
              <svg className="chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Player A's running score share over the match">
                {[0, 0.5, 1].map((p) => <g key={p}><line className="grid" x1={L} x2={W - R} y1={sy(p)} y2={sy(p)} /><text className="ax" x={L - 6} y={sy(p) + 4} textAnchor="end">{pct(p)}</text></g>)}
                {n > 1 && <path className="ln a" d={line.map((p, i) => `${i ? "L" : "M"}${sx(i + 1)} ${sy(p)}`).join(" ")} />}
              </svg>
              <p className="legend">Running score of {label(a)}. Early games swing wildly; the line settles as the sample grows.</p>
              <h3>Every game</h3>
              <div className="form">{results.map((s, i) => <i key={i} className={s === 1 ? "w" : s === 0.5 ? "d" : "l"} title={`Game ${i + 1}: ${s === 1 ? label(a) + " won" : s === 0.5 ? "draw" : label(b) + " won"}`} />)}</div>
              <p className="legend"><i className="k win" />{label(a)} won <i className="k draw" />Draw <i className="k loss" />{label(b)} won</p>
            </section>
            <section className="card reveal">
              <h2>Effort per move</h2>
              <div className="scroll">
                <table className="tbl dense">
                  <thead><tr><th>Player</th><th>Moves</th><th>Avg ms</th><th>Avg positions</th></tr></thead>
                  <tbody>
                    {([["a", a], ["b", b]] as const).map(([s, id]) => (
                      <tr key={s}><td className="name">{label(id)}</td><td>{acc[s].moves.toLocaleString()}</td><td>{acc[s].moves ? (acc[s].ms / acc[s].moves).toFixed(2) : "–"}</td><td>{acc[s].nodes ? Math.round(acc[s].nodes / acc[s].moves).toLocaleString() : "no search"}</td></tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="note">Strength costs effort: compare how much each player searched per move with how often it won.</p>
            </section>
          </div>
        </>
      )}
    </>
  );
}

function Tournament({ game, agents, initial, onSaved }: { game: ArenaGame; agents: ArenaAgent[]; initial?: Record<string, unknown>; onSaved: () => void }) {
  const init = initial as { selected: string[]; perPair: number; records: ArenaRecord[]; ratings: ArenaRating[] } | undefined;
  const [selected, setSelected] = useState<string[]>(init?.selected ?? agents.filter((x) => !x.slow).map((x) => x.id));
  const [perPair, setPerPair] = useState(init?.perPair ?? (game === "tictactoe" ? 20 : 10));
  const [records, setRecords] = useState<ArenaRecord[]>(init?.records ?? []);
  const [ratings, setRatings] = useState<ArenaRating[]>(init?.ratings ?? []);
  const [progress, setProgress] = useState({ done: 0, total: 0 });
  const [running, setRunning] = useState(false);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(!!init);
  const stop = useRef(false);
  const name = (id: string) => agents.find((x) => x.id === id)?.label ?? id;
  const family = (id: string) => agents.find((x) => x.id === id)?.family ?? "";

  async function run() {
    const ids = selected;
    if (ids.length < 2) return;
    const pairs = ids.flatMap((x, i) => ids.slice(i + 1).map((y) => [x, y] as const));
    const totalGames = pairs.length * perPair, seed = Math.floor(Math.random() * 1_000_000);
    stop.current = false;
    setRunning(true); setRecords([]); setRatings([]); setProgress({ done: 0, total: totalGames }); setSaved(false); setError("");
    const recs: ArenaRecord[] = [];
    let done = 0;
    try {
      for (const [x, y] of pairs) {
        if (stop.current) break;
        const rec = { a: x, b: y, wins_a: 0, draws: 0, wins_b: 0 };
        recs.push(rec);
        let offset = 0;
        while (offset < perPair && !stop.current) {
          const r = await arenaPlay({ game, a: x, b: y, games: Math.min(CHUNK[game], perPair - offset), seed, offset });
          if (r.played === 0) break;
          for (const g of r.results) { if (g.score === 1) rec.wins_a++; else if (g.score === 0) rec.wins_b++; else rec.draws++; }
          offset += r.played; done += r.played;
          setProgress({ done, total: totalGames });
          setRecords(recs.map((q) => ({ ...q })));
        }
        setRatings(await arenaRatings(ids, recs.filter((q) => q.wins_a + q.draws + q.wins_b > 0)));
      }
    } catch { setError(FAILED); }
    setRunning(false);
  }

  const shareOf = (row: string, col: string) => {
    const r = records.find((q) => (q.a === row && q.b === col) || (q.a === col && q.b === row));
    if (!r) return null;
    const n = r.wins_a + r.draws + r.wins_b;
    return n ? (r.a === row ? r.wins_a + r.draws / 2 : r.wins_b + r.draws / 2) / n : null;
  };
  const order = ratings.map((r) => r.id);
  const top = ratings[0]?.elo ?? 1500, bottom = ratings.at(-1)?.elo ?? 1500;

  async function save() {
    await saveArenaRun({ game, kind: "tournament", summary: { winner: ratings[0] ? name(ratings[0].id) : "", agents: selected.length, games: progress.done },
      data: { selected, perPair, records, ratings } }).then(() => { setSaved(true); onSaved(); }).catch(() => setError("Could not save this run."));
  }

  return (
    <>
      <section className="card">
        <h2>Round-robin tournament</h2>
        <p className="note flush">Every selected player meets every other player. Ratings come from a Bradley-Terry fit of all the results, shown on the Elo scale with the average player at 1500.</p>
        <div className="picks">
          {agents.map((x) => (
            <label key={x.id} className="check">
              <input type="checkbox" disabled={running} checked={selected.includes(x.id)} onChange={(e) => setSelected((s) => (e.target.checked ? [...s, x.id] : s.filter((i) => i !== x.id)))} />
              {x.label}{x.slow ? " (slow)" : ""}
            </label>
          ))}
        </div>
        <div className="ctrl">
          <span className="ctrl-label">Games per pairing</span>
          <Seg label="Games per pairing" value={perPair} options={(game === "tictactoe" ? [10, 20, 60] : [4, 10, 20]).map((v) => ({ id: v, label: String(v) }))} onChange={setPerPair} />
          {running ? <button className="btn" onClick={() => { stop.current = true; }}>Stop</button>
            : <button className="btn primary" onClick={run} disabled={selected.length < 2}>Start tournament</button>}
          {!running && ratings.length > 0 && !saved && <button className="btn" onClick={save}>Save this run</button>}
          {saved && ratings.length > 0 && <span className="chip">Saved</span>}
        </div>
        {progress.total > 0 && <div className="progress" role="progressbar" aria-valuenow={progress.done} aria-valuemax={progress.total}><i style={{ width: `${(progress.done / progress.total) * 100}%` }} /></div>}
        {progress.total > 0 && <p className="note">{progress.done.toLocaleString()} of {progress.total.toLocaleString()} games played.</p>}
        {error && <p className="err" role="alert">{error}</p>}
      </section>
      {ratings.length > 0 && (
        <>
          <section className="card reveal">
            <h2>Leaderboard</h2>
            <div className="scroll">
              <table className="tbl dense">
                <thead><tr><th>#</th><th>Player</th><th>Type</th><th>Elo</th><th></th><th>Score</th></tr></thead>
                <tbody>
                  {ratings.map((r, i) => (
                    <tr key={r.id}>
                      <td>{i + 1}</td><td className="name">{name(r.id)}</td><td>{family(r.id)}</td><td>{Math.round(r.elo)}</td>
                      <td className="barcell"><span className="track"><i style={{ width: `${top === bottom ? 100 : 8 + ((r.elo - bottom) / (top - bottom)) * 92}%` }} /></span></td>
                      <td>{r.games ? pct(r.points / r.games) : "–"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
          <section className="card reveal">
            <h2>Head-to-head results</h2>
            <p className="note flush">Each cell is the score of the row player against the column player. Green means the row player is ahead.</p>
            <div className="scroll">
              <table className="tbl dense matrix">
                <thead><tr><th></th>{order.map((id) => <th key={id} title={name(id)}>{name(id).replace("Search AI · ", "S · ").replace("Learning AI · ", "L · ").replace("Learned correction · ", "LC · ").replace("MCTS · ", "M · ")}</th>)}</tr></thead>
                <tbody>
                  {order.map((row) => (
                    <tr key={row}>
                      <td className="name">{name(row)}</td>
                      {order.map((col) => {
                        const s = row === col ? null : shareOf(row, col);
                        return <td key={col} className="mcell" style={s === null ? undefined : { background: `color-mix(in srgb, ${s >= 0.5 ? "var(--good)" : "var(--bad)"} ${Math.round(Math.abs(s - 0.5) * 120)}%, transparent)` }}>{row === col ? "–" : s === null ? "" : pct(s)}</td>;
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </>
      )}
    </>
  );
}

function SavedRuns({ refresh, onOpen }: { refresh: number; onOpen: (run: ArenaRun) => void }) {
  const [runs, setRuns] = useState<ArenaRunSummary[] | null>(null);
  useEffect(() => { fetchArenaRuns().then(setRuns).catch(() => setRuns([])); }, [refresh]);
  if (!runs || runs.length === 0) return null;
  return (
    <section className="card">
      <h2>Saved runs</h2>
      <ol className="log">
        {runs.map((r) => (
          <li key={r.id} className="entry">
            <span className="chip">{r.kind === "match" ? "Match" : "Tournament"}</span>
            <div>
              <b>{GAME_NAME[r.game]}</b>
              <p className="stat">{r.kind === "match"
                ? `${String(r.summary.a)} vs ${String(r.summary.b)} · ${pct(Number(r.summary.share))} over ${String(r.summary.games)} games`
                : `Winner ${String(r.summary.winner)} · ${String(r.summary.agents)} players · ${Number(r.summary.games).toLocaleString()} games`} · {new Date(r.created_at).toLocaleString()}</p>
            </div>
            <button className="btn" onClick={() => fetchArenaRun(r.id).then(onOpen)}>View</button>
          </li>
        ))}
      </ol>
    </section>
  );
}

export default function Arena() {
  const [game, setGame] = useState<ArenaGame>("tictactoe");
  const [mode, setMode] = useState<"match" | "tournament">("match");
  const [agents, setAgents] = useState<ArenaAgent[]>([]);
  const [loaded, setLoaded] = useState<ArenaRun | null>(null);
  const [refresh, setRefresh] = useState(0);
  const [failed, setFailed] = useState(false);
  useEffect(() => { setAgents([]); setFailed(false); fetchArenaAgents(game).then(setAgents).catch(() => setFailed(true)); }, [game]);
  const initial = loaded && loaded.game === game && loaded.kind === mode ? loaded.data : undefined;
  const key = `${game}-${mode}-${loaded?.id ?? 0}`;
  return (
    <>
      <h1>Arena</h1>
      <p className="sub">Put any two AI players against each other, or run a whole tournament, and see who is really stronger.</p>
      <div className="stack">
        <div className="ctrl first">
          <Seg label="Game" value={game} onChange={(g) => { setLoaded(null); setGame(g); }} options={[{ id: "tictactoe", label: "Tic-Tac-Toe" }, { id: "connect4", label: "Connect Four" }]} />
          <Seg label="Mode" value={mode} onChange={(m) => { setLoaded(null); setMode(m); }} options={[{ id: "match", label: "Head to head" }, { id: "tournament", label: "Tournament" }]} />
        </div>
        {failed && <p className="err">Could not load the players. Check your connection and try again.</p>}
        {agents.length > 0 && (mode === "match"
          ? <Match key={key} game={game} agents={agents} initial={initial} onSaved={() => setRefresh((n) => n + 1)} />
          : <Tournament key={key} game={game} agents={agents} initial={initial} onSaved={() => setRefresh((n) => n + 1)} />)}
        <SavedRuns refresh={refresh} onOpen={(run) => { setGame(run.game); setMode(run.kind); setLoaded(run); window.scrollTo({ top: 0, behavior: "smooth" }); }} />
      </div>
    </>
  );
}
