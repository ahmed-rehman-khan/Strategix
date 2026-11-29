import { useApiStatus } from "./useApiStatus";

// A small search tree: the root is the position, leaves are candidate lines.
const EDGES: [number, number, number, number][] = [
  [160, 28, 60, 100], [160, 28, 160, 100], [160, 28, 260, 100],
  [60, 100, 30, 176], [60, 100, 90, 176], [160, 100, 130, 176],
  [160, 100, 190, 176], [260, 100, 230, 176], [260, 100, 290, 176],
];
const NODES: [number, number][] = [
  [160, 28], [60, 100], [160, 100], [260, 100],
  [30, 176], [90, 176], [130, 176], [190, 176], [230, 176], [290, 176],
];

export default function App() {
  const status = useApiStatus();
  const online = status.state === "online";

  return (
    <main className="shell">
      <svg className={`tree ${online ? "lit" : ""}`} viewBox="0 0 320 204" role="img"
           aria-label="Search tree that lights up when the engine is reachable">
        {EDGES.map(([x1, y1, x2, y2], i) => (
          <line key={i} x1={x1} y1={y1} x2={x2} y2={y2} />
        ))}
        {NODES.map(([cx, cy], i) => (
          <circle key={i} cx={cx} cy={cy} r={i === 0 ? 7 : 5}
                  style={{ transitionDelay: `${i * 90}ms` }} />
        ))}
      </svg>

      <h1>Strategix</h1>
      <p className="lede">Play Tic-Tac-Toe, Connect Four and Chess against engines that show their reasoning.</p>

      <p className={`status ${status.state}`} role="status">
        <span className="dot" />
        {status.state === "checking" && "Connecting to the engine…"}
        {status.state === "online" && `Engine online · v${status.version} · ${status.latencyMs} ms`}
        {status.state === "offline" && `Engine unreachable: ${status.reason}`}
      </p>
    </main>
  );
}
