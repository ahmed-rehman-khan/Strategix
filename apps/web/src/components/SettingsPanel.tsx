import { useEffect } from "react";
import { useSettings } from "../settings";
import { Seg } from "./Seg";

function Toggle(p: { label: string; hint?: string; on: boolean; onChange: (v: boolean) => void }) {
  return (
    <label className="toggle">
      <span><b>{p.label}</b>{p.hint && <small>{p.hint}</small>}</span>
      <input type="checkbox" role="switch" checked={p.on} onChange={(e) => p.onChange(e.target.checked)} />
    </label>
  );
}

export default function SettingsPanel({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { s, set } = useSettings();
  useEffect(() => {
    if (!open) return;
    const on = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", on);
    return () => window.removeEventListener("keydown", on);
  }, [open, onClose]);
  if (!open) return null;

  return (
    <div className="scrim end" onClick={onClose}>
      <aside className="drawer" role="dialog" aria-modal="true" aria-labelledby="set-h" onClick={(e) => e.stopPropagation()}>
        <header><h2 id="set-h">Settings</h2><button className="btn" onClick={onClose}>Close</button></header>
        <h3>Appearance</h3>
        <Seg label="Theme" value={s.theme} onChange={(v) => set("theme", v)} options={[{ id: "dark", label: "Dark" }, { id: "light", label: "Light" }]} />
        <h3>Text size</h3>
        <Seg label="Text size" value={s.text} onChange={(v) => set("text", v)} options={[{ id: "s", label: "Small" }, { id: "m", label: "Default" }, { id: "l", label: "Large" }]} />
        <h3>Comfort</h3>
        <Toggle label="Reduce motion" hint="Turns off piece and drawing animations" on={s.motion === "reduced"} onChange={(v) => set("motion", v ? "reduced" : "full")} />
        <Toggle label="High contrast" hint="Stronger text and border contrast" on={s.contrast} onChange={(v) => set("contrast", v)} />
        <h3>Gameplay</h3>
        <Toggle label="Show AI explanation" hint="Why the AI chose each move" on={s.aiPanel} onChange={(v) => set("aiPanel", v)} />
        <Toggle label="Move sounds" hint="A soft click for each move, a deeper one for captures" on={s.sound} onChange={(v) => set("sound", v)} />
        <Toggle label="Presenter mode" hint="Adds an Inspector page: AI decision log and training results" on={s.presenter} onChange={(v) => set("presenter", v)} />
      </aside>
    </div>
  );
}
