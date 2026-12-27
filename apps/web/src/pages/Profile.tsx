import { Achievements } from "../components/Achievements";
import { useEffect, useState } from "react";
import {
  fetchAdaptive, fetchPlayerModels, fetchProfile,
  type Adaptive, type FeatureName, type FuzzyVariable, type PlayerModels, type Profile as ProfileData, type ProfileGame,
} from "../api";
import { Seg } from "../components/Seg";

const pct = (x: number, d = 0) => `${(x * 100).toFixed(d)}%`;
const GAME_NAME: Record<ProfileGame, string> = { tictactoe: "Tic-Tac-Toe", connect4: "Connect Four" };
const CELL = ["top-left", "top", "top-right", "left", "centre", "right", "bottom-left", "bottom", "bottom-right"];
const moveName = (game: ProfileGame, m: number) => (game === "tictactoe" ? `the ${CELL[m]} square` : `column ${m + 1}`);
const FEATURE: Record<FeatureName, string> = {
  accuracy: "Accuracy", error_rate: "Mistakes per move", centrality: "Plays near the centre",
  length: "Game length", score: "Results", accuracy_spread: "Ups and downs",
};
const SYMBOL_TONE = ["var(--good)", "var(--warn)", "var(--bad)"];
const SYMBOL_NAME = ["Good move", "Inaccuracy", "Mistake or blunder"];
const depthText = (d: number | null) => (d === null ? "to the end of the game" : `${d} move${d === 1 ? "" : "s"} ahead`);

function Skeleton() {
  return <div className="mlgrid">{[0, 1, 2, 3].map((i) => <section key={i} className="card skeleton" style={{ minHeight: 220 }} />)}</div>;
}

// ---------------- style map ----------------
function StyleMap({ models, me }: { models: PlayerModels; me?: ProfileData["style"] }) {
  const pts = models.points;
  const all = [...pts, ...(me ? [me.point] : [])];
  const xs = all.map((p) => p.x), ys = all.map((p) => p.y);
  const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
  const W = 520, H = 280, P = 18;
  const sx = (x: number) => P + ((x - x0) / (x1 - x0 || 1)) * (W - 2 * P);
  const sy = (y: number) => P + (1 - (y - y0) / (y1 - y0 || 1)) * (H - 2 * P);
  const names = models.clusters.names;
  return (
    <>
      <svg className="chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Map of playing styles: each dot is a simulated player, placed by the first two principal components">
        {pts.map((p, i) => {
          const mine = me && p.cluster === me.cluster;
          return <circle key={i} cx={sx(p.x)} cy={sy(p.y)} r="3.2" fill={mine ? "var(--accent)" : "var(--muted)"} opacity={mine ? 0.75 : 0.35} />;
        })}
        {models.clusters.centroids_xy.map((c, j) => (
          <text key={j} x={sx(c.x)} y={sy(c.y) - 8} textAnchor="middle" className="ax" style={{ fontWeight: 700 }}>{names[j]?.name}</text>
        ))}
        {me && (
          <g className="pop">
            <circle cx={sx(me.point.x)} cy={sy(me.point.y)} r="11" fill="none" stroke="var(--human)" strokeWidth="2" />
            <circle cx={sx(me.point.x)} cy={sy(me.point.y)} r="6" fill="var(--human)" />
          </g>
        )}
      </svg>
      <p className="legend">
        {me && <span className="lg"><i className="k" style={{ background: "var(--human)" }} />You</span>}
        {me && <span className="lg"><i className="k" style={{ background: "var(--accent)" }} />Players in your group</span>}
        <span className="lg"><i className="k" style={{ background: "var(--muted)" }} />{me ? "Other" : "Simulated"} players</span>
      </p>
    </>
  );
}

function Diverging({ z }: { z: number }) {
  const v = Math.max(-2.5, Math.min(2.5, z)) / 2.5;
  return (
    <span className="track" style={{ position: "relative" }} aria-hidden="true">
      <i style={{ position: "absolute", left: v < 0 ? `${50 + v * 50}%` : "50%", width: `${Math.abs(v) * 50}%`, background: v < 0 ? "var(--muted)" : "var(--accent)" }} />
      <b style={{ position: "absolute", left: "50%", top: -2, bottom: -2, borderLeft: "1px solid var(--line-strong)" }} />
    </span>
  );
}

function StyleCard({ p, models }: { p: ProfileData; models: PlayerModels }) {
  const s = p.style;
  const group = s ? models.clusters.names[s.cluster] : undefined;
  return (
    <section className="card wide reveal">
      <h2>Your playing style</h2>
      {s && group ? (
        <p className="note flush">K-means groups players with similar habits. You sit in the <b>{group.name}</b> group. The map squeezes six measurements into two directions with PCA, so nearby dots play alike.</p>
      ) : (
        <p className="note flush">Play at least 3 games of {GAME_NAME[p.game]} to be placed on the map. Until then it shows the simulated population the groups were learned from.</p>
      )}
      <div className="split">
        <div><StyleMap models={models} me={s} /></div>
        {s && p.features && (
          <div>
            <h3>Compared with the population</h3>
            {(Object.keys(FEATURE) as FeatureName[]).map((f) => (
              <div key={f} className="hrow" style={{ gridTemplateColumns: "minmax(0, 1fr) 90px 64px" }}>
                <span>{FEATURE[f]}</span>
                <Diverging z={s.z[f]} />
                <span className="mono">{f === "accuracy" ? p.features![f].toFixed(0) : f === "score" || f === "error_rate" || f === "centrality" || f === "length" ? pct(p.features![f]) : p.features![f].toFixed(1)}</span>
              </div>
            ))}
            <p className="note">Bars show how far you are from the average simulated player: right is higher, left is lower.</p>
          </div>
        )}
      </div>
    </section>
  );
}

// ---------------- Markov ----------------
function MarkovCard({ p }: { p: ProfileData }) {
  const m = p.markov!;
  const rows = [{ name: "Guessing at random", acc: m.chance, size: null as number | null }, ...m.orders.map((o) => ({
    name: o.order === 0 ? "Your favourite moves (order 0)" : `After your last ${o.order === 1 ? "move" : "2 moves"} (order ${o.order})`,
    acc: o.accuracy, size: o.table_size,
  }))];
  const best = Math.max(...m.orders.map((o) => o.accuracy));
  return (
    <section className="card reveal" style={{ ["--i" as string]: 1 }}>
      <h2>How predictable are you?</h2>
      <p className="note flush">A Markov chain guesses your next move from the moves you just played, learning as it goes (it never sees the future). Higher orders remember more but need more games to fill their table.</p>
      {rows.map((r) => (
        <div key={r.name} className="hrow" style={{ gridTemplateColumns: "minmax(0, 1fr) 90px 92px" }}>
          <span>{r.name}</span>
          <span className="track"><i style={{ width: pct(r.acc), background: r.size === null ? "var(--muted)" : "var(--accent)" }} /></span>
          <span className="mono">{pct(r.acc)}{r.size !== null ? ` · ${r.size}` : ""}</span>
        </div>
      ))}
      <p className="note">The number after each score is the table size. {best > m.chance * 1.25 ? "Your moves are noticeably more predictable than chance." : "So far your moves are hard to predict from your recent moves."} Next game, the model expects you to open with <b>{moveName(p.game, m.next_opening)}</b>.</p>
    </section>
  );
}

// ---------------- HMM form ----------------
function FormCard({ p, models }: { p: ProfileData; models: PlayerModels }) {
  const f = p.form;
  if (!f) {
    return (
      <section className="card reveal" style={{ ["--i" as string]: 2 }}>
        <h2>Your form</h2>
        <p className="note flush">A hidden Markov model needs at least 5 of your moves that were real choices (not forced) before it can estimate your form.</p>
      </section>
    );
  }
  const n = f.careless.length, W = 520, H = 190, top = 12, bottom = 150;
  const x = (i: number) => 14 + (i / Math.max(n - 1, 1)) * (W - 28);
  const y = (v: number) => bottom - v * (bottom - top);
  const line = f.careless.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join("");
  const stay = models.hmm.a[1][1];
  return (
    <section className="card reveal" style={{ ["--i" as string]: 2 }}>
      <h2>Your form</h2>
      <p className="note flush">The hidden Markov model treats your form as a hidden state, <b>focused</b> or <b>careless</b>, and reads it from the quality of each move. Right now: <b>{pct(f.careless_now)}</b> chance you are in a careless spell.</p>
      <svg className="chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Chance of a careless spell after each of your recent moves">
        {f.viterbi.map((s, i) => s === 1 && <rect key={`v${i}`} x={x(i) - (W - 28) / Math.max(n - 1, 1) / 2} y={top} width={(W - 28) / Math.max(n - 1, 1)} height={bottom - top} fill="var(--warn)" opacity="0.13" />)}
        {[0, 0.5, 1].map((v) => <line key={v} className="grid" x1="14" x2={W - 14} y1={y(v)} y2={y(v)} />)}
        {f.game_starts.map((g) => <line key={`g${g}`} x1={x(g)} x2={x(g)} y1={top} y2={bottom} stroke="var(--line-strong)" strokeDasharray="3 4" />)}
        <path className="ln a draw-in" pathLength={1} d={line} style={{ stroke: "var(--warn)" }} />
        {f.symbols.map((s, i) => <circle key={`s${i}`} cx={x(i)} cy={bottom + 16} r="3.2" fill={SYMBOL_TONE[s]} />)}
        <text className="ax" x="16" y={top + 10}>careless 100%</text>
        <text className="ax" x="16" y={bottom - 4}>0%</text>
        <text className="ax" x={W - 14} y={H - 4} textAnchor="end">your last {n} moves →</text>
      </svg>
      <p className="legend">
        <span className="lg"><i className="k" style={{ background: "var(--warn)" }} />Chance of a careless spell</span>
        <span className="lg"><i className="k" style={{ background: "var(--warn)", opacity: 0.35, borderRadius: 2 }} />Most likely careless (Viterbi)</span>
        {SYMBOL_NAME.map((nm, i) => <span key={nm} className="lg"><i className="k" style={{ background: SYMBOL_TONE[i] }} />{nm}</span>)}
      </p>
      <p className="note">Dashed lines mark the start of each game. Learned from the population: a careless spell lasts about {(1 / (1 - stay)).toFixed(1)} moves on average.</p>
      {weakHmm(models) && <p className="note"><b>Treat this as rough.</b> In {GAME_NAME[p.game]} the form model did not beat simply guessing "focused" on test players, so "careless" here mostly means "playing like a weaker player". The "How the models work" tab has the numbers.</p>}
    </section>
  );
}

const weakHmm = (m: PlayerModels) => m.hmm.streaky_state_accuracy !== null && m.hmm.streaky_baseline !== null && m.hmm.streaky_state_accuracy <= m.hmm.streaky_baseline;

// ---------------- anomalies ----------------
function AnomalyCard({ p }: { p: ProfileData }) {
  const rows = p.anomalies ?? [];
  const flagged = rows.filter((r) => r.flagged).length;
  return (
    <section className="card reveal" style={{ ["--i" as string]: 3, gridColumn: "1 / -1" }}>
      <h2>Unusual games</h2>
      <p className="note flush">An Isolation Forest scores how easy each game is to separate from typical games. A score near 1 means very unusual; the threshold flags the top 5% of the population. {flagged ? `${flagged} of your last ${rows.length} games stand out.` : `None of your last ${rows.length} games stand out.`}</p>
      <div className="scroll">
        <table className="tbl dense">
          <thead><tr><th>Game</th><th>Result</th><th>Accuracy</th><th>Unusual score</th><th>Most unusual</th></tr></thead>
          <tbody>
            {rows.slice(0, 12).map((r) => (
              <tr key={r.id} className={r.flagged ? "best" : undefined}>
                <td className="name">{r.label}<small style={{ display: "block", color: "var(--muted)", fontFamily: "var(--mono)", fontWeight: 400 }}>{new Date(r.created_at).toLocaleDateString()}</small></td>
                <td><span className={`chip ${r.result}`}>{r.result}</span></td>
                <td>{r.accuracy.toFixed(0)}</td>
                <td><span className="bar"><i style={{ width: pct(r.score), background: r.flagged ? "var(--warn)" : "var(--muted)" }} /></span>{r.score.toFixed(2)}</td>
                <td style={{ fontFamily: "inherit" }}>{r.flagged ? `${r.direction} ${FEATURE[r.unusual as FeatureName]?.toLowerCase() ?? r.unusual}` : "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

// ---------------- fuzzy ----------------
function Membership({ v, value, degrees, fill }: { v: FuzzyVariable; value?: number; degrees?: Record<string, number>; fill?: number[] }) {
  const W = 300, H = 116, top = 22, bottom = 92;
  const x = (t: number) => 10 + ((t - v.lo) / (v.hi - v.lo)) * (W - 20);
  const y = (m: number) => bottom - m * (bottom - top);
  const area = fill ? `M${x(v.lo)},${bottom}` + fill.map((m, i) => `L${x(v.lo + (i / (fill.length - 1)) * (v.hi - v.lo)).toFixed(1)},${y(m).toFixed(1)}`).join("") + `L${x(v.hi)},${bottom}Z` : "";
  return (
    <svg className="chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Fuzzy sets for ${v.label}`}>
      <line className="grid" x1="10" x2={W - 10} y1={bottom} y2={bottom} />
      {fill && <path d={area} fill="var(--accent)" opacity="0.3" />}
      {Object.entries(v.sets).map(([name, [a, b, c, d]]) => {
        const on = (degrees?.[name] ?? 0) > 0;
        return (
          <g key={name}>
            <path className="ln" d={`M${x(a)},${y(0)}L${x(b)},${y(1)}L${x(c)},${y(1)}L${x(d)},${y(0)}`} style={{ stroke: on ? "var(--accent)" : "var(--line-strong)", strokeWidth: on ? 2.2 : 1.5 }} />
            <text className="ax" x={(x(b) + x(c)) / 2} y={top - 8} textAnchor="middle" style={on ? { fill: "var(--text)", fontWeight: 700 } : undefined}>
              {name}
            </text>
          </g>
        );
      })}
      {value !== undefined && (
        <g>
          <line x1={x(value)} x2={x(value)} y1={top - 4} y2={bottom} stroke="var(--human)" strokeWidth="2" />
          <circle cx={x(value)} cy={bottom} r="4" fill="var(--human)" />
        </g>
      )}
      <text className="ax" x="10" y={H - 4}>{v.lo}</text>
      <text className="ax" x={W - 10} y={H - 4} textAnchor="end">{v.hi}</text>
    </svg>
  );
}

function FuzzyCard({ a, game }: { a: Adaptive; game: ProfileGame }) {
  const [ins, out] = [a.variables.slice(0, 3), a.variables[3]];
  const rules = [...a.rules].sort((r, s) => s.strength - r.strength);
  return (
    <section className="card wide reveal" style={{ ["--i" as string]: 4 }}>
      <div className="between" style={{ flexWrap: "wrap", gap: 12 }}>
        <h2 style={{ margin: 0 }}>Adaptive difficulty</h2>
        <a className="btn primary" href={game === "tictactoe" ? "#/tictactoe" : "#/connect4"}>Play {GAME_NAME[game]} on Adaptive</a>
      </div>
      <p className="note">A fuzzy-logic controller reads your recent games and sets how hard the AI plays. {a.note}</p>
      <ol className="steps">
        <li><b>Fuzzify.</b> Each measurement belongs partly to overlapping sets. Your value is the terracotta line.</li>
      </ol>
      <div className="mlgrid" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(min(240px, 100%), 1fr))", marginTop: 8 }}>
        {ins.map((v) => (
          <div key={v.name}>
            <h3>{v.label}{a.inputs ? `: ${v.name === "accuracy" ? a.inputs.accuracy.toFixed(0) : (a.inputs as Record<string, number>)[v.name].toFixed(2)}` : ""}</h3>
            <Membership v={v} value={a.inputs ? (a.inputs as Record<string, number>)[v.name] : undefined} degrees={a.memberships?.[v.name]} />
            {a.memberships && <p className="mono" style={{ margin: ".2rem 0 0", color: "var(--muted)" }}>{Object.entries(a.memberships[v.name]).map(([k, d]) => `${k} ${d.toFixed(2)}`).join(" · ")}</p>}
          </div>
        ))}
      </div>
      <ol className="steps" start={2}>
        <li><b>Apply the rules.</b> AND takes the smaller membership; that is how strongly each rule fires.</li>
      </ol>
      <div style={{ marginTop: 6 }}>
        {(rules.length ? rules : []).map((r) => (
          <div key={r.rule} className="hrow" style={{ gridTemplateColumns: "minmax(0, 1fr) 90px 48px", opacity: r.strength > 0 ? 1 : 0.45 }}>
            <span style={{ fontSize: ".82rem" }}>{r.rule}</span>
            <span className="track"><i style={{ width: pct(r.strength), background: "var(--accent)" }} /></span>
            <span className="mono">{r.strength.toFixed(2)}</span>
          </div>
        ))}
        {!rules.length && <p className="note">No games yet, so no rule fires and the controller uses the middle setting.</p>}
      </div>
      <ol className="steps" start={3}>
        <li><b>Combine and defuzzify.</b> Each output set is cut at its rule strength, the pieces are merged, and the centre of the shaded area is the challenge.</li>
      </ol>
      <div className="split center">
        <div>
          <Membership v={out} value={a.challenge} fill={a.aggregate.length ? a.aggregate : undefined} />
        </div>
        <div className="kpis">
          <div className="kpi"><b>{a.challenge.toFixed(0)}</b><span>Challenge out of 100</span></div>
          <div className="kpi"><b>{a.settings.depth ?? "full"}</b><span>Looks {depthText(a.settings.depth)}</span></div>
          <div className="kpi"><b>{pct(a.settings.epsilon)}</b><span>Chance of a deliberate slip</span></div>
        </div>
      </div>
    </section>
  );
}

// ---------------- population models tab ----------------
function ModelsTab({ m }: { m: PlayerModels }) {
  const label = Object.fromEntries(m.population.personas.map((p) => [p.id, p.label])) as Record<string, string>;
  const personaName = (id: string) => label[id] ?? (id === "real" ? "Real players" : id);
  const h = m.hmm, an = m.anomaly;
  const maxScore = Math.max(an.threshold, ...Object.values(an.mean_score));
  const ks = m.clusters.k_curve;
  const sMax = Math.max(...ks.map((r) => r.silhouette));
  return (
    <div className="mlgrid">
      <section className="card wide reveal">
        <h2>Where the data comes from</h2>
        <p className="note flush">The site has few real players so far, so the population models were trained on <b>simulated players</b> with known styles, each playing the real engines and analysed by the same post-game review. Because the true style of every simulated player is known, each model can be checked: did it find what was planted? Trained {m.trained}.</p>
        <div className="kpis six" style={{ marginTop: 14 }}>
          <div className="kpi"><b>{m.population.players}</b><span>Players</span></div>
          <div className="kpi"><b>{m.population.games.toLocaleString()}</b><span>Games analysed</span></div>
          <div className="kpi"><b>{m.clusters.k}</b><span>Groups found</span></div>
          <div className="kpi"><b>{m.clusters.ari_styles.toFixed(2)}</b><span>Group match (ARI)</span><small>1 = perfect, 0 = chance</small></div>
          <div className="kpi"><b>{an.auc.toFixed(2)}</b><span>Anomaly AUC</span><small>1 = perfect, 0.5 = chance</small></div>
          <div className="kpi"><b>{h.streaky_state_accuracy !== null ? pct(h.streaky_state_accuracy) : "—"}</b><span>Form states recovered</span><small>always guessing the usual state: {h.streaky_baseline !== null ? pct(h.streaky_baseline) : "—"}</small></div>
        </div>
        <div className="scroll">
          <table className="tbl dense">
            <thead><tr><th>Persona</th><th>How it plays</th><th>Players</th></tr></thead>
            <tbody>{m.population.personas.map((p) => (
              <tr key={p.id}><td className="name">{p.label}{p.anomaly ? " (anomaly)" : ""}</td><td style={{ fontFamily: "inherit" }}>{p.description}</td><td>{m.population.by_persona[p.id] ?? 0}</td></tr>
            ))}</tbody>
          </table>
        </div>
      </section>

      <section className="card reveal" style={{ ["--i" as string]: 1 }}>
        <h2>K-means: how many groups?</h2>
        <p className="note flush">K-means was run for k = 2 to 7 on six standardised features per player. The silhouette score (how well each player fits its own group rather than the next one) picked k = {m.clusters.k}.</p>
        {ks.map((r) => (
          <div key={r.k} className="hrow" style={{ gridTemplateColumns: "60px minmax(0, 1fr) 70px" }}>
            <span style={r.k === m.clusters.k ? { fontWeight: 700 } : undefined}>k = {r.k}</span>
            <span className="track"><i style={{ width: pct(Math.max(r.silhouette, 0) / (sMax || 1)), background: r.k === m.clusters.k ? "var(--accent)" : "var(--muted)" }} /></span>
            <span className="mono">{r.silhouette.toFixed(3)}</span>
          </div>
        ))}
        <div className="scroll">
          <table className="tbl dense">
            <thead><tr><th>Group</th><th>Players</th><th>Purity</th><th>Made of</th></tr></thead>
            <tbody>{m.clusters.names.map((g) => (
              <tr key={g.id}><td className="name">{g.name}</td><td>{g.size}</td><td>{pct(g.purity)}</td>
                <td style={{ fontFamily: "inherit", fontSize: ".8rem" }}>{Object.entries(g.members).sort((a, b) => b[1] - a[1]).map(([k, v]) => `${personaName(k)} ${v}`).join(", ")}</td></tr>
            ))}</tbody>
          </table>
        </div>
      </section>

      <section className="card reveal" style={{ ["--i" as string]: 2 }}>
        <h2>Style map (PCA)</h2>
        <StyleMap models={m} />
        <p className="note">The two directions keep {pct(m.pca.explained[0] + m.pca.explained[1])} of the variation between players. Labels sit at each group's centre.</p>
      </section>

      <section className="card reveal" style={{ ["--i" as string]: 3 }}>
        <h2>Isolation Forest: spotting odd games</h2>
        <p className="note flush">100 random trees, trained on every game's five features. Average unusual score per persona (the line is the flagging threshold):</p>
        {Object.entries(an.mean_score).sort((a, b) => b[1] - a[1]).map(([k, v]) => (
          <div key={k} className="hrow" style={{ gridTemplateColumns: "minmax(0, 1fr) 110px 56px" }}>
            <span>{personaName(k)}</span>
            <span className="track" style={{ position: "relative", overflow: "visible" }}>
              <i style={{ width: pct(v / maxScore), background: m.population.personas.find((p) => p.id === k)?.anomaly ? "var(--warn)" : "var(--muted)" }} />
              <b style={{ position: "absolute", left: pct(an.threshold / maxScore), top: -3, bottom: -3, borderLeft: "2px solid var(--text)" }} />
            </span>
            <span className="mono">{v.toFixed(3)}</span>
          </div>
        ))}
        <p className="note">At the threshold, {pct(an.precision)} of flagged games really came from an anomalous persona (precision) and {pct(an.recall)} of anomalous games were flagged (recall).</p>
      </section>

      <section className="card reveal" style={{ ["--i" as string]: 4 }}>
        <h2>Hidden Markov model of form</h2>
        <p className="note flush">Two hidden states, three kinds of observed move, learned with Baum-Welch on 75% of players and tested on the rest. Only the Streaky persona really switches state, so it is the test.</p>
        <div className="scroll">
          <table className="tbl dense">
            <thead><tr><th>From \ to</th>{h.states.map((s) => <th key={s}>{s}</th>)}<th style={{ borderLeft: "1px solid var(--line)" }}>{h.symbols[0]}</th><th>{h.symbols[1]}</th><th>{h.symbols[2]}</th></tr></thead>
            <tbody>{h.states.map((s, i) => (
              <tr key={s}><td className="name">{s}</td>{h.a[i].map((v, j) => <td key={j}>{pct(v)}</td>)}{h.b[i].map((v, j) => <td key={`b${j}`} style={j === 0 ? { borderLeft: "1px solid var(--line)" } : undefined}>{pct(v)}</td>)}</tr>
            ))}</tbody>
          </table>
        </div>
        <h3>Share of moves decoded as careless</h3>
        {Object.entries(h.careless_share).sort((a, b) => b[1] - a[1]).map(([k, v]) => (
          <div key={k} className="hrow" style={{ gridTemplateColumns: "minmax(0, 1fr) 110px 56px" }}>
            <span>{personaName(k)}</span><span className="track"><i style={{ width: pct(v), background: "var(--warn)" }} /></span><span className="mono">{pct(v)}</span>
          </div>
        ))}
      </section>

      <section className="card reveal" style={{ ["--i" as string]: 5 }}>
        <h2>Markov chains: who is predictable?</h2>
        <p className="note flush">Next-move accuracy per player (learning as it goes), averaged per persona. The Habitual persona has planted move habits, so it should stand out.</p>
        <div className="scroll">
          <table className="tbl dense">
            <thead><tr><th>Persona</th><th>Chance</th><th>Order 0</th><th>Order 1</th><th>Order 2</th></tr></thead>
            <tbody>{Object.entries(m.markov).map(([k, r]) => (
              <tr key={k}><td className="name">{personaName(k)}</td><td>{pct(r.chance)}</td>{r.orders.map((o) => <td key={o.order}>{pct(o.accuracy)}</td>)}</tr>
            ))}</tbody>
          </table>
        </div>
      </section>

      <section className="card wide reveal" style={{ ["--i" as string]: 6 }}>
        <h2>Limits, stated plainly</h2>
        <ul className="findings">
          <li>The groups, the anomaly threshold and the form model are learned from simulated players. Real people may play in ways the personas do not cover, so your group is a description, not a verdict.</li>
          <li>Simulated players meet a fixed-depth Connect Four opponent instead of the site's 1.5-second time limit, so the simulation does not depend on machine speed.</li>
          <li>Move quality comes from the same engine review as the History page (exact for Tic-Tac-Toe, 7 moves deep for Connect Four), so it is only as good as that review.</li>
          {weakHmm(m) && <li><b>The form model does not work well here.</b> On held-out Streaky players it recovered the true state {pct(m.hmm.streaky_state_accuracy ?? 0)} of the time, below the {pct(m.hmm.streaky_baseline ?? 0)} of always guessing "focused". Its two states mostly separate weaker from stronger players instead of good and bad spells.</li>}
          {m.anomaly.auc < 0.75 && <li><b>Anomaly detection is only moderate.</b> An AUC of {m.anomaly.auc.toFixed(2)} means odd games often look like normal ones by these five features; flagged games are worth a look, not proof of anything.</li>}
          {m.clusters.ari_styles < 0.5 && <li><b>The groups only partly match the planted styles</b> (ARI {m.clusters.ari_styles.toFixed(2)}). Several personas play alike by these features, so the silhouette prefers fewer, broader groups.</li>}
          <li>The models can be retrained with real players included once enough people have played (training script option <code>--db</code>).</li>
        </ul>
      </section>
    </div>
  );
}

// ---------------- page ----------------
export default function Profile() {
  const [game, setGame] = useState<ProfileGame>("tictactoe");
  const [tab, setTab] = useState<"me" | "models">("me");
  const [data, setData] = useState<{ p: ProfileData; a: Adaptive; m: PlayerModels | null } | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    setData(null);
    setError(null);
    Promise.all([fetchProfile(game), fetchAdaptive(game), fetchPlayerModels(game).catch(() => null)])
      .then(([p, a, m]) => { if (live) setData({ p, a, m }); })
      .catch((e: Error) => { if (live) setError(e.message); });
    return () => { live = false; };
  }, [game]);

  const p = data?.p, m = data?.m;
  const group = p?.style && m ? m.clusters.names[p.style.cluster]?.name : undefined;
  return (
    <>
      <h1>Profile</h1>
      <p className="sub">How you play, learned from your analysed games: your style, your habits, your form and the difficulty that suits you.</p>
      <div className="toolbar">
        <Seg label="Game" value={game} onChange={setGame} options={[{ id: "tictactoe", label: "Tic-Tac-Toe" }, { id: "connect4", label: "Connect Four" }]} />
        <Seg label="View" value={tab} onChange={setTab} options={[{ id: "me", label: "Your profile" }, { id: "models", label: "How the models work" }]} />
      </div>
      <div style={{ marginTop: 18 }}>
        {error ? (
          <section className="card"><h2>Could not load the profile</h2><p className="note flush">{error}</p></section>
        ) : !data || !p ? (
          <Skeleton />
        ) : tab === "models" ? (
          m ? <ModelsTab m={m} /> : <section className="card"><p className="note flush">The player models for {GAME_NAME[game]} have not been trained yet.</p></section>
        ) : (
          <div className="stack">
            {p.pending > 0 && (
              <div className="banner" role="status">
                <div><b>{p.pending} game{p.pending === 1 ? " is" : "s are"} still being analysed</b><span>The engine reviews each game once in the background. Come back in a minute to include {p.pending === 1 ? "it" : "them"}.</span></div>
              </div>
            )}
            {p.games === 0 ? (
              <section className="card reveal">
                <h2>No analysed {GAME_NAME[game]} games yet</h2>
                <p className="note flush">Play a few games against the AI and your profile builds itself: style needs 3 games, form needs 5 real choices.</p>
                <div className="row" style={{ marginTop: 14 }}><a className="btn primary" href={game === "tictactoe" ? "#/tictactoe" : "#/connect4"}>Play {GAME_NAME[game]}</a></div>
              </section>
            ) : (
              <div className="kpis six reveal">
                <div className="kpi"><b>{p.games}</b><span>Games analysed</span></div>
                <div className="kpi"><b>{p.features!.accuracy.toFixed(0)}</b><span>Average accuracy</span></div>
                <div className="kpi"><b>{pct(p.features!.error_rate)}</b><span>Mistakes per move</span></div>
                <div className="kpi"><b style={{ fontSize: "1rem", lineHeight: 1.9 }}>{group ?? "—"}</b><span>Style group</span></div>
                <div className="kpi"><b>{p.form ? pct(p.form.careless_now) : "—"}</b><span>Chance of careless spell</span></div>
                <div className="kpi"><b>{data.a.challenge.toFixed(0)}</b><span>Adaptive challenge</span></div>
              </div>
            )}
            <Achievements index={1} />
            <div className="mlgrid">
              {m && <StyleCard p={p} models={m} />}
              {p.markov && <MarkovCard p={p} />}
              {p.games > 0 && m && <FormCard p={p} models={m} />}
              {p.anomalies && p.anomalies.length > 0 && <AnomalyCard p={p} />}
              <FuzzyCard a={data.a} game={game} />
            </div>
          </div>
        )}
      </div>
    </>
  );
}
