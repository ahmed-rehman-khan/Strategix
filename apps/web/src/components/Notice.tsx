import { useCallback, useEffect, useRef, useState } from "react";

/** A short message that fades in and out, for things like "Wait for the engine's move". */
export function useNotice(ms = 2200) {
  const [text, setText] = useState<string | null>(null);
  const [n, setN] = useState(0);
  const timer = useRef<number | undefined>(undefined);
  const show = useCallback((t: string) => {
    setText(t);
    setN((x) => x + 1);
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setText(null), ms);
  }, [ms]);
  useEffect(() => () => window.clearTimeout(timer.current), []);
  const node = <p className={`notice ${text ? "on" : ""}`} role="status" aria-live="polite" key={n}>{text ?? ""}</p>;
  return { node, show };
}
