import { useEffect, useRef, useState, type CSSProperties } from "react";
import { fetchAgents, traceAgents, type AgentCatalogue, type AgentType, type GameKind, type TraceRow } from "../api";
import { buildGrid, C4Board, findFour } from "../components/C4Board";
import { placeName } from "../components/Coach";
import { Seg } from "../components/Seg";

const GAMES: { id: GameKind; label: string }[] = [{ id: "tictactoe", label: "Tic-Tac-Toe" }, { id: "connect4", label: "Connect Four" }];
const PEAS_ROWS: { key: "performance" | "environment" | "actuators" | "sensors"; letter: string; name: string }[] = [
  { key: "performance", letter: "P", name: "Performance measure" }, { key: "environment", letter: "E", name: "Environment" },
  { key: "actuators", letter: "A", name: "Actuators" }, { key: "sensors", letter: "S", name: "Sensors" },
];
const LINES = [[0, 1, 2], [3, 4, 5], [6, 7, 8], [0, 3, 6], [1, 4, 7], [2, 5, 8], [0, 4, 8], [2, 4, 6]];
const STEPS: { key: "percept" | "state" | "decide" | "act"; label: string }[] = [
  { key: "percept", label: "Perceives" }, { key: "state", label: "Keeps in mind" }, { key: "decide", label: "Decides by" }, { key: "act", label: "Acts by" },
];

function tttOver(moves: number[]) {
  const b = Array<number>(9).fill(0);
  moves.forEach((m, i) => { b[m] = i % 2 === 0 ? 1 : 2; });
  return { board: b, over: LINES.some(([a, c, d]) => b[a] && b[a] === b[c] && b[a] === b[d]) || moves.length === 9 };
}

function considered(row: TraceRow, game: GameKind) {
  const entries = Object.entries(row.scores).map(([m, v]) => [Number(m), v] as const).sort((a, b) => b[1] - a[1]).slice(0, 3);
  if (!entries.length) return "–";
  return entries.map(([m, v]) => `${placeName(game, m)} ${row.unit === "visits" ? v : v.toFixed(row.unit === "score" ? 0 : 2)}`).join(" · ");
}

function TypeCard({ t, i }: { t: AgentType; i: number }) {
  return (
    <section className="card reveal" style={{ "--i": i } as CSSProperties}>
      <h2>{t.type}</h2>
      <p className="note flush">{t.definition}</p>
      <p className="agents-in">In Strategix: <strong>{t.agents.join(", ")}</strong></p>
      <div className="pipe">
        {STEPS.map((s) => <div key={s.key}><span>{s.label}</span>{t[s.key]}</div>)}
      </div>
      {t.parts && (
        <div className="scroll">
          <table className="tbl">
            <thead><tr><th>Part</th><th>In this agent</th></tr></thead>
            <tbody>{t.parts.map((p) => <tr key={p.part}><td className="name">{p.part}</td><td className="prose">{p.here}<span className="mono code">{p.code}</span></td></tr>)}</tbody>
          </table>
        </div>
      )}
      <p className="note"><strong>Limit:</strong> {t.limit}</p>
      <p className="mono code">{t.code}</p>
    </section>
  );
}

function Trace() {
  const [game, setGame] = useState<GameKind>("tictactoe");
  const [moves, setMoves] = useState<number[]>([]);
  const [rows, setRows] = useState<TraceRow[] | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const gen = useRef(0);

  const ttt = tttOver(moves);
  const grid = buildGrid(game === "connect4" ? moves : []);
  const over = game === "tictactoe" ? ttt.over : !!findFour(grid) || moves.length === 42;

  useEffect(() => {
    const id = ++gen.current;
    if (over) { setRows(null); setLoading(false); return; }
    setLoading(true); setError("");
    const t = setTimeout(() => {
      traceAgents(game, moves)
        .then((r) => { if (id === gen.current) setRows(r.agents); })
        .catch(() => { if (id === gen.current) setError("The engine did not respond. Change the position to try again."); })
        .finally(() => { if (id === gen.current) setLoading(false); });
    }, 250);
    return () => clearTimeout(t);
  }, [game, moves, over]);

  const play = (m: number) => { if (!over) setMoves((ms) => [...ms, m]); };
  const toMove = moves.length % 2 === 0 ? (game === "tictactoe" ? "X" : "the first player") : (game === "tictactoe" ? "O" : "the second player");

  return (
    <section className="card">
      <div className="toolbar">
        <h2>One position, every agent</h2>
        <Seg label="Game" value={game} options={GAMES} onChange={(g) => { setGame(g); setMoves([]); setRows(null); }} />
      </div>
      <p className="note flush">Set up a position by playing moves for both sides. Every agent then chooses a move for {toMove}, and you can see what each one looked at.</p>
      <div className="trace">
        <div>
          {game === "tictactoe" ? (
            <div className="pick3" role="grid" aria-label="Position editor">
              {ttt.board.map((v, i) => (
                <button key={i} className={v === 1 ? "x" : v === 2 ? "o" : ""} disabled={!!v || over} onClick={() => play(i)}
                  aria-label={`${placeName("tictactoe", i)}, ${v === 0 ? "empty" : v === 1 ? "X" : "O"}`}>{v === 1 ? "X" : v === 2 ? "O" : ""}</button>
              ))}
            </div>
          ) : (
            <div className="c4-edit"><C4Board grid={grid} mine={1} onColumn={play} disabled={over} /></div>
          )}
          <div className="row">
            <button className="btn" onClick={() => setMoves((m) => m.slice(0, -1))} disabled={!moves.length}>Undo</button>
            <button className="btn" onClick={() => setMoves([])} disabled={!moves.length}>Clear</button>
          </div>
        </div>
        <div className="trace-out">
          {over ? <p className="note flush">The game is over in this position. Undo a move to compare the agents.</p>
            : error ? <p className="err" role="alert">{error}</p>
            : !rows ? <div className="skeleton" style={{ height: 220 }} />
            : (
              <div className={`scroll ${loading ? "dim" : ""}`}>
                <table className="tbl trace-tbl">
                  <thead><tr><th>Agent</th><th>Plays</th><th>Why</th><th>Top options considered</th><th>Work</th></tr></thead>
                  <tbody>{rows.map((r) => (
                    <tr key={r.agent}>
                      <td className="name">{r.agent}<span className="sub-type">{r.type}</span></td>
                      <td>{placeName(game, r.move)}</td>
                      <td className="prose">{r.why}</td>
                      <td>{considered(r, game)}{r.unit && <span className="sub-type">{r.unit}</span>}</td>
                      <td>{r.work}<span className="sub-type">{r.ms < 1 ? "<1" : Math.round(r.ms)} ms</span></td>
                    </tr>
                  ))}</tbody>
                </table>
              </div>
            )}
        </div>
      </div>
    </section>
  );
}

export default function Agents() {
  const [cat, setCat] = useState<AgentCatalogue | null>(null);
  const [failed, setFailed] = useState(false);
  const [game, setGame] = useState<GameKind>("tictactoe");
  useEffect(() => { fetchAgents().then(setCat).catch(() => setFailed(true)); }, []);

  return (
    <>
      <h1>Agents</h1>
      <p className="sub">The AI in Strategix described as agents, in the terms of Russell and Norvig, chapter 2: what each one perceives, what it keeps in mind, how it decides and how it acts.</p>
      {failed ? <p className="err" role="alert">Could not load the agent descriptions. Check your connection, then reload.</p>
        : !cat ? <div className="skeleton" style={{ height: 300 }} />
        : (
          <div className="stack">
            <section className="card reveal">
              <div className="toolbar">
                <h2>Task environment</h2>
                <Seg label="Game" value={game} options={GAMES} onChange={setGame} />
              </div>
              <div className="split">
                <div className="scroll">
                  <table className="tbl">
                    <caption className="cap">PEAS description</caption>
                    <tbody>{PEAS_ROWS.map((r) => (
                      <tr key={r.key}><td className="name"><span className="peas">{r.letter}</span>{r.name}</td><td className="prose">{cat.peas[game][r.key]}</td></tr>
                    ))}</tbody>
                  </table>
                </div>
                <div className="scroll">
                  <table className="tbl">
                    <caption className="cap">Properties (the same for both games)</caption>
                    <tbody>{cat.properties.map((p) => (
                      <tr key={p.property}><td className="name">{p.property}</td><td className="prose"><strong>{p.value}.</strong> {p.why}</td></tr>
                    ))}</tbody>
                  </table>
                </div>
              </div>
              <p className="note">{cat.player_note}</p>
            </section>

            <Trace />

            <div className="mlgrid">
              {cat.types.map((t, i) => <TypeCard key={t.id} t={t} i={i} />)}
            </div>
          </div>
        )}
    </>
  );
}
