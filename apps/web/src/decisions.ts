import { useSyncExternalStore } from "react";
import type { MoveResult } from "./api";

export interface Decision { id: number; agent: string; board: number[]; aiMark: number; result: MoveResult }

let items: Decision[] = [];
let counter = 0;
const listeners = new Set<() => void>();
const emit = () => listeners.forEach((l) => l());

export function addDecision(d: Omit<Decision, "id">) {
  items = [{ ...d, id: ++counter }, ...items].slice(0, 50);
  emit();
}
export function clearDecisions() {
  items = [];
  emit();
}
export const useDecisions = () =>
  useSyncExternalStore((cb) => { listeners.add(cb); return () => { listeners.delete(cb); }; }, () => items);
