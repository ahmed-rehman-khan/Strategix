import { useState } from "react";
import { login, register } from "../api";
import { Seg } from "./Seg";

export default function AuthDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [mode, setMode] = useState<"register" | "login">("register");
  const [username, setUsername] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  if (!open) return null;

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true); setError("");
    try {
      await (mode === "register" ? register(username, email, password) : login(email, password));
      setPassword(""); onClose();
    } catch (err) {
      const msg = err instanceof Error ? err.message : "";
      setError(msg && !msg.startsWith("HTTP") ? msg : msg.includes("422") ? "Check your details: a username of 3 to 20 letters, numbers or underscores, a valid email, and a password of at least 8 characters." : "Something went wrong. Try again.");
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
        {mode === "register" && (
          <label className="field">Username<input className="input" value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" pattern="[A-Za-z0-9_]{3,20}" title="3 to 20 letters, numbers or underscores" required /></label>
        )}
        <label className="field">{mode === "register" ? "Email" : "Email or username"}<input className="input" type={mode === "register" ? "email" : "text"} value={email} onChange={(e) => setEmail(e.target.value)} autoComplete={mode === "register" ? "email" : "username"} required /></label>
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
