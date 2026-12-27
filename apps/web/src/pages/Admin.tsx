import { useEffect, useState } from "react";
import { fetchAdminAnalytics, fetchAdminHealth, testLlm, type AdminAnalytics, type AdminHealth, type DayCount, type HealthCheck, type LlmTest } from "../api";
import { Seg } from "../components/Seg";
import { Lines } from "./MlLab";
import { usePlayer } from "../session";

const WORD = { ok: "Up", warn: "Needs attention", down: "Down", off: "Not set" };
const GAME = { tictactoe: "Tic-Tac-Toe", connect4: "Connect Four", chess: "Chess" } as Record<string, string>;
const when = (iso?: string | null) => (!iso ? "–" : iso.length === 10 ? new Date(`${iso}T00:00:00`).toLocaleDateString() : new Date(iso).toLocaleString());

function Pill({ s }: { s: "ok" | "warn" | "down" | "off" }) {
  return <span className={`chip status-${s}`}><i className="dot" aria-hidden="true" />{WORD[s]}</span>;
}

function Outcomes({ title, o }: { title: string; o: { total: number; llm: number; rewritten: number; template: number; avg_ms: number; reasons: [string, number][] } }) {
  return (
    <div>
      <h3>{title} · last 24 hours</h3>
      {o.total === 0 ? <p className="note flush">None yet.</p> : (
        <>
          <p className="note flush">{o.total} answered · {o.llm} by the language model{o.rewritten ? ` (${o.rewritten} after a rewrite)` : ""} · {o.template} fell back to the template · {o.avg_ms} ms on average</p>
          {o.reasons.length > 0 && <ul className="rules">{o.reasons.map(([r, n]) => <li key={r}>{r} · {n}</li>)}</ul>}
        </>
      )}
    </div>
  );
}

function Details({ c }: { c: HealthCheck }) {
  if (c.name === "Database" && c.counts) {
    return <p className="note flush">{Object.entries(c.counts).map(([k, v]) => `${v.toLocaleString()} ${k}`).join(" · ")}</p>;
  }
  if (c.name === "Language models" && c.providers) {
    return (
      <div className="scroll">
        <table className="tbl dense static">
          <thead><tr><th>Provider</th><th>Model</th><th>Status</th><th>Detail</th></tr></thead>
          <tbody>{c.providers.map((p) => <tr key={p.name}><td>{p.name}</td><td>{p.model}</td><td><Pill s={p.status} /></td><td>{p.why}</td></tr>)}</tbody>
        </table>
      </div>
    );
  }
  if (c.name === "Engines" && c.agents) {
    return (
      <div className="scroll">
        <table className="tbl dense static">
          <thead><tr><th>Game</th><th>Engine</th><th>Status</th><th>Legal move</th><th>ms</th></tr></thead>
          <tbody>{c.agents.map((a, i) => <tr key={i}><td>{GAME[a.game]}</td><td>{a.agent}</td><td><Pill s={a.status} /></td><td>{a.error ?? (a.legal ? "yes" : "no")}</td><td>{a.ms ?? "–"}</td></tr>)}</tbody>
        </table>
      </div>
    );
  }
  if (c.name === "Coaches" && c.rule_coach && c.last_24h) {
    return (
      <div className="stack">
        <p className="note flush">Rule coach on the test positions: {c.rule_coach.map((r) => `${GAME[r.game]} ${r.error ?? (r.legal ? `legal hint in ${r.ms} ms` : "illegal hint")}`).join(" · ")}</p>
        <Outcomes title="Coach explanations" o={c.last_24h.coach} />
        <Outcomes title="Post-game reports" o={c.last_24h.report} />
      </div>
    );
  }
  if (c.name === "ML models" && c.models) {
    return (
      <div className="scroll">
        <table className="tbl dense static">
          <thead><tr><th>Model</th><th>Status</th><th>Trained</th><th>Runs recorded</th><th>Size</th></tr></thead>
          <tbody>{c.models.map((m) => <tr key={m.model}><td>{m.label}</td><td><Pill s={m.status} /></td><td>{m.error ?? when(m.trained_at)}</td><td>{m.runs_recorded ?? "–"}</td><td>{m.kb !== undefined ? `${m.kb} KB` : "–"}</td></tr>)}</tbody>
        </table>
      </div>
    );
  }
  return null;
}

type Tab = "overview" | "usage" | "models";
const TABS: { id: Tab; label: string }[] = [{ id: "overview", label: "Overview" }, { id: "usage", label: "Usage" }, { id: "models", label: "Models" }];
const WIDE = new Set(["Language models", "Engines", "Coaches", "ML models"]);
const REASON: Record<string, string> = { line: "Line made", full: "Board full", resign: "Resigned", time: "On time", agreed: "Draw agreed", abandon: "Abandoned",
  checkmate: "Checkmate", stalemate: "Stalemate", material: "Insufficient material", repetition: "Repetition", fifty: "Fifty-move rule" };
const short = (d: string) => new Date(`${d}T00:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short" });
const pct = (x: number) => `${Math.round(x * 100)}%`;

function Kpi({ label, value, note }: { label: string; value: string | number; note?: string }) {
  return <div className="kpi"><span>{label}</span><b>{typeof value === "number" ? value.toLocaleString() : value}</b>{note && <small>{note}</small>}</div>;
}

/** A 14-day bar chart of one or two stacked series. Hover a day for its numbers; the table view lists them all. */
function DayBars({ title, rows, keys, names, cls, max }: { title: string; rows: DayCount[]; keys: string[]; names: string[]; cls: string[]; max?: number }) {
  const W = 300, H = 110, B = 18, T = 14;
  const top = Math.max(1, max ?? Math.max(...rows.map((r) => keys.reduce((a, k) => a + Number(r[k]), 0))));
  const bw = W / rows.length;
  const total = rows.reduce((a, r) => a + keys.reduce((b, k) => b + Number(r[k]), 0), 0);
  return (
    <figure className="daybars">
      <figcaption><span>{title}</span><b className="mono">{total.toLocaleString()}</b></figcaption>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${title}: ${total} in 14 days`}>
        <line className="base" x1={0} x2={W} y1={H - B} y2={H - B} />
        {rows.map((r, i) => {
          let y = H - B;
          const sum = keys.reduce((a, k) => a + Number(r[k]), 0);
          return (
            <g key={r.day}>
              <rect className="hit" x={i * bw} y={T} width={bw} height={H - B - T}><title>{short(r.day)}: {keys.map((k, j) => `${names[j]} ${r[k]}`).join(", ")}</title></rect>
              {keys.map((k, j) => {
                const h = (Number(r[k]) / top) * (H - B - T);
                if (h <= 0) return null;
                y -= h;
                return <rect key={k} className={`dbar ${cls[j]}`} x={i * bw + 2} y={y + (j ? 0 : 0)} width={bw - 4} height={Math.max(1.5, h - (j ? 2 : 0))} rx={2} pointerEvents="none" />;
              })}
              {sum > 0 && sum === Math.max(...rows.map((q) => keys.reduce((a, k) => a + Number(q[k]), 0))) && <text className="ax" x={i * bw + bw / 2} y={y - 3} textAnchor="middle">{sum}</text>}
            </g>
          );
        })}
        <text className="ax" x={0} y={H - 3}>{short(rows[0].day)}</text>
        <text className="ax" x={W} y={H - 3} textAnchor="end">today</text>
      </svg>
      {keys.length > 1 && <p className="legend">{names.map((n, j) => <span key={n}><i className={`k ${cls[j]}`} />{n} </span>)}</p>}
    </figure>
  );
}

function TableView({ rows, keys, names }: { rows: DayCount[]; keys: string[]; names: string[] }) {
  return (
    <details className="tview"><summary>Show as a table</summary>
      <div className="scroll"><table className="tbl dense static"><thead><tr><th>Day</th>{names.map((n) => <th key={n}>{n}</th>)}</tr></thead>
        <tbody>{rows.map((r) => <tr key={r.day}><td>{short(r.day)}</td>{keys.map((k) => <td key={k}>{r[k]}</td>)}</tr>)}</tbody></table></div>
    </details>
  );
}

function Usage({ a }: { a: AdminAnalytics }) {
  const gmax = Math.max(1, ...a.games.per_day.flatMap((r) => ["tictactoe", "connect4", "chess"].map((k) => Number(r[k]))));
  const amax = Math.max(1, ...a.ai.per_day.flatMap((r) => ["coach", "report", "rookie"].map((k) => Number(r[k]))));
  const src = (o: Record<string, number>) => { const t = (o.llm ?? 0) + (o.template ?? 0); return t ? `${o.llm ?? 0} by the language model (${o.rewritten ?? 0} after a rewrite), ${o.template ?? 0} by the template: ${pct((o.llm ?? 0) / t)} model` : "None in 14 days."; };
  return (
    <div className="stack">
      <div className="kpis six">
        <Kpi label="Accounts" value={a.players.accounts} note={`${a.players.guests.toLocaleString()} guests`} />
        <Kpi label="Games vs the AI" value={a.games.total} note={Object.entries(a.games.by_game).map(([g, n]) => `${GAME[g] ?? g} ${n}`).join(" · ")} />
        <Kpi label="Online games" value={a.online.finished} note={`${a.online.rated} rated · ${a.online.waiting_or_playing} open now`} />
        <Kpi label="Rookies trained" value={a.ai.rookies_trained} note="players with a trained Rookie" />
      </div>
      <section className="card">
        <h2>Games per day</h2><p className="note flush">Last 14 days, same scale in each panel.</p>
        <div className="multiples">
          {(["tictactoe", "connect4", "chess"] as const).map((g) => <DayBars key={g} title={GAME[g]} rows={a.games.per_day} keys={[g]} names={[GAME[g]]} cls={["s1"]} max={gmax} />)}
        </div>
        <TableView rows={a.games.per_day} keys={["tictactoe", "connect4", "chess"]} names={["Tic-Tac-Toe", "Connect Four", "Chess"]} />
      </section>
      <div className="admin-grid">
        <section className="card">
          <h2>New players per day</h2>
          <DayBars title="Players who joined" rows={a.players.new as unknown as DayCount[]} keys={["accounts", "guests"]} names={["Accounts", "Guests"]} cls={["s1", "s0"]} />
          <TableView rows={a.players.new as unknown as DayCount[]} keys={["accounts", "guests"]} names={["Accounts", "Guests"]} />
        </section>
        <section className="card">
          <h2>Online games</h2>
          {a.online.finished === 0 ? <p className="note flush">No finished online games yet.</p> : (
            <ul className="bar-list">{Object.entries(a.online.by_reason).sort((x, y) => y[1] - x[1]).map(([r, n]) => (
              <li key={r}><span>{REASON[r] ?? r}</span><span className="track"><i style={{ width: pct(n / a.online.finished) }} /></span><b className="mono">{n}</b></li>
            ))}</ul>
          )}
          <p className="note">{Object.entries(a.online.by_game).map(([g, n]) => `${GAME[g] ?? g}: ${n}`).join(" · ") || "–"}</p>
        </section>
      </div>
      <section className="card">
        <h2>How the engines fare at each level</h2>
        <p className="note flush">Every game against the AI, by opponent. The bar splits each level's games into your wins, draws and the AI's wins.</p>
        <div className="scroll"><table className="tbl dense static levels">
          <thead><tr><th>Game</th><th>Opponent</th><th>Games</th><th className="barcell">Result</th><th>Human won</th><th>Draw</th><th>AI won</th></tr></thead>
          <tbody>{a.levels.map((r) => (
            <tr key={r.game + r.label}><td>{GAME[r.game] ?? r.game}</td><td>{r.label}</td><td>{r.games}</td>
              <td className="barcell"><span className="rsplit" title={`Human ${r.human}, draw ${r.draw}, AI ${r.ai}`}>
                {r.human > 0 && <i className="h" style={{ flexGrow: r.human }} />}{r.draw > 0 && <i className="d" style={{ flexGrow: r.draw }} />}{r.ai > 0 && <i className="a" style={{ flexGrow: r.ai }} />}
              </span></td>
              <td>{pct(r.human / r.games)}</td><td>{pct(r.draw / r.games)}</td><td>{pct(r.ai / r.games)}</td></tr>
          ))}</tbody>
        </table></div>
        <p className="legend"><span><i className="k rh" />Human won </span><span><i className="k rd" />Draw </span><span><i className="k ra" />AI won</span></p>
      </section>
      <section className="card">
        <h2>AI features per day</h2>
        <div className="multiples">
          <DayBars title="Coach answers" rows={a.ai.per_day} keys={["coach"]} names={["Coach"]} cls={["s1"]} max={amax} />
          <DayBars title="Written reports" rows={a.ai.per_day} keys={["report"]} names={["Reports"]} cls={["s1"]} max={amax} />
          <DayBars title="Rookie trainings" rows={a.ai.per_day} keys={["rookie"]} names={["Rookie"]} cls={["s1"]} max={amax} />
        </div>
        <dl className="facts plain"><dt>Coach</dt><dd>{src(a.ai.coach)}</dd><dt>Reports</dt><dd>{src(a.ai.report)}</dd></dl>
        <TableView rows={a.ai.per_day} keys={["coach", "report", "rookie"]} names={["Coach", "Reports", "Rookie"]} />
      </section>
    </div>
  );
}

function Spark({ pts, up }: { pts: { value: number }[]; up: boolean | null }) {
  if (pts.length < 2) return <span className="note">one run</span>;
  const W = 90, H = 24, lo = Math.min(...pts.map((p) => p.value)), hi = Math.max(...pts.map((p) => p.value));
  const y = (v: number) => (hi === lo ? H / 2 : H - 3 - ((v - lo) / (hi - lo)) * (H - 6));
  const better = up === null ? null : up ? pts[pts.length - 1].value >= pts[0].value : pts[pts.length - 1].value <= pts[0].value;
  return <svg className="spark" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={better ? "improved" : "did not improve"}><path d={pts.map((p, i) => `${i ? "L" : "M"}${(i / (pts.length - 1)) * W} ${y(p.value)}`).join(" ")} /></svg>;
}

function Models({ a }: { a: AdminAnalytics }) {
  const q = a.qlearning_versions;
  return (
    <div className="stack">
      <section className="card">
        <h2>Training history</h2>
        <p className="note flush">Every recorded training run of every model. The trend line is the model's headline number across its runs.</p>
        <div className="scroll"><table className="tbl dense static training">
          <thead><tr><th>Model</th><th>Runs</th><th>Last trained</th><th>Headline number</th><th>Latest</th><th>Trend</th></tr></thead>
          <tbody>{a.training.map((t) => {
            const last = t.points[t.points.length - 1];
            return <tr key={t.model}><td>{t.label}</td><td>{t.runs}</td><td>{when(t.last)}</td><td className="metric">{t.metric ?? "–"}</td>
              <td>{last ? (t.higher_is_better ? pct(last.value) : last.value.toFixed(4)) : "–"}</td><td>{t.points.length ? <Spark pts={t.points} up={t.higher_is_better} /> : "–"}</td></tr>;
          })}</tbody>
        </table></div>
      </section>
      {q.length > 1 && (
        <section className="card">
          <h2>Tic-Tac-Toe Q-learning: learning over time</h2>
          <p className="note flush">Each version was trained for longer. With more episodes it wins more against a random player and stops losing to a perfect one.</p>
          <div className="chart-narrow"><Lines series={[{ name: "Wins vs random", cls: "a", pts: q.map((v, i) => [i, v.win_vs_random]) }, { name: "Losses vs perfect", cls: "b", pts: q.map((v, i) => [i, v.loss_vs_perfect]) }]}
            xs={q.map((v, i) => ({ v: i, label: `${v.episodes >= 1000 ? `${v.episodes / 1000}k` : v.episodes}` }))} yMin={0} yMax={1} /></div>
          <p className="note">Episodes of self-play per version.</p>
        </section>
      )}
    </div>
  );
}

function Health({ h, test, setTest, load }: { h: AdminHealth; test: LlmTest | "running" | null; setTest: (t: LlmTest | "running" | null) => void; load: () => void }) {
  const small = h.checks.filter((c) => !WIDE.has(c.name));
  const wide = h.checks.filter((c) => WIDE.has(c.name));
  return (
    <div className="stack">
      <div className="health-strip">
        <div className="hs-main"><Pill s={h.status} /><span className="note flush">Checked {when(h.checked_at)} in {h.ms} ms</span></div>
        {h.checks.map((c) => <div key={c.name} className={`hs-item status-${c.status}`}><i className="dot" aria-hidden="true" /><b>{c.name}</b><span>{WORD[c.status]}</span></div>)}
      </div>
      <div className="admin-grid">
        {small.map((c) => (
          <section key={c.name} className="card">
            <div className="between"><h2>{c.name}</h2><Pill s={c.status} /></div>
            <p className="why">{c.summary}</p>
            <Details c={c} />
          </section>
        ))}
      </div>
      {wide.map((c) => (
        <section key={c.name} className="card">
          <div className="between"><h2>{c.name}</h2><Pill s={c.status} /></div>
          <p className="why">{c.summary}</p>
          <Details c={c} />
          {c.name === "Language models" && (
            <div className="llm-test">
              <button className="btn" onClick={() => { setTest("running"); testLlm().then((r) => { setTest(r); load(); }).catch(() => setTest({ ok: false, error: "The request failed.", ms: 0 })); }} disabled={test === "running"}>
                {test === "running" ? "Testing…" : "Test now (uses 1 call)"}
              </button>
              {test && test !== "running" && (
                <p className={test.ok ? "note flush" : "err"}>{test.ok ? `${test.provider} · ${test.model} answered "${test.reply}" in ${test.ms} ms.` : `No answer: ${test.error}`}</p>
              )}
            </div>
          )}
        </section>
      ))}
    </div>
  );
}

export default function Admin() {
  const player = usePlayer();
  const [tab, setTab] = useState<Tab>("overview");
  const [h, setH] = useState<AdminHealth | null>(null);
  const [a, setA] = useState<AdminAnalytics | null>(null);
  const [state, setState] = useState<"loading" | "idle" | "error">("loading");
  const [test, setTest] = useState<LlmTest | "running" | null>(null);
  const load = () => {
    setState("loading");
    Promise.all([fetchAdminHealth(), fetchAdminAnalytics()]).then(([hh, aa]) => { setH(hh); setA(aa); setState("idle"); }).catch(() => setState("error"));
  };
  useEffect(() => { if (player?.is_admin) load(); }, [player?.is_admin]);

  if (player && !player.is_admin) return <><h1>Admin</h1><p className="sub">This page is for the site's admins. Sign in with an admin account to see it.</p></>;
  return (
    <>
      <div className="between"><h1>Admin</h1><button className="btn" onClick={load} disabled={state === "loading"}>{state === "loading" ? "Checking…" : "Check again"}</button></div>
      <p className="sub">Health of every part of Strategix, how it is used, and how its models have changed. The checks run when you open this page; none of them spends the language-model quota.</p>
      <div className="admin-tabs"><Seg label="Section" value={tab} options={TABS} onChange={setTab} /></div>
      {state === "error" && <p className="err" role="alert">Could not load the admin data. The API may be down.</p>}
      {(!h || !a) && state === "loading" && <div className="card skeleton" style={{ height: 220 }} aria-busy="true" />}
      {h && a && <div className="reveal" key={tab}>{tab === "overview" ? <Health h={h} test={test} setTest={setTest} load={load} /> : tab === "usage" ? <Usage a={a} /> : <Models a={a} />}</div>}
    </>
  );
}
