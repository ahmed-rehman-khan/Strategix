import { useCallback, useEffect, useRef, useState } from "react";
import { roomSocketUrl, type Room } from "./api";
import { getToken } from "./session";

export type Link = "connecting" | "open" | "retrying" | "closed";
type Out = { type: "move"; move: number } | { type: "resign" } | { type: "rematch" };

const PING_MS = 25_000;
const MAX_WAIT_MS = 10_000;

/** Keeps one socket open to a room and reconnects with growing pauses (1, 2, 4, 8, 10 s) when it drops.
 *  The server sends the whole room state on every change, so a reconnect needs no catching up. */
export function useRoomSocket(code: string, enabled: boolean) {
  const [room, setRoom] = useState<Room | null>(null);
  const [link, setLink] = useState<Link>("connecting");
  const [error, setError] = useState<string | null>(null);
  const [fatal, setFatal] = useState<string | null>(null);
  const ws = useRef<WebSocket | null>(null);

  useEffect(() => {
    if (!enabled) return;
    let stopped = false;
    let tries = 0;
    let retry: number | undefined;
    let ping: number | undefined;

    const open = () => {
      setLink(tries === 0 ? "connecting" : "retrying");
      const s = new WebSocket(roomSocketUrl(code));
      ws.current = s;
      s.onopen = () => {
        s.send(JSON.stringify({ type: "hello", token: getToken() }));
        ping = window.setInterval(() => s.readyState === WebSocket.OPEN && s.send(JSON.stringify({ type: "ping" })), PING_MS);
      };
      s.onmessage = (e) => {
        const msg = JSON.parse(String(e.data)) as { type: string; room?: Room; message?: string; fatal?: boolean };
        if (msg.type === "state" && msg.room) { tries = 0; setLink("open"); setRoom(msg.room); setError(null); }
        else if (msg.type === "error") { if (msg.fatal) { stopped = true; setFatal(msg.message ?? "Could not open the game."); } else setError(msg.message ?? null); }
      };
      s.onclose = () => {
        window.clearInterval(ping);
        if (ws.current === s) ws.current = null;
        if (stopped) { setLink("closed"); return; }
        setLink("retrying");
        retry = window.setTimeout(open, Math.min(MAX_WAIT_MS, 1000 * 2 ** tries++));
      };
    };
    open();
    // Phones suspend background tabs; reconnect at once when the page is shown again.
    const wake = () => { if (document.visibilityState === "visible" && !ws.current && !stopped) { window.clearTimeout(retry); tries = 0; open(); } };
    document.addEventListener("visibilitychange", wake);
    return () => {
      stopped = true;
      window.clearTimeout(retry);
      window.clearInterval(ping);
      document.removeEventListener("visibilitychange", wake);
      ws.current?.close();
    };
  }, [code, enabled]);

  const send = useCallback((m: Out) => {
    if (ws.current?.readyState === WebSocket.OPEN) { setError(null); ws.current.send(JSON.stringify(m)); return true; }
    setError("Not connected. Reconnecting…");
    return false;
  }, []);

  return { room, link, error, fatal, send, setRoom };
}
