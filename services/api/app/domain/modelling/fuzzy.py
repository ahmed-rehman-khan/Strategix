"""A Mamdani fuzzy controller that sets how hard the AI plays.

1. Fuzzify: the player's recent accuracy, results and error rate each belong partly to overlapping sets
   (for example accuracy 72 is 0.6 "medium" and 0.13 "high").
2. Rules: IF-THEN rules combine those memberships (AND = minimum). Each rule's strength clips its output set.
3. Aggregate the clipped output sets (maximum) and defuzzify with the centroid: the crisp "challenge" from 0 to 100.
4. The challenge is mapped onto the engine's real knobs: search depth and the chance of a deliberate slip.
"""
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

Shape = tuple[float, float, float, float]  # trapezoid a <= b <= c <= d (a triangle has b == c)


def membership(x: float, shape: Shape) -> float:
    a, b, c, d = shape
    if b <= x <= c:
        return 1.0
    if x <= a or x >= d:
        return 0.0
    return (x - a) / (b - a) if x < b else (d - x) / (d - c)


@dataclass(frozen=True)
class Variable:
    name: str
    label: str
    lo: float
    hi: float
    sets: dict[str, Shape]


INPUTS = (
    Variable("accuracy", "Recent accuracy", 0, 100,
             {"low": (0, 0, 45, 65), "medium": (45, 65, 75, 88), "high": (75, 88, 100, 100)}),
    Variable("results", "Recent results (win 1, draw 0.5, loss 0)", 0, 1,
             {"losing": (0, 0, 0.2, 0.45), "even": (0.2, 0.5, 0.5, 0.8), "winning": (0.55, 0.8, 1, 1)}),
    Variable("errors", "Mistakes and blunders per move", 0, 0.6,
             {"rare": (0, 0, 0.05, 0.15), "some": (0.05, 0.15, 0.2, 0.32), "frequent": (0.2, 0.32, 0.6, 0.6)}),
)
OUTPUT = Variable("challenge", "Challenge", 0, 100,
                  {"gentle": (0, 0, 10, 35), "moderate": (15, 40, 50, 65), "tough": (45, 62, 72, 88), "maximal": (72, 90, 100, 100)})

# (conditions as (input, set) pairs joined by AND, output set)
RULES: tuple[tuple[tuple[tuple[str, str], ...], str], ...] = (
    ((("accuracy", "high"), ("results", "winning")), "maximal"),
    ((("errors", "rare"), ("results", "winning")), "maximal"),
    ((("accuracy", "high"), ("results", "even")), "tough"),
    ((("accuracy", "medium"), ("results", "winning")), "tough"),
    ((("accuracy", "high"), ("results", "losing")), "moderate"),
    ((("accuracy", "medium"), ("results", "even")), "moderate"),
    ((("errors", "some"), ("results", "even")), "moderate"),
    ((("accuracy", "medium"), ("results", "losing")), "gentle"),
    ((("accuracy", "low"),), "gentle"),
    ((("errors", "frequent"),), "gentle"),
)
DEFAULT_CHALLENGE = 50.0


def rule_text(rule: tuple[tuple[tuple[str, str], ...], str]) -> str:
    conds, out = rule
    return "IF " + " AND ".join(f"{v} is {s}" for v, s in conds) + f" THEN challenge is {out}"


def infer(inputs: dict[str, float]) -> dict[str, Any]:
    """Run the controller and return the crisp output plus every intermediate step (for the explainer)."""
    fuzz = {v.name: {s: membership(min(max(inputs[v.name], v.lo), v.hi), shape) for s, shape in v.sets.items()} for v in INPUTS}
    fired = []
    for rule in RULES:
        conds, out = rule
        strength = min(fuzz[v][s] for v, s in conds)
        fired.append({"rule": rule_text(rule), "output": out, "strength": round(strength, 3)})
    clip = {s: max((r["strength"] for r in fired if r["output"] == s), default=0.0) for s in OUTPUT.sets}
    xs = list(range(101))
    agg = [max(min(clip[s], membership(x, shape)) for s, shape in OUTPUT.sets.items()) for x in xs]
    area = sum(agg)
    crisp = sum(x * m for x, m in zip(xs, agg)) / area if area > 0 else DEFAULT_CHALLENGE
    return {
        "inputs": inputs,
        "memberships": {k: {s: round(m, 3) for s, m in v.items()} for k, v in fuzz.items()},
        "rules": fired,
        "aggregate": [round(m, 3) for m in agg],
        "challenge": round(crisp, 1),
    }


def variables() -> list[dict[str, Any]]:
    """The set definitions, so the page can draw the membership functions."""
    return [{"name": v.name, "label": v.label, "lo": v.lo, "hi": v.hi, "sets": {s: list(sh) for s, sh in v.sets.items()}}
            for v in (*INPUTS, OUTPUT)]


def recent_inputs(games: Sequence[dict[str, float]]) -> dict[str, float]:
    """Average the per-game features of the most recent games (newest last) into the controller's inputs."""
    n = len(games)
    return {
        "accuracy": round(sum(g["accuracy"] for g in games) / n, 2),
        "results": round(sum(g["score"] for g in games) / n, 3),
        "errors": round(sum(g["error_rate"] for g in games) / n, 3),
    }


def engine_settings(game: str, challenge: float) -> dict[str, Any]:
    """Map the challenge (0..100) onto search depth and deliberate-slip probability.
    Depth None means search to the end of the game (Tic-Tac-Toe only)."""
    c = min(max(challenge, 0.0), 100.0)
    slack = (1 - c / 100) ** 1.3
    if game == "tictactoe":
        depth: int | None = 1 if c < 30 else 2 if c < 55 else 4 if c < 75 else None
        return {"depth": depth, "epsilon": round(0.5 * slack, 3)}
    if game == "chess":  # pure-Python search: 1 to 4 plies (plus captures) keeps a reply within about two seconds
        depth = 1 if c < 30 else 2 if c < 55 else 3 if c < 80 else 4
        return {"depth": depth, "epsilon": round(0.3 * slack, 3)}
    depth = 2 if c < 25 else 3 if c < 45 else 4 if c < 65 else 5 if c < 85 else 6
    return {"depth": depth, "epsilon": round(0.35 * slack, 3)}
