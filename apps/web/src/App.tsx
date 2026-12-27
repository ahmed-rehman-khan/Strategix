import { useEffect, useRef, useState } from "react";
import History from "./pages/History";
import AuthDialog from "./components/AuthDialog";
import { logout, startSession } from "./api";
import { usePlayer } from "./session";
import Home from "./pages/Home";
import TicTacToe from "./pages/TicTacToe";
import ConnectFour from "./pages/ConnectFour";
import Lab from "./pages/Lab";
import MlLab from "./pages/MlLab";
import Arena from "./pages/Arena";
import Inspector from "./pages/Inspector";
import Profile from "./pages/Profile";
import Agents from "./pages/Agents";
import Admin from "./pages/Admin";
import Online from "./pages/Online";
import Chess from "./pages/Chess";
import Rookie from "./pages/Rookie";
import { useSettings } from "./settings";
import SettingsPanel from "./components/SettingsPanel";
import { Icon, type IconName } from "./components/Icon";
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

function Brand() {
  return (
    <a className="brand" href="#/">
          <svg viewBox="0 0 28 28" width="32" height="32" aria-hidden="true">
            <rect width="28" height="28" rx="8" fill="var(--panel-2)" stroke="var(--line-strong)" />
            <path d="M14 7 8.5 15M14 7l5.5 8M8.5 15 6.5 21M8.5 15l2 6M19.5 15l-2 6M19.5 15l2 6" stroke="var(--ai)" strokeWidth="1.6" strokeLinecap="round" fill="none" />
            <circle cx="14" cy="7" r="2.6" fill="var(--human)" />
          </svg>
          Strategix
        </a>
  );
}

const SOON: { label: string; icon: IconName }[] = [];

export default function App() {
  const route = useRoute();
  const status = useApiStatus();
  const [settingsOpen, setSettingsOpen] = useState(false);
  const { s: settings } = useSettings();
  const player = usePlayer();
  const [authOpen, setAuthOpen] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const footRef = useRef<HTMLDivElement>(null);
  const [navOpen, setNavOpen] = useState(false);
  useEffect(() => setNavOpen(false), [route]);
  useEffect(() => { if (settingsOpen || authOpen) setNavOpen(false); }, [settingsOpen, authOpen]);
  useEffect(() => {
    document.body.style.overflow = navOpen ? "hidden" : "";
    if (!navOpen) return;
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setNavOpen(false); };
    window.addEventListener("keydown", esc);
    return () => { window.removeEventListener("keydown", esc); document.body.style.overflow = ""; };
  }, [navOpen]);
  useEffect(() => {
    if (!menuOpen) return;
    const away = (e: MouseEvent) => { if (!footRef.current?.contains(e.target as Node)) setMenuOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setMenuOpen(false); };
    document.addEventListener("mousedown", away);
    window.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", away); window.removeEventListener("keydown", esc); };
  }, [menuOpen]);
  useEffect(() => { void startSession().catch(() => undefined); }, []);

  return (
    <div className="app">
      <header className="topbar">
        <button className="icon-btn" aria-label="Open menu" aria-expanded={navOpen} aria-controls="sidebar" onClick={() => setNavOpen(true)}>
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h16M4 12h16M4 17h16" /></svg>
        </button>
        <Brand />
      </header>
      {navOpen && <div className="nav-scrim" onClick={() => setNavOpen(false)} />}
      <aside id="sidebar" className={`side ${navOpen ? "open" : ""}`}>
        <div className="side-head">
          <Brand />
          <button className="icon-btn close" aria-label="Close menu" onClick={() => setNavOpen(false)}><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18" /></svg></button>
        </div>
        <nav className="nav" aria-label="Main" onClick={() => setNavOpen(false)}>
          <p className="grp">Play</p>
          <a className="item" href="#/" aria-current={["/", "/tictactoe", "/connect4", "/chess"].includes(route) ? "page" : undefined}>
            <Icon name="play" />Games
          </a>
          <a className="item" href="#/play" aria-current={route.startsWith("/play") ? "page" : undefined}><Icon name="users" />Play online</a>
          <a className="item" href="#/history" aria-current={route === "/history" ? "page" : undefined}><Icon name="clock" />History</a>
          <a className="item" href="#/profile" aria-current={route === "/profile" ? "page" : undefined}><Icon name="user" />Profile</a>
          {settings.presenter && (
            <>
              <p className="grp">Present</p>
              <a className="item" href="#/inspector" aria-current={route === "/inspector" ? "page" : undefined}><Icon name="pulse" />Inspector</a>
            </>
          )}
          <p className="grp">Explore</p>
          <a className="item" href="#/agents" aria-current={route === "/agents" ? "page" : undefined}><Icon name="agent" />Agents</a>
          <a className="item" href="#/arena" aria-current={route === "/arena" ? "page" : undefined}><Icon name="trophy" />Arena</a>
          <a className="item" href="#/lab" aria-current={route === "/lab" ? "page" : undefined}><Icon name="flask" />Algorithm Lab</a>
          <a className="item" href="#/ml" aria-current={route === "/ml" ? "page" : undefined}><Icon name="chip" />ML Lab</a>
          <a className="item" href="#/rookie" aria-current={route === "/rookie" ? "page" : undefined}><Icon name="learn" />Teach Rookie</a>
          {player?.is_admin && (
            <>
              <p className="grp">Admin</p>
              <a className="item" href="#/admin" aria-current={route === "/admin" ? "page" : undefined}><Icon name="pulse" />System health</a>
            </>
          )}
          {SOON.length > 0 && <p className="grp">Coming up</p>}
          {SOON.map((s) => (
            <span key={s.label} className="item off" aria-disabled="true">
              <Icon name={s.icon} />{s.label}<small>Soon</small>
            </span>
          ))}
        </nav>
        <div className="side-foot" ref={footRef}>
          {menuOpen && (
            <div className="menu" role="menu">
              {player && <p className="who-line">{player.email ?? "Guest profile on this device"}</p>}
              <button role="menuitem" onClick={() => { setMenuOpen(false); setSettingsOpen(true); }}><Icon name="sliders" />Settings</button>
              {player && (
                <button role="menuitem" onClick={() => { setMenuOpen(false); if (player.is_guest) setAuthOpen(true); else void logout(); }}>
                  <Icon name="user" />{player.is_guest ? "Create account or sign in" : "Sign out"}
                </button>
              )}
            </div>
          )}
          <div className={`status engine ${status.state}`} role="status">
            <i className="dot" />
            {status.state === "online" ? `Engine online · ${status.latencyMs} ms` : status.state === "offline" ? "Engine offline" : "Connecting…"}
          </div>
          <button className="profile" aria-haspopup="menu" aria-expanded={menuOpen} onClick={() => setMenuOpen((o) => !o)}>
            <span className="avatar" aria-hidden="true">{player ? player.display_name[0].toUpperCase() : "?"}</span>
            <span className="who"><b>{player?.display_name ?? "Starting…"}</b><small>{player ? (player.is_guest ? "Guest" : "Account") : ""}</small></span>
            <Icon name="chevron" />
          </button>
        </div>
      </aside>
      <main className="page">{route === "/tictactoe" ? <TicTacToe /> : route === "/connect4" ? <ConnectFour /> : route === "/chess" ? <Chess /> : route === "/lab" ? <Lab /> : route === "/ml" ? <MlLab /> : route === "/arena" ? <Arena /> : route === "/inspector" ? <Inspector /> : route === "/history" ? <History /> : route === "/profile" ? <Profile /> : route === "/agents" ? <Agents /> : route === "/admin" ? <Admin /> : route === "/rookie" ? <Rookie /> : route === "/play" || route.startsWith("/play/") ? <Online code={route.split("/")[2] || null} /> : <Home />}</main>
      <AuthDialog open={authOpen} onClose={() => setAuthOpen(false)} />
      <SettingsPanel open={settingsOpen} onClose={() => setSettingsOpen(false)} />
    </div>
  );
}
