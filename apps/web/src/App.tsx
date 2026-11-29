import { useEffect, useState } from "react";
import Home from "./pages/Home";
import TicTacToe from "./pages/TicTacToe";
import SettingsPanel from "./components/SettingsPanel";
import { useApiStatus } from "./useApiStatus";

function useRoute() {
  const get = () => window.location.hash.replace(/^#/, "") || "/";
  const [route, setRoute] = useState(get);
  useEffect(() => {
    const on = () => setRoute(get());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return route;
}

const SOON = ["Arena", "Algorithm Lab", "Profile"];

export default function App() {
  const route = useRoute();
  const status = useApiStatus();
  const [settingsOpen, setSettingsOpen] = useState(false);

  return (
    <div className="app">
      <aside className="side">
        <a className="brand" href="#/">
          <svg viewBox="0 0 28 28" width="30" height="30" aria-hidden="true">
            <rect width="28" height="28" rx="8" fill="var(--panel-2)" stroke="var(--line)" />
            <path d="M14 7 8.5 15M14 7l5.5 8M8.5 15 6.5 21M8.5 15l2 6M19.5 15l-2 6M19.5 15l2 6" stroke="var(--ai)" strokeWidth="1.6" strokeLinecap="round" fill="none" />
            <circle cx="14" cy="7" r="2.6" fill="var(--human)" />
          </svg>
          Strategix
        </a>
        <nav className="nav" aria-label="Main">
          <a href="#/" aria-current={route === "/" || route === "/tictactoe" ? "page" : undefined}>Play</a>
          {SOON.map((s) => (<span key={s} className="soon" aria-disabled="true">{s}<small>Soon</small></span>))}
        </nav>
        <div className="side-foot">
          <span className={`engine ${status.state}`} role="status">
            <i className="dot" />
            {status.state === "checking" && "Connecting…"}
            {status.state === "online" && `Engine online · ${status.latencyMs} ms`}
            {status.state === "offline" && "Engine offline"}
          </span>
          <button className="btn" onClick={() => setSettingsOpen(true)}>Settings</button>
        </div>
      </aside>
      <main className="page">{route === "/tictactoe" ? <TicTacToe /> : <Home />}</main>
      <SettingsPanel open={settingsOpen} onClose={() => setSettingsOpen(false)} />
    </div>
  );
}
