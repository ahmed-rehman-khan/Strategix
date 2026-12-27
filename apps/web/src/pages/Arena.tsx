import { useEffect, useRef, useState } from "react";
import {
  arenaPlay, arenaRatings, fetchArenaAgents, fetchArenaRun, fetchArenaRuns, saveArenaRun,
  type ArenaAgent, type ArenaGame, type ArenaRating, type ArenaRecord, type ArenaRun, type ArenaRunSummary,
} from "../api";
import { analyse, binomialP, effort, type GameRec } from "../arenaStats";
import { GameViewer } from "../components/GameViewer";
import { LlmExperiment } from "../components/LlmExperiment";
import { Seg } from "../components/Seg";

const GAME_NAME: Record<ArenaGame, string> = { tictactoe: "Tic-Tac-Toe", connect4: "Connect Four" };
const CHUNK: Record<ArenaGame, number> = { tictactoe: 20, connect4: 10 };
const pct = (x: number, d = 0) => `${(x * 100).toFixed(d)}%`;
const fmtP = (p: number) => (p < 0.001 ? "< 0.001" : p.toFixed(3));
const signed = (x: number) => `${x >= 0 ? "+" : "−"}${Math.abs(Math.round(x))}`;
const FAILED = "The engine stopped responding. Check your connection and try again.";
interface Eff { ms: number[]; nodes: number[] }
type Rec = ArenaRecord & { games: GameRec[] };
const plain = (r: Rec): ArenaRecord => ({ a: r.a, b: r.b, wins_a: r.wins_a, draws: r.draws, wins_b: r.wins_b });

function AgentSelect({ side, value, agents, onChange, disabled }: { side: "a" | "b"; value: string; agents: ArenaAgent[]; onChange: (v: string) => void; disabled: boolean }) {
  const agent = agents.find((x) => x.id === value);
  return (
    <div className={`player ${side}`}>
      <div className="player-top"><span className="badge">{side.toUpperCase()}</span>{agent && <span className="chip">{agent.family}</span>}</div>
      <select className="input" aria-label={`Player ${side.toUpperCase()}`} value={value} onChange={(e) => onChange(e.target.value)} disabled={disabled}>
        {agents.map((x) => <option key={x.id} value={x.id}>{x.label}</option>)}
      </select>
      {agent && <p className="note">{agent.note}</p>}
    </div>
  );
}

function RunningChart({ run, total, name }: { run: { share: number[]; low: number[]; high: number[] }; total: number; name: string }) {
  const W = 520, H = 190, L = 48, R = 10, T = 10, B = 24, n = run.share.length;
  const sx = (i: number) => L + (i / Math.max(total, n, 1)) * (W - L - R), sy = (p: number) => T + (1 - p) * (H - T - B);
  const band = n > 1 ? `${run.high.map((p, i) => `${i ? "L" : "M"}${sx(i + 1)} ${sy(p)}`).join(" ")} ${run.low.map((_, i) => `L${sx(n - i)} ${sy(run.low[n - 1 - i])}`).join(" ")} Z` : "";
  return (
    <svg className="chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${name}'s running score with its 95% interval`}>
      {[0, 0.5, 1].map((p) => <g key={p}><line className={p === 0.5 ? "mark-line" : "grid"} x1={L} x2={W - R} y1={sy(p)} y2={sy(p)} /><text className="ax" x={L - 6} y={sy(p) + 4} textAnchor="end">{pct(p)}</text></g>)}
      {band && <path d={band} fill="var(--human)" opacity="0.16" />}
      {n > 1 && <path className="ln" style={{ stroke: "var(--human)" }} d={run.share.map((p, i) => `${i ? "L" : "M"}${sx(i + 1)} ${sy(p)}`).join(" ")} />}
      <text className="ax" x={L} y={H - 6}>game 1</text><text className="ax" x={W - R} y={H - 6} textAnchor="end">game {Math.max(total, n)}</text>
    </svg>
  );
}

function LengthChart({ bins, width }: { bins: { from: number; a: number; d: number; b: number }[]; width: number }) {
  const W = 520, H = 190, L = 34, R = 10, T = 10, B = 26;
  const top = Math.max(1, ...bins.map((b) => b.a + b.d + b.b));
  const slot = (W - L - R) / Math.max(1, bins.length), bw = Math.min(40, slot * 0.7);
  const y = (v: number) => T + (1 - v / top) * (H - T - B);
  return (
    <svg className="chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="How many games ended after each number of moves, split by winner">
      {[0, 0.5, 1].map((f) => <g key={f}><line className="grid" x1={L} x2={W - R} y1={y(top * f)} y2={y(top * f)} /><text className="ax" x={L - 6} y={y(top * f) + 4} textAnchor="end">{Math.round(top * f)}</text></g>)}
      {bins.map((b, i) => {
        const x = L + i * slot + (slot - bw) / 2;
        let base = 0;
        return (
          <g key={b.from}>
            {([[b.a, "var(--c-human)"], [b.d, "var(--c-draw)"], [b.b, "var(--c-ai)"]] as const).map(([v, c], k) => { const rect = <rect key={k} x={x} width={bw} y={y(base + v)} height={Math.max(0, y(base) - y(base + v))} fill={c} />; base += v; return rect; })}
            <text className="ax" x={x + bw / 2} y={H - 8} textAnchor="middle">{width > 1 ? `${b.from}–${b.from + width - 1}` : b.from}</text>
          </g>
        );
      })}
    </svg>
  );
}

function Match({ game, agents, initial, preset, readOnly, onSaved }: { game: ArenaGame; agents: ArenaAgent[]; initial?: Record<string, unknown>; preset?: Record<string, unknown>; readOnly: boolean; onSaved: () => void }) {
  const init = initial as { a: string; b: string; total: number; games: GameRec[]; eff: { a: Eff; b: Eff } } | undefined;
  const pre = preset as { a: string; b: string; total: number } | undefined;
  const preferred = game === "tictactoe" ? ["search-medium", "learner-v3"] : ["search-d6", "mcts-400"];
  const pick = (id: string, fallback: number) => agents.find((x) => x.id === id)?.id ?? agents[fallback].id;
  const [a, setA] = useState(init?.a ?? pre?.a ?? pick(preferred[0], 0));
  const [b, setB] = useState(init?.b ?? pre?.b ?? pick(preferred[1], 1));
  const [total, setTotal] = useState(init?.total ?? pre?.total ?? 100);
  const [games, setGames] = useState<GameRec[]>(init?.games ?? []);
  const [eff, setEff] = useState<{ a: Eff; b: Eff }>(init?.eff ?? { a: { ms: [], nodes: [] }, b: { ms: [], nodes: [] } });
  const [running, setRunning] = useState(false);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(!!init);
  const stop = useRef(false);
  const label = (id: string) => agents.find((x) => x.id === id)?.label ?? id;
  const nameA = label(a), nameB = label(b);

  async function run() {
    stop.current = false;
    setRunning(true); setGames([]); setEff({ a: { ms: [], nodes: [] }, b: { ms: [], nodes: [] } }); setError(""); setSaved(false);
    const seed = Math.floor(Math.random() * 1_000_000), local = { a: { ms: [] as number[], nodes: [] as number[] }, b: { ms: [] as number[], nodes: [] as number[] } };
    let offset = 0;
    try {
      while (offset < total && !stop.current) {
        const r = await arenaPlay({ game, a, b, games: Math.min(CHUNK[game], total - offset), seed, offset });
        if (r.played === 0) break;
        for (const s of ["a", "b"] as const) { local[s].ms.push(...r[s].ms); local[s].nodes.push(...r[s].nodes); }
        offset += r.played;
        setGames((prev) => [...prev, ...r.results]);
        setEff({ a: { ms: [...local.a.ms], nodes: [...local.a.nodes] }, b: { ms: [...local.b.ms], nodes: [...local.b.nodes] } });
      }
    } catch { setError(FAILED); }
    setRunning(false);
  }
  useEffect(() => { if (preset && !readOnly) void run(); }, []);

  const n = games.length, an = analyse(games), ea = effort(eff.a.ms, eff.a.nodes), eb = effort(eff.b.ms, eff.b.nodes);
  const rate = (e: ReturnType<typeof effort>) => (e.totalMs > 0 ? Math.round((e.totalNodes / e.totalMs) * 1000) : 0);
  const winner = an.share >= 0.5 ? nameA : nameB;
  const insights: string[] = [];
  if (n >= 4) {
    insights.push(an.p < 0.05
      ? `${winner} is the stronger player here: it scored ${pct(Math.max(an.share, 1 - an.share), 1)}, and the gap is statistically significant (p ${an.p < 0.001 ? "< 0.001" : "= " + an.p.toFixed(3)}).`
      : `The gap is not statistically significant (p = ${an.p.toFixed(2)}). ${Number.isFinite(an.needed) ? `At this score gap, about ${an.needed.toLocaleString()} games would be needed to be sure.` : "The players are exactly level so far."}`);
    insights.push(an.firstMover > 0.55 ? `Moving first is an advantage in this matchup: the first player scored ${pct(an.firstMover)} overall.` : an.firstMover < 0.45 ? `Moving second is an advantage in this matchup: the first player scored only ${pct(an.firstMover)}.` : `Colour made little difference: the first player scored ${pct(an.firstMover)}.`);
    insights.push(`Games lasted ${an.plies.mean.toFixed(1)} moves on average${an.plies.a && an.plies.b ? `; ${nameA}'s wins took ${an.plies.a.toFixed(1)} and ${nameB}'s took ${an.plies.b.toFixed(1)}` : ""}. ${pct(an.drawRate)} of games were drawn.`);
    insights.push(`${nameA} ${ea.meanNodes ? `searched ${Math.round(ea.meanNodes).toLocaleString()} positions per move (95th percentile ${Math.round(ea.p95Nodes).toLocaleString()}) at about ${rate(ea).toLocaleString()} positions per second` : "does not search"}; ${nameB} ${eb.meanNodes ? `searched ${Math.round(eb.meanNodes).toLocaleString()} (95th percentile ${Math.round(eb.p95Nodes).toLocaleString()}) at about ${rate(eb).toLocaleString()} per second` : "does not search"}.`);
    insights.push(`Longest winning streaks: ${nameA} ${an.streaks.a}, ${nameB} ${an.streaks.b}.`);
  }

  async function save() {
    await saveArenaRun({ game, kind: "match", summary: { a: nameA, b: nameB, games: n, share: an.share, elo: an.elo }, data: { a, b, total, games, eff } })
      .then(() => { setSaved(true); onSaved(); }).catch(() => setError("Could not save this run."));
  }

  return (
    <>
      <section className="card">
        <h2>{readOnly ? "Setup of this run" : "Setup"}</h2>
        <div className="versus">
          <AgentSelect side="a" value={a} agents={agents} onChange={setA} disabled={running || readOnly} />
          <span className="vs">vs</span>
          <AgentSelect side="b" value={b} agents={agents} onChange={setB} disabled={running || readOnly} />
        </div>
        {!readOnly && (
          <div className="ctrl">
            <span className="ctrl-label">Games</span>
            <Seg label="Games" value={total} options={[20, 100, 300].map((v) => ({ id: v, label: String(v) }))} onChange={setTotal} />
            {running ? <button className="btn" onClick={() => { stop.current = true; }}>Stop</button> : <button className="btn primary" onClick={run}>Start match</button>}
            {!running && n > 0 && !saved && <button className="btn" onClick={save}>Save this run</button>}
            {saved && n > 0 && <span className="chip">Saved</span>}
          </div>
        )}
        <p className="note">Colours alternate every game, and each game starts with {game === "tictactoe" ? "one random move" : "two random moves"} so near-deterministic players do not repeat themselves.</p>
        {(running || (n > 0 && !readOnly)) && <div className="progress" role="progressbar" aria-valuenow={n} aria-valuemax={total}><i style={{ width: `${Math.min(100, (n / total) * 100)}%` }} /></div>}
        {error && <p className="err" role="alert">{error}</p>}
      </section>

      {n > 0 && (
        <>
          <section className="card reveal">
            <div className="scoreboard">
              <div className="pa"><b>{an.wins}</b><span>{nameA} wins</span></div>
              <div className="pd"><b>{an.draws}</b><span>draws</span></div>
              <div className="pb"><b>{an.losses}</b><span>{nameB} wins</span></div>
            </div>
            <div className="stackbar" aria-hidden="true"><i className="a" style={{ width: pct(an.wins / n) }} /><i className="d" style={{ width: pct(an.draws / n) }} /><i className="b" style={{ width: pct(an.losses / n) }} /></div>
            <p className="note">{n} of {total} games. The bar shows each share of the games, from {nameA} on the left to {nameB} on the right.</p>
          </section>
          <div className="kpis six reveal">
            {([
              ["Score of " + nameA, pct(an.share, 1), `95% interval ${pct(an.lo)} to ${pct(an.hi)}`],
              ["Elo gap", signed(an.elo), `95% interval ${signed(an.eloLo)} to ${signed(an.eloHi)}`],
              ["Significance", fmtP(an.p), an.p < 0.05 ? "Significant at the 5% level" : "Not significant"],
              ["Draw rate", pct(an.drawRate), `${an.draws} of ${n} games`],
              ["Average length", an.plies.mean.toFixed(1), "moves per game"],
              ["Games to be sure", Number.isFinite(an.needed) ? an.needed.toLocaleString() : "∞", "for 95% confidence at this gap"],
            ] as const).map(([k, v, s]) => <div key={k} className="kpi"><b>{v}</b><span>{k}</span><small>{s}</small></div>)}
          </div>
          {insights.length > 0 && (
            <section className="card reveal">
              <h2>What the results say</h2>
              <ul className="findings">{insights.map((t) => <li key={t}>{t}</li>)}</ul>
            </section>
          )}
          <div className="mlgrid">
            <section className="card reveal">
              <h2>Score as the match goes on</h2>
              <RunningChart run={an.running} total={total} name={nameA} />
              <p className="legend"><span className="lg"><i className="k pa" />{nameA}'s running score</span></p>
              <p className="note">The 95% interval is shaded and the dashed line is a level match. Early games swing; the band narrows as the sample grows.</p>
            </section>
            <section className="card reveal">
              <h2>How long games last</h2>
              <LengthChart bins={an.bins} width={an.plies.width} />
              <p className="legend"><span className="lg"><i className="k pa" />{nameA} won</span><span className="lg"><i className="k pd" />Draw</span><span className="lg"><i className="k pb" />{nameB} won</span></p>
              <p className="note">Number of games that ended after each number of moves.</p>
            </section>
            <section className="card reveal">
              <h2>Does moving first matter?</h2>
              <div className="scroll">
                <table className="tbl dense">
                  <thead><tr><th>{nameA} as</th><th>Games</th><th>W / D / L</th><th>Score</th></tr></thead>
                  <tbody>
                    {([["First player", an.asFirst], ["Second player", an.asSecond]] as const).map(([k, s]) => <tr key={k}><td className="name">{k}</td><td>{s.n}</td><td>{s.wins} / {s.draws} / {s.losses}</td><td>{s.n ? pct(s.share, 1) : "–"}</td></tr>)}
                    <tr><td className="name">Either player, moving first</td><td>{n}</td><td colSpan={2}>{pct(an.firstMover, 1)}</td></tr>
                  </tbody>
                </table>
              </div>
              <p className="note">If the first player scores well above 50% whoever it is, the game itself favours the first move, and a fair comparison needs both colours, which this match uses.</p>
            </section>
            <section className="card reveal wide">
              <h2>Effort per move</h2>
              <div className="scroll">
                <table className="tbl dense">
                  <thead><tr><th>Player</th><th>Moves</th><th>Mean ms</th><th>Median</th><th>95th pct</th><th>Max</th><th>Positions / move</th><th>Positions / s</th></tr></thead>
                  <tbody>
                    {([[nameA, ea], [nameB, eb]] as const).map(([name, e]) => (
                      <tr key={name}><td className="name">{name}</td><td>{e.moves.toLocaleString()}</td><td>{e.meanMs.toFixed(2)}</td><td>{e.p50.toFixed(2)}</td><td>{e.p95.toFixed(2)}</td><td>{e.maxMs.toFixed(1)}</td>
                        <td>{e.meanNodes ? Math.round(e.meanNodes).toLocaleString() : "no search"}</td><td>{rate(e) ? rate(e).toLocaleString() : "–"}</td></tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="note">Think times are server-side milliseconds per move. A strong player that is also cheap is the interesting result.</p>
            </section>
          </div>
          <GameViewer game={game} games={games} nameA={nameA} nameB={nameB} />
        </>
      )}
    </>
  );
}

function Spread({ points }: { points: { id: string; x: number; y: number }[] }) {
  const W = 520, H = 230, L = 46, R = 14, T = 12, B = 30;
  const xs = points.map((p) => Math.log10(Math.max(p.x, 0.01))), ys = points.map((p) => p.y);
  const x0 = Math.floor(Math.min(...xs)), x1 = Math.max(Math.ceil(Math.max(...xs)), x0 + 1);
  const y0 = Math.floor(Math.min(...ys) / 50) * 50, y1 = Math.max(Math.ceil(Math.max(...ys) / 50) * 50, y0 + 50);
  const sx = (v: number) => L + ((v - x0) / (x1 - x0)) * (W - L - R), sy = (v: number) => T + (1 - (v - y0) / (y1 - y0)) * (H - T - B);
  return (
    <svg className="chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Rating against thinking time per move, one point per player">
      {[y0, (y0 + y1) / 2, y1].map((v) => <g key={v}><line className="grid" x1={L} x2={W - R} y1={sy(v)} y2={sy(v)} /><text className="ax" x={L - 6} y={sy(v) + 4} textAnchor="end">{Math.round(v)}</text></g>)}
      {Array.from({ length: x1 - x0 + 1 }, (_, i) => x0 + i).map((t) => <text key={t} className="ax" x={sx(t)} y={H - 8} textAnchor="middle">{10 ** t < 1 ? (10 ** t).toFixed(2) : 10 ** t} ms</text>)}
      {points.map((p) => <g key={p.id}><circle cx={sx(Math.log10(Math.max(p.x, 0.01)))} cy={sy(p.y)} r="5" fill="var(--accent)" opacity="0.85"><title>{p.id}</title></circle></g>)}
    </svg>
  );
}

function Tournament({ game, agents, initial, preset, readOnly, onSaved }: { game: ArenaGame; agents: ArenaAgent[]; initial?: Record<string, unknown>; preset?: Record<string, unknown>; readOnly: boolean; onSaved: () => void }) {
  const init = initial as { selected: string[]; perPair: number; records: Rec[]; ratings: ArenaRating[]; effort: Record<string, { moves: number; ms: number }> } | undefined;
  const pre = preset as { selected: string[]; perPair: number } | undefined;
  const [selected, setSelected] = useState<string[]>(init?.selected ?? pre?.selected ?? agents.filter((x) => !x.slow).map((x) => x.id));
  const [perPair, setPerPair] = useState(init?.perPair ?? pre?.perPair ?? (game === "tictactoe" ? 20 : 10));
  const [records, setRecords] = useState<Rec[]>(init?.records ?? []);
  const [ratings, setRatings] = useState<ArenaRating[]>(init?.ratings ?? []);
  const [spent, setSpent] = useState<Record<string, { moves: number; ms: number }>>(init?.effort ?? {});
  const [progress, setProgress] = useState({ done: 0, total: 0 });
  const [running, setRunning] = useState(false);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(!!init);
  const [pair, setPair] = useState<string | null>(null);
  const stop = useRef(false);
  const name = (id: string) => agents.find((x) => x.id === id)?.label ?? id;
  const family = (id: string) => agents.find((x) => x.id === id)?.family ?? "";

  async function run() {
    const ids = selected;
    if (ids.length < 2) return;
    const pairs = ids.flatMap((x, i) => ids.slice(i + 1).map((y) => [x, y] as const));
    const totalGames = pairs.length * perPair, seed = Math.floor(Math.random() * 1_000_000);
    stop.current = false;
    setRunning(true); setRecords([]); setRatings([]); setSpent({}); setPair(null); setProgress({ done: 0, total: totalGames }); setSaved(false); setError("");
    const recs: Rec[] = [], cost: Record<string, { moves: number; ms: number }> = {};
    let done = 0;
    try {
      for (const [x, y] of pairs) {
        if (stop.current) break;
        const rec: Rec = { a: x, b: y, wins_a: 0, draws: 0, wins_b: 0, games: [] };
        recs.push(rec);
        let offset = 0;
        while (offset < perPair && !stop.current) {
          const r = await arenaPlay({ game, a: x, b: y, games: Math.min(CHUNK[game], perPair - offset), seed, offset });
          if (r.played === 0) break;
          for (const g of r.results) { if (g.score === 1) rec.wins_a++; else if (g.score === 0) rec.wins_b++; else rec.draws++; }
          rec.games.push(...r.results);
          for (const [id, side] of [[x, r.a], [y, r.b]] as const) { const c = cost[id] ?? { moves: 0, ms: 0 }; c.moves += side.moves; c.ms += side.total_ms; cost[id] = c; }
          offset += r.played; done += r.played;
          setProgress({ done, total: totalGames });
          setRecords(recs.map((q) => ({ ...q })));
          setSpent({ ...cost });
        }
        if (!stop.current) setRatings(await arenaRatings(ids, recs.filter((q) => q.games.length).map(plain)));
      }
      const played = recs.filter((q) => q.games.length).map(plain);
      if (played.length) setRatings(await arenaRatings(ids, played, 200));  // final ratings come with bootstrap intervals
    } catch { setError(FAILED); }
    setRunning(false);
  }
  useEffect(() => { if (preset && !readOnly) void run(); }, []);

  const find = (row: string, col: string) => records.find((q) => (q.a === row && q.b === col) || (q.a === col && q.b === row));
  const scoreOf = (row: string, col: string) => {
    const r = find(row, col);
    if (!r) return null;
    const n = r.wins_a + r.draws + r.wins_b;
    return n ? { n, wins: r.a === row ? r.wins_a : r.wins_b, losses: r.a === row ? r.wins_b : r.wins_a, draws: r.draws, share: (r.a === row ? r.wins_a + r.draws / 2 : r.wins_b + r.draws / 2) / n } : null;
  };
  const order = ratings.map((r) => r.id), eloOf = (id: string) => ratings.find((r) => r.id === id)?.elo ?? 1500;
  const low = Math.min(...ratings.map((r) => r.lo), 9999), high = Math.max(...ratings.map((r) => r.hi), -9999);
  const place = (v: number) => (high === low ? 50 : 4 + ((v - low) / (high - low)) * 92);
  const surprises = records.filter((r) => r.games.length >= 4 && ratings.length).map((r) => {
    const n = r.wins_a + r.draws + r.wins_b, expected = 1 / (1 + 10 ** (-(eloOf(r.a) - eloOf(r.b)) / 400)), actual = (r.wins_a + r.draws / 2) / n;
    return { r, n, expected, actual, z: (actual - expected) / Math.sqrt(Math.max(expected * (1 - expected), 0.01) / n) };
  }).sort((x, y) => Math.abs(y.z) - Math.abs(x.z)).slice(0, 4);
  const spread = ratings.filter((r) => spent[r.id]?.moves).map((r) => ({ id: name(r.id), x: spent[r.id].ms / spent[r.id].moves, y: r.elo }));
  const viewed = pair ? records.find((r) => `${r.a}|${r.b}` === pair) : undefined;

  async function save() {
    await saveArenaRun({ game, kind: "tournament", summary: { winner: ratings[0] ? name(ratings[0].id) : "", agents: selected.length, games: progress.done || records.reduce((s, r) => s + r.games.length, 0) },
      data: { selected, perPair, records, ratings, effort: spent } }).then(() => { setSaved(true); onSaved(); }).catch(() => setError("Could not save this run."));
  }

  return (
    <>
      <section className="card">
        <h2>{readOnly ? "Setup of this run" : "Round-robin tournament"}</h2>
        <p className="note flush">Every selected player meets every other player. Ratings come from a Bradley-Terry fit of all the results, shown on the Elo scale with the average player at 1500.</p>
        <div className="picks">
          {agents.map((x) => (
            <label key={x.id} className="check">
              <input type="checkbox" disabled={running || readOnly} checked={selected.includes(x.id)} onChange={(e) => setSelected((s) => (e.target.checked ? [...s, x.id] : s.filter((i) => i !== x.id)))} />
              {x.label}{x.slow ? " (slow)" : ""}
            </label>
          ))}
        </div>
        {!readOnly && (
          <div className="ctrl">
            <span className="ctrl-label">Games per pairing</span>
            <Seg label="Games per pairing" value={perPair} options={(game === "tictactoe" ? [10, 20, 60] : [4, 10, 20]).map((v) => ({ id: v, label: String(v) }))} onChange={setPerPair} />
            {running ? <button className="btn" onClick={() => { stop.current = true; }}>Stop</button> : <button className="btn primary" onClick={run} disabled={selected.length < 2}>Start tournament</button>}
            {!running && ratings.length > 0 && !saved && <button className="btn" onClick={save}>Save this run</button>}
            {saved && ratings.length > 0 && <span className="chip">Saved</span>}
          </div>
        )}
        {progress.total > 0 && !readOnly && <div className="progress" role="progressbar" aria-valuenow={progress.done} aria-valuemax={progress.total}><i style={{ width: `${(progress.done / progress.total) * 100}%` }} /></div>}
        {progress.total > 0 && !readOnly && <p className="note">{progress.done.toLocaleString()} of {progress.total.toLocaleString()} games played.</p>}
        {error && <p className="err" role="alert">{error}</p>}
      </section>
      {ratings.length > 0 && (
        <>
          <section className="card reveal">
            <h2>Leaderboard</h2>
            <div className="scroll">
              <table className="tbl dense">
                <thead><tr><th>#</th><th>Player</th><th>Type</th><th>Elo</th><th>90% range</th><th></th><th>Score</th></tr></thead>
                <tbody>
                  {ratings.map((r, i) => (
                    <tr key={r.id}>
                      <td>{i + 1}</td><td className="name">{name(r.id)}</td><td>{family(r.id)}</td><td>{Math.round(r.elo)}</td>
                      <td>{r.hi > r.lo ? `${Math.round(r.lo)} – ${Math.round(r.hi)}` : "–"}</td>
                      <td className="barcell"><span className="track"><i style={{ width: `${place(r.elo)}%` }} />{r.hi > r.lo && <b className="whisker" style={{ left: `${place(r.lo)}%`, width: `${place(r.hi) - place(r.lo)}%` }} />}</span></td>
                      <td>{r.games ? pct(r.points / r.games) : "–"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="note">The range is a bootstrap: every pairing is resampled 200 times and the 5th to 95th percentile of each rating is shown. Players whose ranges overlap cannot be separated with this many games.</p>
          </section>
          <section className="card reveal">
            <h2>Head-to-head results</h2>
            <p className="note flush">Each cell is the score of the row player against the column player. Green means the row player is ahead, and a boxed cell is statistically significant (exact binomial test, 5%). Click a cell to watch those games.</p>
            <div className="scroll">
              <table className="tbl dense matrix">
                <thead><tr><th></th>{order.map((id) => <th key={id} title={name(id)}>{name(id).replace("Search AI · ", "S · ").replace("Learning AI · ", "L · ").replace("Learned correction · ", "LC · ").replace("MCTS · ", "M · ")}</th>)}</tr></thead>
                <tbody>
                  {order.map((row) => (
                    <tr key={row}>
                      <td className="name">{name(row)}</td>
                      {order.map((col) => {
                        const s = row === col ? null : scoreOf(row, col);
                        const p = s ? binomialP(s.wins, s.wins + s.losses) : 1;
                        const rec = s ? find(row, col) : undefined;
                        return (
                          <td key={col} className={`mcell ${s && p < 0.05 ? "sig" : ""} ${rec ? "click" : ""}`} role={rec ? "button" : undefined} tabIndex={rec ? 0 : undefined}
                            title={s ? `${name(row)} vs ${name(col)}: ${s.wins} won, ${s.draws} drawn, ${s.losses} lost (p ${p < 0.001 ? "< 0.001" : "= " + p.toFixed(3)})` : undefined}
                            onClick={rec ? () => setPair(`${rec.a}|${rec.b}`) : undefined} onKeyDown={rec ? (e) => { if (e.key === "Enter") setPair(`${rec.a}|${rec.b}`); } : undefined}
                            style={s ? { background: `color-mix(in srgb, ${s.share >= 0.5 ? "var(--good)" : "var(--bad)"} ${Math.round(Math.abs(s.share - 0.5) * 120)}%, transparent)` } : undefined}>
                            {row === col ? "–" : s ? pct(s.share) : ""}
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
          {viewed && <GameViewer key={pair} game={game} games={viewed.games} nameA={name(viewed.a)} nameB={name(viewed.b)} title={`${name(viewed.a)} vs ${name(viewed.b)}`} />}
          <div className="mlgrid">
            <section className="card reveal">
              <h2>Biggest surprises</h2>
              <p className="note flush">Pairings where the result differed most from what the final ratings predicted. A large gap means the match-up is not explained by one number.</p>
              <div className="scroll">
                <table className="tbl dense">
                  <thead><tr><th>Pairing</th><th>Predicted</th><th>Actual</th><th>z</th></tr></thead>
                  <tbody>{surprises.map(({ r, expected, actual, z }) => <tr key={`${r.a}${r.b}`}><td className="name">{name(r.a)} vs {name(r.b)}</td><td>{pct(expected)}</td><td>{pct(actual)}</td><td className={Math.abs(z) > 1.96 ? "bad" : ""}>{z >= 0 ? "+" : "−"}{Math.abs(z).toFixed(1)}</td></tr>)}</tbody>
                </table>
              </div>
              <p className="note">The first-named player's score. |z| above 2 is a result unlikely to be chance.</p>
            </section>
            <section className="card reveal">
              <h2>Strength against effort</h2>
              {spread.length >= 2 ? <Spread points={spread} /> : <p className="note">Appears once the tournament has results.</p>}
              <p className="note">Rating against average thinking time per move (log scale). Players far above the trend get more strength for the same effort; players that do not search sit at the left.</p>
            </section>
          </div>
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
  const [preset, setPreset] = useState<Record<string, unknown> | undefined>();
  const [refresh, setRefresh] = useState(0);
  const [failed, setFailed] = useState(false);
  useEffect(() => { setAgents([]); setFailed(false); fetchArenaAgents(game).then(setAgents).catch(() => setFailed(true)); }, [game]);
  const here = loaded && loaded.game === game && loaded.kind === mode ? loaded : null;
  const key = `${game}-${mode}-${loaded?.id ?? 0}-${preset ? "again" : "live"}`;
  const leave = () => { setLoaded(null); setPreset(undefined); };
  const props = { game, agents, readOnly: !!here, initial: here?.data, preset, onSaved: () => setRefresh((n) => n + 1) };
  return (
    <>
      <h1>Arena</h1>
      <p className="sub">Put any two AI players against each other, or run a whole tournament, and see who is really stronger.</p>
      <div className="stack">
        <div className="toolbar">
          <Seg label="Game" value={game} onChange={(g) => { leave(); setGame(g); }} options={[{ id: "tictactoe", label: "Tic-Tac-Toe" }, { id: "connect4", label: "Connect Four" }]} />
          <Seg label="Mode" value={mode} onChange={(m) => { leave(); setMode(m); }} options={[{ id: "match", label: "Head to head" }, { id: "tournament", label: "Tournament" }]} />
        </div>
        {here && (
          <div className="banner" role="status">
            <div><b>Saved run · {GAME_NAME[here.game]} {here.kind === "match" ? "match" : "tournament"}</b><span>You are looking at a result saved on {new Date(here.created_at).toLocaleString()}. Nothing is running.</span></div>
            <div className="row">
              <button className="btn primary" onClick={() => { const d = here.data as Record<string, unknown>; setLoaded(null); setPreset(here.kind === "match" ? { a: d.a, b: d.b, total: d.total } : { selected: d.selected, perPair: d.perPair }); }}>Run this setup again</button>
              <button className="btn" onClick={leave}>Back to the live Arena</button>
            </div>
          </div>
        )}
        {failed && <p className="err">Could not load the players. Check your connection and try again.</p>}
        {agents.length > 0 && (mode === "match" ? <Match key={key} {...props} /> : <Tournament key={key} {...props} />)}
        <LlmExperiment game={game} />
        <SavedRuns refresh={refresh} onOpen={(run) => { setGame(run.game); setMode(run.kind); setPreset(undefined); setLoaded(run); window.scrollTo({ top: 0, behavior: "smooth" }); }} />
      </div>
    </>
  );
}
