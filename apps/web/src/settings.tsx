import { createContext, useContext, useEffect, useState, type ReactNode } from "react";

export interface Settings {
  theme: "dark" | "light";
  text: "s" | "m" | "l";
  motion: "full" | "reduced";
  contrast: boolean;
  aiPanel: boolean;
  presenter: boolean;
  sound: boolean;
}

const KEY = "settings.v1";
const SIZES = { s: "15px", m: "16px", l: "18px" };

const defaults = (): Settings => ({
  theme: "dark", text: "m", contrast: false, aiPanel: true, presenter: false, sound: false,
  motion: window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ? "reduced" : "full",
});

function load(): Settings {
  try {
    return { ...defaults(), ...JSON.parse(localStorage.getItem(KEY) ?? "{}") };
  } catch {
    return defaults();
  }
}

type Ctx = { s: Settings; set: <K extends keyof Settings>(key: K, value: Settings[K]) => void };
const SettingsContext = createContext<Ctx | null>(null);

export function SettingsProvider({ children }: { children: ReactNode }) {
  const [s, setS] = useState<Settings>(load);
  useEffect(() => {
    const d = document.documentElement;
    d.dataset.theme = s.theme;
    d.dataset.motion = s.motion;
    d.dataset.contrast = String(s.contrast);
    d.style.fontSize = SIZES[s.text];
    try { localStorage.setItem(KEY, JSON.stringify(s)); } catch { /* storage unavailable */ }
  }, [s]);
  const set: Ctx["set"] = (key, value) => setS((prev) => ({ ...prev, [key]: value }));
  return <SettingsContext.Provider value={{ s, set }}>{children}</SettingsContext.Provider>;
}

export function useSettings(): Ctx {
  const ctx = useContext(SettingsContext);
  if (!ctx) throw new Error("useSettings must be used inside SettingsProvider");
  return ctx;
}
