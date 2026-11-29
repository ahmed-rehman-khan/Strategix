import { useEffect, useState } from "react";
import Home from "./pages/Home";
import TicTacToe from "./pages/TicTacToe";
import { useApiStatus } from "./useApiStatus";
import { useTheme } from "./theme";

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
  const [theme, toggleTheme] = useTheme();

  return (
    <div className="app">
      <aside className="side">
        <a className="brand" href="#/">
          <svg viewBox="0 0 24 24" width="26" height="26" aria-hidden="true">
            <g stroke="var(--ai)" strokeWidth="1.8" strokeLinecap="round" fill="none">
              <path d="M12 5 6 13M12 5l6 8M6 13l-3 6M6 13l3 6M18 13l-3 6M18 13l3 6" />
            </g>
            <circle cx="12" cy="5" r="2.6" fill="var(--human)" />
          </svg>
          Strategix
        </a>
        <nav className="nav" aria-label="Main">
          <a href="#/" aria-current={route === "/" || route === "/tictactoe" ? "page" : undefined}>Play</a>
          {SOON.map((s) => (
            <span key={s} className="soon" aria-disabled="true">{s}<small>Soon</small></span>
          ))}
        </nav>
        <div className="side-foot">
          <span className={`engine ${status.state}`} role="status">
            <i className="dot" />
            {status.state === "checking" && "Connecting…"}
            {status.state === "online" && `Engine online · ${status.latencyMs} ms`}
            {status.state === "offline" && "Engine offline"}
          </span>
          <button className="btn" onClick={toggleTheme} aria-label={`Switch to ${theme === "light" ? "dark" : "light"} theme`}>
            {theme === "light" ? "Dark theme" : "Light theme"}
          </button>
        </div>
      </aside>
      <main className="page">{route === "/tictactoe" ? <TicTacToe /> : <Home />}</main>
    </div>
  );
}
