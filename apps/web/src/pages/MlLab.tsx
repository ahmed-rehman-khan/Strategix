import { useEffect, useState } from "react";
import { fetchChessEval, fetchEvalSpec, fetchMlReport, type ChessEvalSpec, type EvalSpec, type MlModel, type MlReport, type MatchTally } from "../api";
import { Seg } from "../components/Seg";

const pct = (x: number, d = 1) => `${(x * 100).toFixed(d)}%`;
const num = (x: number) => x.toLocaleString();
const CLASS_COLOUR = ["var(--c-ai)", "var(--c-draw)", "var(--c-human)"];
const CLASS_NAME = ["First player wins", "Draw", "First player loses"];

function Bar({ label, value, note, tone }: { label: string; value: number; note?: string; tone?: string }) {
  return (
    <div className="hrow">
      <span>{label}</span>
      <span className="track"><i style={{ width: pct(value, 0), background: tone }} /></span>
      <span className="mono">{note ?? pct(value)}</span>
    </div>
  );
}

export function Lines({ series, xs, yMin, yMax, mark, fmt = (v) => pct(v, 0) }: { series: { name: string; cls: string; pts: [number, number][] }[]; xs: { v: number; label: string }[]; yMin: number; yMax: number; mark?: number; fmt?: (v: number) => string }) {
  const W = 520, H = 220, L = 42, R = 12, T = 10, B = 28;
  const x0 = Math.min(...xs.map((t) => t.v)), x1 = Math.max(...xs.map((t) => t.v));
  const sx = (v: number) => L + ((v - x0) / (x1 - x0)) * (W - L - R);
  const sy = (v: number) => T + (1 - (v - yMin) / (yMax - yMin)) * (H - T - B);
  return (
    <>
      <svg className="chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={series.map((s) => s.name).join(" and ")}>
        {[0, 0.5, 1].map((f) => { const v = yMin + f * (yMax - yMin); return <g key={f}><line className="grid" x1={L} x2={W - R} y1={sy(v)} y2={sy(v)} /><text className="ax" x={L - 6} y={sy(v) + 4} textAnchor="end">{fmt(v)}</text></g>; })}
        {xs.map((t) => <text key={t.v} className="ax" x={sx(t.v)} y={H - 8} textAnchor="middle">{t.label}</text>)}
        {mark !== undefined && <line className="mark-line" x1={sx(mark)} x2={sx(mark)} y1={T} y2={H - B} />}
        {series.map((s) => <path key={s.name} className={`ln ${s.cls}`} d={s.pts.map(([x, y], i) => `${i ? "L" : "M"}${sx(x)} ${sy(y)}`).join(" ")} />)}
        {series.flatMap((s) => s.pts.map(([x, y], i) => <circle key={`${s.name}${i}`} className={`dot ${s.cls}`} cx={sx(x)} cy={sy(y)} r="2.5" />))}
      </svg>
      <p className="legend">{series.map((s) => <span key={s.name}><i className={`k ${s.cls}`} />{s.name} </span>)}</p>
    </>
  );
}

function DataTab({ r }: { r: MlReport }) {
  const d = r.dataset;
  const total = d.rows;
  const pts = r.pca.points;
  const xs = pts.map((p) => p.x), ys = pts.map((p) => p.y);
  const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
  const cum = r.pca.explained.reduce<number[]>((a, v) => [...a, (a.at(-1) ?? 0) + v], []);
  return (
    <div className="mlgrid">
      <section className="card">
        <h2>The dataset</h2>
        <p className="note flush">{d.name}, donated by {d.donor}. Every position has 8 discs played and nobody has won yet. Each of the 42 cells is x, o or blank, and the label is the perfect-play outcome for the first player (x). Licence {d.licence}; <a href={d.url} target="_blank" rel="noreferrer">source</a>.</p>
        <dl className="facts">
          <dt>Positions</dt><dd>{num(d.rows)}</dd><dt>Features</dt><dd>{d.features} cells</dd><dt>Missing values</dt><dd>{d.missing_values}</dd>
          <dt>Exact duplicates</dt><dd>{d.exact_duplicates}</dd><dt>Mirror-image duplicates</dt><dd>{d.mirror_duplicates}</dd><dt>Left-right symmetric</dt><dd>{d.symmetric_positions}</dd>
        </dl>
        <h3>Class balance</h3>
        {(["win", "draw", "loss"] as const).map((c, i) => <Bar key={c} label={CLASS_NAME[i]} value={d.classes[c] / total} note={`${pct(d.classes[c] / total)} · ${num(d.classes[c])}`} tone={CLASS_COLOUR[i]} />)}
        <p className="note">The classes are imbalanced: always predicting "win" is right {pct(d.majority_baseline)} of the time, so accuracy alone flatters a lazy model. The comparison therefore also reports macro F1 and the recall of each class.</p>
      </section>
      <section className="card">
        <h2>Preprocessing</h2>
        <ol className="steps">
          <li><b>Inspect.</b> {d.features} categorical features, no missing values, no duplicates, and no position that is the mirror image of another, so there is nothing to remove or impute.</li>
          <li><b>Split first.</b> A stratified 80/20 hold-out ({num(r.split.train)} training and {num(r.split.test)} test positions). The test set is never used to tune anything.</li>
          <li><b>Encode inside the pipeline.</b> One-hot for logistic regression, ordinal for the tree and Naive Bayes, and +1 / −1 / 0 for the distance-based nearest neighbours. Encoders are fitted on training folds only, so no information leaks from validation data.</li>
          <li><b>Tune with cross-validation.</b> Tree depth and the number of neighbours are chosen on the training portion alone.</li>
          <li><b>Handle the imbalance.</b> Class-weighted variants of the tree and logistic regression are compared with the plain ones.</li>
        </ol>
      </section>
      <section className="card">
        <h2>PCA: can the classes be seen?</h2>
        <svg className="chart" viewBox="0 0 520 260" role="img" aria-label="First two principal components of 1,500 test positions, coloured by outcome">
          {pts.map((p, i) => <circle key={i} cx={20 + ((p.x - x0) / (x1 - x0)) * 480} cy={10 + (1 - (p.y - y0) / (y1 - y0)) * 240} r="2.6" fill={CLASS_COLOUR[p.c]} opacity="0.55" />)}
        </svg>
        <p className="legend">{CLASS_NAME.map((n, i) => <span key={n}><i className="k" style={{ background: CLASS_COLOUR[i] }} />{n} </span>)}</p>
        <p className="note">The first two components keep only {pct(cum[1] ?? 0, 0)} of the variance, and the three outcomes overlap almost completely. The outcome is not visible in a straight-line projection, which is why simple linear models struggle here. Ten components reach {pct(cum[9] ?? 0, 0)}.</p>
      </section>
    </div>
  );
}

function Confusion({ m }: { m: MlModel }) {
  return (
    <div className="cm" role="table" aria-label={`Confusion matrix of ${m.name} on the test set`}>
      <div className="corner">actual ↓ / predicted →</div>{["win", "draw", "loss"].map((c) => <div key={c} className="head">{c}</div>)}
      {m.confusion.map((row, i) => {
        const sum = row.reduce((a, b) => a + b, 0);
        return [<div key={`h${i}`} className="head">{["win", "draw", "loss"][i]}</div>, ...row.map((v, j) => (
          <div key={`${i}${j}`} style={{ background: `color-mix(in srgb, ${i === j ? "var(--accent)" : "var(--bad)"} ${Math.round((v / sum) * 70)}%, var(--panel-2))` }}>{num(v)}</div>
        ))];
      })}
    </div>
  );
}

function ModelsTab({ r }: { r: MlReport }) {
  const best = r.models.reduce((a, b) => (b.test_acc > a.test_acc ? b : a));
  const [sel, setSel] = useState(best.name);
  const model = r.models.find((m) => m.name === sel) ?? best;
  const peak = Math.max(...r.importance.flat());
  const tree = r.curves.tree, knn = r.curves.knn;
  return (
    <div className="stack">
      <section className="card">
        <h2>Model comparison</h2>
        <p className="note flush">All models use the same split. Cross-validation scores come from the training portion, test scores from the {num(r.split.test)} held-out positions. Click a row to see its confusion matrix.</p>
        <div className="scroll">
          <table className="tbl dense">
            <thead><tr><th>Model</th><th>Encoding</th><th>CV accuracy</th><th>Test accuracy</th><th>Macro F1</th><th>Recall win / draw / loss</th><th>Fit (s)</th></tr></thead>
            <tbody>
              {r.models.map((m) => (
                <tr key={m.name} className={m.name === model.name ? "sel" : ""} onClick={() => setSel(m.name)}>
                  <td className="name">{m.name}</td><td>{m.encoding}</td><td>{pct(m.cv_acc)} ±{pct(m.cv_acc_std)}</td>
                  <td className={m.name === best.name ? "ok" : ""}>{pct(m.test_acc)}</td><td>{pct(m.test_f1)}</td>
                  <td>{pct(m.recall.win, 0)} / {pct(m.recall.draw, 0)} / {pct(m.recall.loss, 0)}</td><td>{m.fit_s}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="note"><b>{best.name}</b> is the most accurate, at {pct(best.test_acc)} against a {pct(r.dataset.majority_baseline)} majority baseline. Every model almost never predicts a draw (the rarest class), which is why macro F1 stays near 0.6 while accuracy is much higher. Class weighting trades some accuracy for better draw recall.</p>
      </section>
      <div className="mlgrid">
        <section className="card">
          <h2>{model.name}</h2>
          <p className="note flush">{model.params}</p>
          <Confusion m={model} />
        </section>
        <section className="card">
          <h2>Decision tree: depth and overfitting</h2>
          <Lines xs={[1, 10, 20, 30].map((v) => ({ v, label: String(v) }))} yMin={0.6} yMax={1} mark={r.best_depth}
            series={[{ name: "Training accuracy", cls: "a", pts: tree.map((t) => [t.depth, t.train]) }, { name: "Cross-validation accuracy", cls: "b", pts: tree.map((t) => [t.depth, t.cv]) }]} />
          <p className="note">A deeper tree memorises the training set (accuracy approaches 100%) while its accuracy on unseen folds peaks at depth {r.best_depth} and then falls: classic overfitting. The line marks the depth chosen by cross-validation.</p>
        </section>
        <section className="card">
          <h2>Nearest neighbours: choosing k</h2>
          <Lines xs={knn.map((t) => ({ v: t.k, label: String(t.k) }))} yMin={Math.floor(Math.min(...knn.map((t) => t.cv)) * 20) / 20} yMax={1}
            series={[{ name: "Cross-validation accuracy", cls: "b", pts: knn.map((t) => [t.k, t.cv]) }]} />
          <p className="note">One neighbour copies noise (underfitting the pattern, overfitting the sample); too many blur the classes together. Accuracy peaks in between.</p>
        </section>
        <section className="card">
          <h2>Which cells matter to the tree</h2>
          <div className="imp" role="img" aria-label="Importance of each board cell in the decision tree">
            {[5, 4, 3, 2, 1, 0].flatMap((row) => r.importance.map((col, c) => (
              <span key={`${row}${c}`} style={{ background: `color-mix(in srgb, var(--accent) ${Math.round((col[row] / peak) * 85)}%, var(--panel-2))` }}>{(col[row] * 100).toFixed(0)}</span>
            )))}
          </div>
          <p className="note">Importance of each cell, shown on the board (top row first), as a percentage of the total. The tree leans on the centre columns, matching what players know about Connect Four.</p>
        </section>
      </div>
    </div>
  );
}

function share(t: MatchTally) {
  const m = t.new_wins + t.hand_wins;
  const p = t.new_wins / m;
  const ci = 1.96 * Math.sqrt((p * (1 - p)) / m);
  return { p, ci, verdict: p - ci > 0.5 ? "better" : p + ci < 0.5 ? "worse" : "no clear difference" };
}

function Diverging({ labels, values }: { labels: string[]; values: number[] }) {
  const max = Math.max(...values.map(Math.abs), 1e-9);
  return (
    <div>
      {values.map((v, i) => (
        <div key={labels[i]} className="div-row">
          <span>{labels[i]}</span>
          <span className="div-track"><i style={{ width: `${(Math.abs(v) / max) * 50}%`, left: v >= 0 ? "50%" : `${50 - (Math.abs(v) / max) * 50}%`, background: v >= 0 ? "var(--accent)" : "var(--bad)" }} /></span>
          <span className="mono">{v.toFixed(1)}</span>
        </div>
      ))}
    </div>
  );
}

function EvalTab({ e }: { e: EvalSpec }) {
  const t = e.training;
  const states = e.feature_names.slice(0, 14).map((n) => n.replace("window ", "").replace(" mine", " mine").replace(" theirs", " theirs"));
  const w = e.weights.map((v) => v * e.scale);
  return (
    <div className="stack">
      <section className="card">
        <h2>A learned evaluation for Connect Four</h2>
        <p className="note flush">The engine's search needs to score positions it cannot see to the end. Instead of fixing the scoring by hand, 28 weights were learned: how valuable each kind of four-cell line is, and how valuable discs in each column are. They were fitted by ridge regression on {num(t.uci_positions)} UCI positions with perfect-play labels plus {num(t.selfplay_positions)} positions from {num(t.selfplay_games)} self-play games ({t.selfplay_players}). Evaluating a position is then a sum of looked-up weights, cheap enough to run inside the search.</p>
        <h3>How well does it predict who wins?</h3>
        <p className="note flush">Win-or-loss accuracy on {num(t.uci_test_positions)} UCI positions held out from training.</p>
        <Bar label="Learned evaluation" value={t.uci_test_sign_accuracy} tone="var(--accent)" />
        <Bar label="Hand-written scoring" value={t.hand_written_sign_accuracy} tone="var(--line-strong)" />
        <Bar label="Always guess the majority" value={t.majority_baseline} tone="var(--line-strong)" />
        <p className="note">Clearly better than the hand-written scoring, which does no better than guessing the majority. But the real question is whether it helps the engine play.</p>
      </section>
      <section className="card">
        <h2>Does it win games?</h2>
        <p className="note flush">Head-to-head matches against the hand-written evaluation at the same search depth, both colours, with random first moves for variety. The share excludes draws; 50% means level.</p>
        <div className="scroll">
          <table className="tbl dense">
            <thead><tr><th>Depth</th><th>Evaluation tested</th><th>Games</th><th>Won / drawn / lost</th><th>Share of decided games</th><th>Verdict</th></tr></thead>
            <tbody>
              {e.benchmark.flatMap((b) => ([["With learned correction (10%)", b.hybrid], ["Learned value alone", b.learned_alone]] as [string, MatchTally][]).map(([name, tally]) => {
                const s = share(tally);
                return (
                  <tr key={`${b.depth}${name}`}>
                    <td>{b.depth}</td><td className="name">{name}</td><td>{tally.games}</td><td>{tally.new_wins} / {tally.draws} / {tally.hand_wins}</td>
                    <td>{pct(s.p)} ±{pct(s.ci, 0)}</td><td className={s.verdict === "better" ? "ok" : s.verdict === "worse" ? "bad" : ""}>{s.verdict}</td>
                  </tr>
                );
              }))}
            </tbody>
          </table>
        </div>
        <h3>What this shows</h3>
        <ul className="findings">{e.findings.map((f) => <li key={f}>{f}</li>)}</ul>
        <div className="row"><a className="btn primary" href="#/connect4">Play against it</a></div>
      </section>
      <div className="mlgrid">
        <section className="card">
          <h2>Learned value of a four-cell line</h2>
          <p className="note flush">Points, from the first player's side, for lines holding the given number of each colour.</p>
          <Diverging labels={states} values={w.slice(0, 14)} />
        </section>
        <section className="card">
          <h2>Learned value of each column</h2>
          <p className="note flush">Points per disc. Columns run left to right.</p>
          <Diverging labels={e.feature_names.slice(14, 21).map((n) => n.replace("my discs, column", "first player, column"))} values={w.slice(14, 21)} />
          <Diverging labels={e.feature_names.slice(21).map((n) => n.replace("their discs, column", "second player, column"))} values={w.slice(21)} />
        </section>
      </div>
    </div>
  );
}

function ChessTab() {
  const [e, setE] = useState<ChessEvalSpec | null>(null);
  const [state, setState] = useState<"loading" | "missing" | "failed" | "ok">("loading");
  useEffect(() => { fetchChessEval().then((r) => { setE(r); setState("ok"); }).catch((x: unknown) => setState(String(x).includes("404") || String(x).includes("not been trained") ? "missing" : "failed")); }, []);
  if (state === "loading") return <p className="note">Loading…</p>;
  if (state === "missing") return <section className="card"><h2>A learned evaluation for chess</h2><p className="note flush">Not trained yet.</p></section>;
  if (!e) return <p className="err">Could not load the chess evaluation.</p>;
  const t = e.training;
  const maxMse = t.baseline_test_mse;
  const feats = Object.keys(e.weights);
  const curve = t.loss_curve;
  const lo = Math.min(...curve), hi = Math.max(...curve);
  return (
    <div className="stack">
      <section className="card">
        <h2>A learned evaluation for chess</h2>
        <p className="note flush">The chess engine scores a position as a weighted sum of {feats.length} features (material, pawn structure, rook files, king shelter), each with one weight for the middlegame and one for the endgame. Those {feats.length * 2} weights started from hand-set values and were then tuned on {num(t.train_positions)} positions from {num(t.games)} self-play games: a logistic model turns the score into a predicted result, and the weights were fitted to the games' real results (Texel tuning, fitted by the Adam optimiser with a pull towards the hand-set values). {num(t.test_positions)} positions from games held out from training measure the result.</p>
        <h3>How well does the score predict the result?</h3>
        <p className="note flush">Mean squared error of the predicted result on the held-out games (lower is better; the bars are scaled to always guessing the average result).</p>
        <Bar label="Learned weights" value={t.learned_test_mse / maxMse} note={t.learned_test_mse.toFixed(4)} tone="var(--accent)" />
        <Bar label="Hand-set weights" value={t.hand_test_mse / maxMse} note={t.hand_test_mse.toFixed(4)} tone="var(--line-strong)" />
        <Bar label="Always guess the average" value={1} note={t.baseline_test_mse.toFixed(4)} tone="var(--line-strong)" />
        <p className="note">Picking the winner of decided games from the sign of the score: learned {pct(t.learned_sign_accuracy)}, hand-set {pct(t.hand_sign_accuracy)}.</p>
        {curve.length > 1 && (
          <>
            <h3>Training error, step by step</h3>
            <svg className="chart" viewBox="0 0 520 120" role="img" aria-label="Training error falling over the optimisation steps">
              <path className="ln a" d={curve.map((v, i) => `${i ? "L" : "M"}${10 + (i / (curve.length - 1)) * 500} ${10 + (hi === lo ? 50 : ((hi - v) / (hi - lo)) * 100)}`).join(" ")} />
            </svg>
            <p className="note flush">From {curve[0].toFixed(4)} to {curve[curve.length - 1].toFixed(4)} on the training positions.</p>
          </>
        )}
      </section>
      <section className="card">
        <h2>Does it win games?</h2>
        <p className="note flush">The engine with learned weights against the engine with hand-set weights at the same depth, alternating colours, from varied book openings. The engine only switches to the learned weights if they score at least 50% in every match.</p>
        {e.benchmark.length === 0 ? <p className="note">No benchmark has been run yet.</p> : (
          <div className="scroll">
            <table className="tbl dense static">
              <thead><tr><th>Depth</th><th>Games</th><th>Learned won / drawn / lost</th><th>Learned score</th></tr></thead>
              <tbody>{e.benchmark.map((b) => <tr key={b.depth}><td>{b.depth}</td><td>{b.games}</td><td>{b.learned_wins} / {b.draws} / {b.hand_wins}</td><td className={b.learned_score >= 0.5 ? "ok" : "bad"}>{pct(b.learned_score)}</td></tr>)}</tbody>
            </table>
          </div>
        )}
        <p className="note"><b>{e.use ? "In use:" : "Not in use:"}</b> {e.use ? "the engine plays with the learned weights." : "the engine keeps the hand-set weights, because the learned ones did not do at least as well in every match."}</p>
      </section>
      <section className="card">
        <h2>Weights, hand-set and learned</h2>
        <p className="note flush">Centipawns (100 = one pawn) per unit of each feature, from white's side.</p>
        <div className="scroll">
          <table className="tbl dense static">
            <thead><tr><th>Feature</th><th>Middlegame: hand → learned</th><th>Endgame: hand → learned</th></tr></thead>
            <tbody>{feats.map((f) => (
              <tr key={f}><td className="name">{e.labels[f] ?? f}</td><td>{e.hand[f][0]} → <b>{e.weights[f][0]}</b></td><td>{e.hand[f][1]} → <b>{e.weights[f][1]}</b></td></tr>
            ))}</tbody>
          </table>
        </div>
      </section>
    </div>
  );
}

export default function MlLab() {
  const [tab, setTab] = useState<"data" | "models" | "eval" | "chess">("data");
  const [report, setReport] = useState<MlReport | null>(null);
  const [spec, setSpec] = useState<EvalSpec | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => { Promise.all([fetchMlReport(), fetchEvalSpec()]).then(([r, s]) => { setReport(r); setSpec(s); }).catch(() => setFailed(true)); }, []);
  return (
    <>
      <h1>ML Lab</h1>
      <p className="sub">Supervised learning on real Connect Four data and on chess self-play games, trained offline, with every result measured on positions the models never saw.</p>
      <div className="stack">
        <Seg label="ML Lab section" value={tab} onChange={setTab} options={[{ id: "data", label: "Data and preprocessing" }, { id: "models", label: "Model comparison" }, { id: "eval", label: "Learned evaluation" }, { id: "chess", label: "Chess evaluation" }]} />
        {failed && <p className="err">Could not load the results. Check your connection and try again.</p>}
        {!report && !failed && <p className="note">Loading…</p>}
        {tab === "chess" ? <ChessTab /> : report && spec && (tab === "data" ? <DataTab r={report} /> : tab === "models" ? <ModelsTab r={report} /> : <EvalTab e={spec} />)}
      </div>
    </>
  );
}
