import { useEffect, useMemo, useState } from "react";
import { compareSearch, fetchBenchmark, fetchDecisions, fetchRegression, type BenchRow, type Compare, type Metric, type Regression, type StoredDecision } from "../api";
import { buildGrid, C4Board } from "../components/C4Board";
import { ChessBoard } from "../components/ChessBoard";
import { Grid } from "../components/Grid";
import { Seg } from "../components/Seg";
import { useDecisions, type Decision } from "../decisions";
import { REASONS } from "../reasons";
import { setReplayTarget } from "../replayTarget";
import { usePlayer } from "../session";

const pct = (x: number) => `${Math.round(x * 100)}%`;
const PRESET = [0, 0, 0, 0, 1, 0, 0, 0, 0];
const SHORT: Record<string, string> = { win: "win", block: "block", forced_win: "forced win", lost: "lost", solid: "best", slip: "slip", centre: "centre", corner: "corner", side: "side", learned: "learned", book: "book", search: "search" };
const GAME_NAME = { tictactoe: "Tic-Tac-Toe", connect4: "Connect Four", chess: "Chess" };
const CHESS_WHY: Record<string, string> = {
  book: "Played from its opening book, without searching.",
  slip: "A deliberate slip: at this level it sometimes plays a weaker move on purpose.",
  forced_win: "Its search found a forced checkmate.",
  lost: "Its search saw a forced checkmate against it, so it chose the move that resists longest.",
  search: "The move its search rated highest. Open it in the replay to see the engine's review of the game.",
};
const moveName = (r: { game: string; cell: number; san?: string }) => (r.game === "chess" ? r.san ?? "–" : `${r.game === "connect4" ? "col" : "cell"} ${r.cell + 1}`);
const evalText = (r: { game: string; value: number | null }) => r.value === null ? "–"
  : r.game === "chess" ? (Math.abs(r.value) >= 99000 ? (r.value > 0 ? "mate" : "mated") : `${r.value > 0 ? "+" : ""}${(r.value / 100).toFixed(2)}`)
    : Math.abs(r.value) >= 1000 ? (r.value > 0 ? "win" : "loss") : r.value.toFixed(1);

interface Row {
  key: string; live: boolean; game: "tictactoe" | "connect4" | "chess"; san?: string; label: string; family: string; when: number; ply: number;
  cell: number; value: number | null; reason: string | null; nodes: number; time_ms: number;
  scores: Record<string, number> | null; before: number[]; humanMark: 1 | 2; gameId?: string;
}
const family = (label: string) => label.split(" ·")[0];
const fromStored = (d: StoredDecision): Row => ({
  key: d.id, live: false, game: d.game, san: d.san, label: d.label, family: family(d.label), when: Date.parse(d.when), ply: d.ply, cell: d.cell,
  value: d.value, reason: d.reason, nodes: d.nodes, time_ms: d.time_ms, scores: d.scores, before: d.before, humanMark: d.human_mark, gameId: d.game_id,
});
const fromLive = (d: Decision): Row => ({
  key: `live-${d.id}`, live: true, game: "tictactoe", label: d.agent, family: family(d.agent), when: Date.now(), ply: -1, cell: d.result.move,
  value: d.result.value, reason: d.result.reason, nodes: d.result.nodes, time_ms: d.result.time_ms, scores: d.result.scores, before: d.board,
  humanMark: d.aiMark === 1 ? 2 : 1,
});

function useRows() {
  const live = useDecisions();
  const player = usePlayer();
  const [stored, setStored] = useState<StoredDecision[] | null>(null);
  const [failed, setFailed] = useState(false);
  const load = () => { setFailed(false); fetchDecisions().then(setStored).catch(() => setFailed(true)); };
  useEffect(() => { if (player) load(); }, [player?.id]);
  const rows = useMemo(() => [...live.map(fromLive), ...(stored ?? []).map(fromStored)], [live, stored]);
  return { rows, loading: stored === null && !failed, failed, reload: load, liveCount: live.length };
}

const avg = (xs: number[]) => (xs.length ? xs.reduce((a, b) => a + b, 0) / xs.length : 0);

function Spark({ values }: { values: number[] }) {
  if (values.length < 2) return <svg className="spark" viewBox="0 0 90 24" aria-hidden="true" />;
  const max = Math.max(...values, 1e-9);
  const pts = values.map((v, i) => `${(i / (values.length - 1)) * 88 + 1},${22 - (v / max) * 20}`).join(" ");
  return <svg className="spark" viewBox="0 0 90 24" aria-hidden="true"><polyline points={pts} /></svg>;
}

function Overview({ rows }: { rows: Row[] }) {
  const recent = rows.slice(0, 40).reverse();
  const searched = rows.filter((r) => r.nodes > 0);
  const tiles: [string, string, number[]][] = [
    ["Decisions", String(rows.length), recent.map((_, i) => i + 1)],
    ["Avg positions searched", searched.length ? Math.round(avg(searched.map((r) => r.nodes))).toLocaleString() : "–", recent.map((r) => r.nodes)],
    ["Avg time per move", rows.length ? `${avg(rows.map((r) => r.time_ms)).toFixed(1)} ms` : "–", recent.map((r) => r.time_ms)],
    ["Deliberate slips", rows.length ? pct(rows.filter((r) => r.reason === "slip").length / rows.length) : "–", recent.map((r) => (r.reason === "slip" ? 1 : 0))],
  ];
  const labels = [...new Set(rows.map((r) => r.label))].sort();
  return (
    <>
      <div className="kpis">
        {tiles.map(([k, v, s]) => <div key={k} className="kpi"><b>{v}</b><span>{k}</span><Spark values={s} /></div>)}
      </div>
      {labels.length > 0 && (
        <section className="card">
          <h2>By agent</h2>
          <div className="scroll">
            <table className="tbl dense">
              <thead><tr><th>Agent</th><th>Moves</th><th>Avg positions</th><th>Avg ms</th><th>Slips</th></tr></thead>
              <tbody>
                {labels.map((l) => {
                  const rs = rows.filter((r) => r.label === l);
                  const n = rs.filter((r) => r.nodes > 0);
                  return (
                    <tr key={l}><td className="name">{l}</td><td>{rs.length}</td><td>{n.length ? Math.round(avg(n.map((r) => r.nodes))).toLocaleString() : "–"}</td>
                      <td>{avg(rs.map((r) => r.time_ms)).toFixed(1)}</td><td>{pct(rs.filter((r) => r.reason === "slip").length / rs.length)}</td></tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </>
  );
}

function Scatter({ rows, selected, onSelect }: { rows: Row[]; selected?: string; onSelect: (k: string) => void }) {
  const pts = rows.filter((r) => r.nodes > 0 && r.time_ms > 0);
  if (pts.length < 2) return <p className="note">The effort chart appears once a few search moves have been played.</p>;
  const xs = pts.map((r) => Math.log10(r.nodes)), ys = pts.map((r) => Math.log10(r.time_ms));
  const x0 = Math.floor(Math.min(...xs)), x1 = Math.max(Math.ceil(Math.max(...xs)), x0 + 1);
  const y0 = Math.floor(Math.min(...ys)), y1 = Math.max(Math.ceil(Math.max(...ys)), y0 + 1);
  const W = 520, H = 230, L = 46, R = 12, T = 10, B = 32;
  const sx = (v: number) => L + ((v - x0) / (x1 - x0)) * (W - L - R);
  const sy = (v: number) => T + (1 - (v - y0) / (y1 - y0)) * (H - T - B);
  const fmt = (v: number) => (v >= 1e6 ? `${v / 1e6}M` : v >= 1e3 ? `${v / 1e3}k` : String(v));
  const range = (a: number, b: number) => Array.from({ length: b - a + 1 }, (_, i) => a + i);
  return (
    <>
      <svg className="chart scatter" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Positions searched against time taken, one point per AI move">
        {range(y0, y1).map((t) => <g key={`y${t}`}><line className="grid" x1={L} x2={W - R} y1={sy(t)} y2={sy(t)} /><text className="ax" x={L - 6} y={sy(t) + 4} textAnchor="end">{fmt(10 ** t)} ms</text></g>)}
        {range(x0, x1).map((t) => <text key={`x${t}`} className="ax" x={sx(t)} y={H - 10} textAnchor="middle">{fmt(10 ** t)}</text>)}
        {pts.map((r) => {
          const x = sx(Math.log10(r.nodes)), y = sy(Math.log10(r.time_ms));
          const cls = `pt2 ${r.game === "connect4" ? "c4" : r.game === "chess" ? "ch" : ""} ${r.key === selected ? "sel" : ""}`;
          if (r.game === "chess") return <polygon key={r.key} className={cls} points={`${x},${y - 5.5} ${x + 5.5},${y} ${x},${y + 5.5} ${x - 5.5},${y}`} onClick={() => onSelect(r.key)}><title>{r.label}</title></polygon>;
          return r.game === "connect4"
            ? <rect key={r.key} className={cls} x={x - 4} y={y - 4} width="8" height="8" onClick={() => onSelect(r.key)}><title>{r.label}</title></rect>
            : <circle key={r.key} className={cls} cx={x} cy={y} r="4.5" onClick={() => onSelect(r.key)}><title>{r.label}</title></circle>;
        })}
      </svg>
      <p className="legend"><i className="k a" />Tic-Tac-Toe <i className="k sq" />Connect Four <i className="k dia" />Chess · positions searched (x) against time (y), both on log scales</p>
    </>
  );
}

function Explorer({ rows }: { rows: Row[] }) {
  const [game, setGame] = useState<"all" | "tictactoe" | "connect4" | "chess">("all");
  const [fam, setFam] = useState<"all" | "Search AI" | "Learning AI" | "Reflex AI">("all");
  const [sel, setSel] = useState<string | undefined>();
  const shown = rows.filter((r) => (game === "all" || r.game === game) && (fam === "all" || r.family === fam));
  const picked = shown.find((r) => r.key === sel) ?? shown[0];
  return (
    <>
      <section className="card">
        <h2>Search effort per move</h2>
        <Scatter rows={shown} selected={picked?.key} onSelect={setSel} />
      </section>
      <div className="insp-grid">
        <section className="card">
          <div className="ctrl first">
            <Seg label="Game" value={game} onChange={setGame} options={[{ id: "all", label: "All games" }, { id: "tictactoe", label: "Tic-Tac-Toe" }, { id: "connect4", label: "Connect Four" }, { id: "chess", label: "Chess" }]} />
            <Seg label="Agent" value={fam} onChange={setFam} options={[{ id: "all", label: "All agents" }, { id: "Search AI", label: "Search" }, { id: "Learning AI", label: "Learning" }, { id: "Reflex AI", label: "Reflex" }]} />
          </div>
          {shown.length === 0 ? <p className="note">No decisions yet. Play a game and every AI move appears here.</p> : (
            <div className="scroll tall">
              <table className="tbl dense">
                <thead><tr><th>When</th><th>Game</th><th>Agent</th><th>Move</th><th>Reason</th><th>Eval</th><th>Positions</th><th>ms</th></tr></thead>
                <tbody>
                  {shown.map((r) => (
                    <tr key={r.key} className={r.key === picked?.key ? "sel" : ""} onClick={() => setSel(r.key)}>
                      <td>{r.live ? <><i className="live-dot" />live</> : new Date(r.when).toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" })}</td>
                      <td>{GAME_NAME[r.game]}</td><td className="name">{r.label}</td>
                      <td>{moveName(r)}</td><td>{SHORT[r.reason ?? "solid"] ?? r.reason}</td>
                      <td>{evalText(r)}</td>
                      <td>{r.nodes ? r.nodes.toLocaleString() : "–"}</td><td>{r.time_ms}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
        <section className="card detail">
          <h2>{picked ? picked.label : "Decision detail"}</h2>
          {!picked ? <p className="note">Select a move to see what the AI saw.</p> : (
            <>
              {picked.game === "chess"
                ? <div className="c4-mini"><ChessBoard board={picked.before} mine={picked.humanMark === 1 ? 1 : -1} legal={[]} onMove={() => {}} last={{ from: Math.floor(picked.cell / 64) % 64, to: picked.cell % 64 }} animate={false} /></div>
                : picked.game === "tictactoe"
                ? <div className="entry"><Grid board={picked.before} pick={picked.cell} pickMark={picked.humanMark === 1 ? 2 : 1} scores={picked.scores} /><p className="note">Numbers are the value the AI gave each open cell.</p></div>
                : <div className="c4-mini"><C4Board grid={buildGrid([...picked.before, picked.cell])} mine={picked.humanMark} /></div>}
              <p className="why">{picked.game === "chess" ? `${picked.san}: ${CHESS_WHY[picked.reason ?? "search"] ?? CHESS_WHY.search}` : REASONS[picked.reason ?? "solid"] ?? REASONS.solid}</p>
              <dl>
                <dt>Game</dt><dd>{GAME_NAME[picked.game]}{picked.ply >= 0 ? `, move ${picked.ply + 1}` : ", in progress"}</dd>
                <dt>Evaluation</dt><dd>{picked.game === "chess" ? `${evalText(picked)}${picked.value !== null && Math.abs(picked.value) < 99000 ? " pawns" : ""}` : picked.value === null ? "–" : picked.value.toFixed(2)}</dd>
                <dt>Positions</dt><dd>{picked.nodes ? picked.nodes.toLocaleString() : "no search"}</dd>
                <dt>Time</dt><dd>{picked.time_ms} ms</dd>
              </dl>
              {picked.gameId && <div className="row"><button className="btn" onClick={() => { setReplayTarget({ id: picked.gameId as string, ply: picked.ply }); window.location.hash = "#/history"; }}>Open in replay</button></div>}
            </>
          )}
        </section>
      </div>
    </>
  );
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
  const data = useRows();
  const [tab, setTab] = useState<"decisions" | "models" | "search">("decisions");
  const lastTtt = data.rows.find((r) => r.game === "tictactoe" && r.before.length === 9);
  return (
    <>
      <div className="between">
        <div>
          <h1>Inspector</h1>
          <p className="sub">Every decision the AI has made, how its agents compare, and how the learning agent was trained.</p>
        </div>
        <button className="btn" onClick={data.reload}>Refresh</button>
      </div>
      <div className="stack">
        <Seg label="Inspector section" value={tab} onChange={setTab} options={[{ id: "decisions", label: "Decisions" }, { id: "models", label: "Models and training" }, { id: "search", label: "Search lab" }]} />
        {tab === "decisions" && (
          <>
            <p className="note flush">{data.failed ? "Could not load saved decisions." : data.loading ? "Loading saved decisions…" : `${data.liveCount} live from the game in progress · ${data.rows.length - data.liveCount} saved from finished games. Games are saved when they end.`}</p>
            <Overview rows={data.rows} />
            <Explorer rows={data.rows} />
          </>
        )}
        {tab === "models" && <><Benchmark /><RegressionLab /></>}
        {tab === "search" && <SearchLab board={lastTtt ? lastTtt.before : PRESET} />}
      </div>
    </>
  );
}
