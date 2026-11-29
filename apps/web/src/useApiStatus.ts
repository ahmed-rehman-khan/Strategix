import { useEffect, useState } from "react";

export type ApiStatus =
  | { state: "checking" }
  | { state: "online"; version: string; latencyMs: number }
  | { state: "offline"; reason: string };

const API_URL = (import.meta.env.VITE_API_URL as string | undefined)?.replace(/\/$/, "") ?? "";

export function useApiStatus(): ApiStatus {
  const [status, setStatus] = useState<ApiStatus>({ state: "checking" });

  useEffect(() => {
    const ctrl = new AbortController();
    const started = performance.now();
    if (!API_URL) {
      setStatus({ state: "offline", reason: "VITE_API_URL is not set." });
      return;
    }
    fetch(`${API_URL}/health`, { signal: ctrl.signal })
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
      .then((d: { version: string }) =>
        setStatus({ state: "online", version: d.version, latencyMs: Math.round(performance.now() - started) }),
      )
      .catch((e: Error) => {
        if (e.name !== "AbortError") setStatus({ state: "offline", reason: e.message });
      });
    return () => ctrl.abort();
  }, []);

  return status;
}
