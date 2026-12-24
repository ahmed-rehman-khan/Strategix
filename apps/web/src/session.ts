import { useSyncExternalStore } from "react";

export interface Player { id: string; display_name: string; email: string | null; is_guest: boolean; is_admin?: boolean }

const KEY = "auth.token";
let token: string | null = null;
try { token = localStorage.getItem(KEY); } catch { /* storage unavailable */ }
let player: Player | null = null;
const listeners = new Set<() => void>();
const emit = () => listeners.forEach((l) => l());

export const getToken = () => token;
export function setPlayer(p: Player) { player = p; emit(); }
export function setSession(t: string, p: Player) {
  token = t;
  try { localStorage.setItem(KEY, t); } catch { /* storage unavailable */ }
  setPlayer(p);
}
export function clearSession() {
  token = null; player = null;
  try { localStorage.removeItem(KEY); } catch { /* storage unavailable */ }
  emit();
}
export const usePlayer = () =>
  useSyncExternalStore((cb) => { listeners.add(cb); return () => { listeners.delete(cb); }; }, () => player);
