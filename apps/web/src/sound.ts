/** Short move sounds made with the Web Audio API (no sound files). Off unless switched on in Settings. */
let ctx: AudioContext | null = null;

export function playSound(kind: "move" | "capture" | "end") {
  try {
    ctx ??= new AudioContext();
    const o = ctx.createOscillator(), g = ctx.createGain(), t = ctx.currentTime;
    const [freq, len] = kind === "capture" ? [180, 0.12] : kind === "end" ? [440, 0.35] : [320, 0.07];
    o.type = kind === "end" ? "sine" : "triangle";
    o.frequency.setValueAtTime(freq, t);
    g.gain.setValueAtTime(0.0001, t);
    g.gain.exponentialRampToValueAtTime(0.18, t + 0.01);
    g.gain.exponentialRampToValueAtTime(0.0001, t + len);
    o.connect(g).connect(ctx.destination);
    o.start(t);
    o.stop(t + len + 0.02);
  } catch { /* audio unavailable */ }
}
