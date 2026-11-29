import { useState } from "react";
import { login, register } from "../api";
import { Seg } from "./Seg";

export default function AuthDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [mode, setMode] = useState<"register" | "login">("register");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  if (!open) return null;

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true); setError("");
    try {
      await (mode === "register" ? register : login)(email, password);
      setPassword(""); onClose();
    } catch (err) {
      const code = err instanceof Error ? err.message : "";
      setError(code.includes("409") ? "That email is already registered." : code.includes("401") ? "Wrong email or password." : code.includes("422") ? "Use a valid email and a password of at least 8 characters." : "Something went wrong. Try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="scrim" onClick={onClose}>
      <form className="dialog" role="dialog" aria-modal="true" aria-labelledby="auth-h" onClick={(e) => e.stopPropagation()} onSubmit={submit}>
        <h2 id="auth-h">{mode === "register" ? "Save your progress" : "Welcome back"}</h2>
        <Seg label="Mode" value={mode} onChange={setMode} options={[{ id: "register", label: "Create account" }, { id: "login", label: "Sign in" }]} />
        <p className="note">{mode === "register" ? "Your guest games move into the new account." : "Signing in switches accounts. Games you played as a guest stay with the guest profile."}</p>
        <label className="field">Email<input className="input" type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" required /></label>
        <label className="field">Password<input className="input" type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete={mode === "register" ? "new-password" : "current-password"} minLength={8} required /></label>
        {error && <p className="err" role="alert">{error}</p>}
        <div className="row">
          <button className="btn primary" type="submit" disabled={busy}>{mode === "register" ? "Create account" : "Sign in"}</button>
          <button className="btn" type="button" onClick={onClose}>Cancel</button>
        </div>
      </form>
    </div>
  );
}
