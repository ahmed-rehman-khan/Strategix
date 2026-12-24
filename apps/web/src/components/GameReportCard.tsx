import { useState, type CSSProperties } from "react";
import { writeReport, type GameReport } from "../api";

/** The written post-game report: a language model retells the engine's review, checked against the review's facts. */
export function GameReportCard({ gameId, stored, index }: { gameId: string; stored?: GameReport; index: number }) {
  const [report, setReport] = useState<GameReport | null>(stored ?? null);
  const [state, setState] = useState<"idle" | "loading" | "error">("idle");
  const [open, setOpen] = useState(false);
  const write = () => {
    setState("loading");
    setReport(null);
    writeReport(gameId)
      .then((r) => { setReport(r); setState("idle"); })
      .catch(() => setState("error"));
  };
  return (
    <section className="card reveal" style={{ "--i": index } as CSSProperties} aria-live="polite">
      <h2>Coach's report</h2>
      {!report && state !== "loading" && (
        <>
          <p className="note flush">A short written summary of this game, by a language model from the engine's review below. It is checked against the review before it is shown.</p>
          <button className="btn report-go" onClick={write}>Write the report</button>
          {state === "error" && <p className="err" role="alert">Could not write the report. Try again in a moment.</p>}
        </>
      )}
      {state === "loading" && <div className="skeleton ai-wait" aria-label="Writing the report" />}
      {report && (
        <div className="reveal">
          {report.source === "template" && (
            <p className="note flush ai-off">AI report not shown: {report.problems.length ? "it failed the fact check, so here is the plain report" : report.note.replace(/^No AI report: /, "").replace(/\.$/, "").toLowerCase()}. <button className="link" onClick={write}>Try again</button></p>
          )}
          <div className="ai-say">
            <p>{report.text}</p>
            <p className="note flush">{report.source === "llm" ? `Written by ${report.model} from the facts below${report.attempts === 2 ? ", rewritten once after the fact check rejected its first draft" : ""}. Checked against the review: its numbers, moves and result must match, and it may say when something happened only by move number. The wording is the model's own.` : "Built directly from the facts below."}</p>
          </div>
          <button className="link coach-more" onClick={() => setOpen((o) => !o)} aria-expanded={open}>{open ? "Hide the facts" : "The facts it was given"}</button>
          {open && (
            <div className="reveal">
              <ul className="rules">{report.facts.map((f, i) => <li key={i}>{f}</li>)}</ul>
              {(report.rejected ?? []).map((p, i) => <p key={i} className="note">Draft {i + 1} rejected: {p.join("; ")}.</p>)}
              {!report.rejected && report.problems.length > 0 && <p className="note">Why the AI text was rejected: {report.problems.join("; ")}.</p>}
            </div>
          )}
        </div>
      )}
    </section>
  );
}
