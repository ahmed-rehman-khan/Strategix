import { useEffect, useState } from "react";
import { useSettings } from "../settings";

/** Eases a number from 0 up to `target`; jumps straight to it when motion is reduced. */
export function useCountUp(target: number, ms = 800) {
  const { s } = useSettings();
  const [value, setValue] = useState(s.motion === "reduced" ? target : 0);
  useEffect(() => {
    if (s.motion === "reduced") { setValue(target); return; }
    let raf = 0;
    const t0 = performance.now();
    const tick = (t: number) => {
      const k = Math.min(1, (t - t0) / ms);
      setValue(target * (1 - (1 - k) ** 3));
      if (k < 1) raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [target, ms, s.motion]);
  return value;
}
