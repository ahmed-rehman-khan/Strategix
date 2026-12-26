import { useCallback, useEffect, useRef, useState } from "react";
import { actInRoom, fetchRoom, roomSocketUrl, type Room } from "./api";
import { getToken } from "./session";

/** open: live socket. backup: the socket could not be opened, so the page polls the server instead. */
export type Link = "connecting" | "open" | "retrying" | "backup" | "closed";
type Out = { type: "move"; move: number } | { type: "resign" } | { type: "rematch" };

const PING_MS = 25_000;
const MAX_WAIT_MS = 10_000;
const FAILS_BEFORE_BACKUP = 2; // socket attempts that never got a reply before switching to polling
const POLL_MS = 1200;
const FORCE_BACKUP = (() => { try { return localStorage.getItem("online.transport") === "poll"; } catch { return false; } })(); // for testing

export const usable = (l: Link) => l === "open" || l === "backup";

/** Keeps the page in step with a room. It uses a socket and reconnects with growing pauses when it drops. If the
 *  socket never gets through (some browser extensions and networks block WebSockets), it falls back to asking the
 *  server for the room every 1.2 s and sending moves as ordinary requests. The server sends the whole room state
 *  every time, so neither path needs catching up. */
export function useRoomSocket(code: string, enabled: boolean) {
  const [room, setRoom] = useState<Room | null>(null);
  const [link, setLink] = useState<Link>("connecting");
  const [error, setError] = useState<string | null>(null);
  const [fatal, setFatal] = useState<string | null>(null);
  const ws = useRef<WebSocket | null>(null);
  const backup = useRef(false);

  useEffect(() => {
    if (!enabled) return;
    let stopped = false;
    let tries = 0;
    let fails = 0;
    let retry: number | undefined;
    let ping: number | undefined;
    let poll: number | undefined;

    const startBackup = () => {
      backup.current = true;
      setLink("backup");
      const tick = () => {
        fetchRoom(code, true)
          .then((r) => { if (!stopped) { setRoom(r); setLink("backup"); } })
          .catch((e: Error) => { if (!stopped) { if (/No game/.test(e.message)) { stopped = true; setFatal(e.message); } else setLink("retrying"); } })
          .finally(() => { if (!stopped) poll = window.setTimeout(tick, POLL_MS); });
      };
      tick();
    };

    const open = () => {
      setLink(tries === 0 ? "connecting" : "retrying");
      const s = new WebSocket(roomSocketUrl(code));
      let heard = false;
      ws.current = s;
      s.onopen = () => {
        s.send(JSON.stringify({ type: "hello", token: getToken() }));
        ping = window.setInterval(() => s.readyState === WebSocket.OPEN && s.send(JSON.stringify({ type: "ping" })), PING_MS);
      };
      s.onmessage = (e) => {
        heard = true;
        const msg = JSON.parse(String(e.data)) as { type: string; room?: Room; message?: string; fatal?: boolean };
        if (msg.type === "state" && msg.room) { tries = 0; fails = 0; setLink("open"); setRoom(msg.room); setError(null); }
        else if (msg.type === "error") { if (msg.fatal) { stopped = true; setFatal(msg.message ?? "Could not open the game."); } else setError(msg.message ?? null); }
      };
      s.onclose = () => {
        window.clearInterval(ping);
        if (ws.current === s) ws.current = null;
        if (stopped) { setLink("closed"); return; }
        if (!heard && ++fails >= FAILS_BEFORE_BACKUP) { startBackup(); return; }
        setLink("retrying");
        retry = window.setTimeout(open, Math.min(MAX_WAIT_MS, 1000 * 2 ** tries++));
      };
    };
    if (FORCE_BACKUP) startBackup(); else open();
    // Phones suspend background tabs; reconnect at once when the page is shown again.
    const wake = () => { if (document.visibilityState === "visible" && !ws.current && !stopped && !backup.current) { window.clearTimeout(retry); tries = 0; open(); } };
    document.addEventListener("visibilitychange", wake);
    return () => {
      stopped = true;
      backup.current = false;
      window.clearTimeout(retry);
      window.clearTimeout(poll);
      window.clearInterval(ping);
      document.removeEventListener("visibilitychange", wake);
      ws.current?.close();
    };
  }, [code, enabled]);

  const send = useCallback((m: Out) => {
    setError(null);
    if (backup.current) {
      actInRoom(code, m).then(setRoom).catch((e: Error) => setError(e.message));
      return true;
    }
    if (ws.current?.readyState === WebSocket.OPEN) { ws.current.send(JSON.stringify(m)); return true; }
    setError("Not connected. Reconnecting…");
    return false;
  }, [code]);

  return { room, link, error, fatal, send, setRoom };
}
