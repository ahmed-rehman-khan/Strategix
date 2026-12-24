import { useEffect, useState, type CSSProperties } from "react";
import { fetchAdminHealth, testLlm, type AdminHealth, type HealthCheck, type LlmTest } from "../api";
import { usePlayer } from "../session";

const WORD = { ok: "Up", warn: "Needs attention", down: "Down", off: "Not set" };
const GAME = { tictactoe: "Tic-Tac-Toe", connect4: "Connect Four" } as Record<string, string>;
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

export default function Admin() {
  const player = usePlayer();
  const [h, setH] = useState<AdminHealth | null>(null);
  const [state, setState] = useState<"loading" | "idle" | "error">("loading");
  const [test, setTest] = useState<LlmTest | "running" | null>(null);
  const load = () => { setState("loading"); fetchAdminHealth().then((r) => { setH(r); setState("idle"); }).catch(() => setState("error")); };
  useEffect(() => { if (player?.is_admin) load(); }, [player?.is_admin]);

  if (player && !player.is_admin) return <><h1>Admin</h1><p className="sub">This page is for the site's admins. Sign in with an admin account to see it.</p></>;
  return (
    <>
      <div className="between"><h1>Admin</h1><button className="btn" onClick={load} disabled={state === "loading"}>{state === "loading" ? "Checking…" : "Check again"}</button></div>
      <p className="sub">Is every part of Strategix up and answering correctly? The checks run when you open this page; none of them spends the language-model quota.</p>
      <div className="stack">
        {state === "error" && <p className="err" role="alert">Could not load the health checks. The API may be down.</p>}
        {!h && state === "loading" && <div className="card skeleton" style={{ height: 220 }} aria-busy="true" />}
        {h && (
          <>
            <section className="card reveal health-top">
              <div><h2>Overall</h2><p className="note flush">Checked {when(h.checked_at)} in {h.ms} ms</p></div>
              <Pill s={h.status} />
            </section>
            {h.checks.map((c, i) => (
              <section key={c.name} className="card reveal" style={{ "--i": i + 1 } as CSSProperties}>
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
          </>
        )}
      </div>
    </>
  );
}
