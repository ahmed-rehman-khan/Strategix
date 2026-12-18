"""A rule-based coach agent.

Perceive: the position and whose turn it is. Act: call tools to gather facts, then run an ordered set of
condition-action rules over those facts to choose advice and a suggested move. Every sentence it produces is filled
from a tool result, and the suggested move is checked against the legal moves before it is returned.
"""
import time
from dataclasses import dataclass
from typing import Any, Literal

from app.domain.coach.tools import GameKind, Position, Toolbox, place

Tone = Literal["good", "warn", "bad", "info"]


@dataclass(frozen=True)
class Rule:
    id: str
    label: str  # the condition, in words


RULES = (
    Rule("win_now", "You can win this move"),
    Rule("must_block", "The opponent threatens to win next move"),
    Rule("fork_against", "The opponent has two threats at once"),
    Rule("forced_win", "The engine finds a forced win for you"),
    Rule("gives_away", "A column would let the opponent win on top (Connect Four)"),
    Rule("avoid", "Some moves throw away your chances"),
    Rule("last_move", "Your previous move lost ground"),
    Rule("plan", "Otherwise: explain the engine's best move"),
)
PLAYED_BADLY = ("inaccuracy", "mistake", "blunder")


def _places(kind: GameKind, moves: list[int]) -> str:
    names = [place(kind, m) for m in moves]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def _outcome(kind: GameKind, p: float) -> tuple[str, str]:
    if kind == "tictactoe":
        return ("win", "With best play from here you win.") if p == 1 else \
               ("draw", "With best play from here it is a draw.") if p == 0.5 else \
               ("loss", "Against best play this position is lost, but the opponent may still slip.")
    if p >= 1:
        return "win", "The engine sees a forced win for you."
    if p <= 0:
        return "loss", "The engine sees a forced loss against best play; make it hard for the opponent."
    return "estimate", f"The engine rates your chances at about {round(p * 100)}% (looking 7 moves ahead)."


def advise(kind: GameKind, moves: list[int], human_first: bool) -> dict[str, Any]:
    t0 = time.perf_counter()
    pos = Position.build(kind, moves)
    if pos.over():
        raise ValueError("The game is already over.")
    if (len(moves) % 2 == 0) != human_first:
        raise ValueError("It is not your turn.")

    box, advice, fired = Toolbox(), [], set()

    def say(rule: str, tone: Tone, text: str, cells: list[int] | None = None) -> None:
        fired.add(rule)
        advice.append({"rule": rule, "tone": tone, "text": text, "cells": cells or []})

    legal = box.call("legal_moves", pos, lambda r: f"{len(r)} moves")
    wins = box.call("winning_moves", pos, lambda r: f"{len(r)} found", side="me")
    threats = box.call("winning_moves", pos, lambda r: f"{len(r)} found", side="opponent")
    ev = box.call("evaluate_moves", pos, lambda r: f"best is {place(kind, r['best'])}")
    best, labels = ev["best"], ev["moves"]
    hint = best

    if wins:
        hint = wins[0]
        say("win_now", "good", f"You can win right now: play {_places(kind, wins)}.", wins)
    elif len(threats) >= 2:
        say("fork_against", "bad", f"Your opponent has two winning threats, at {_places(kind, threats)}. "
            "You can only block one, so this is lost against best play.", threats)
    elif threats:
        hint = threats[0]
        say("must_block", "warn", f"Your opponent threatens to win at {place(kind, threats[0])}. Block it.", threats)

    line: list[int] = []
    if not wins and ev["p_win"] >= 1:
        line = box.call("best_line", pos, lambda r: f"{len(r)} moves", plies=5 if kind == "tictactoe" else 4)
        say("forced_win", "good", f"You have a forced win. Start with {place(kind, best)}; the engine's line is below.", [best])

    if kind == "connect4" and not wins:
        poisoned = [c for c in box.call("gives_away", pos, lambda r: f"{len(r)} columns") if c not in threats]
        if poisoned:
            say("gives_away", "warn", f"Don't play {_places(kind, poisoned)}: it lets your opponent win straight on top.", poisoned)

    if not wins and not threats:
        bad = [m for m in legal if labels[m]["label"] in ("mistake", "blunder") and m not in advice_cells(advice)]
        if bad and len(bad) < len(legal):
            shown = sorted(bad, key=lambda m: -labels[m]["loss"])[:3]
            what = "loses against best play" if all(labels[m]["p_win"] == 0 for m in shown) else \
                "lets your win slip" if kind == "tictactoe" else "gives away a lot of your chances"
            say("avoid", "warn", f"Avoid {_places(kind, shown)}: {'each' if len(shown) > 1 else 'it'} {what}.", shown)

    mine = [i for i in range(len(moves)) if (i % 2 == 0) == human_first]
    if mine:
        last = mine[-1]
        before = pos.back(len(moves) - last)
        rev = box.call("review_move", before, lambda r: r["label"], move=moves[last])
        if rev["label"] in PLAYED_BADLY:
            say("last_move", "info", f"Your last move, {place(kind, moves[last])}, was {'an' if rev['label'] == 'inaccuracy' else 'a'} "
                f"{rev['label']}: {place(kind, rev['best'])} was stronger.", [rev["best"]])

    if not {"win_now", "must_block", "forced_win"} & fired:
        made = box.call("threats_after", pos, lambda r: f"{len(r)} threats", move=best)
        if len(made) >= 2:
            why = f"it creates two threats at once ({_places(kind, made)}), and your opponent can only block one"
        elif made:
            why = f"it threatens to win at {place(kind, made[0])}, so your opponent must answer"
        elif kind == "tictactoe":
            why = "the centre is part of four lines" if best == 4 else "a corner is part of three lines" if best in (0, 2, 6, 8) else "it keeps the position safe"
        else:
            why = "the centre column joins the most lines of four" if best == 3 else "the engine's 7-move search rates it highest"
        say("plan", "info", f"Suggested: {place(kind, best)}, because {why}.", [best])

    if hint not in legal:  # never suggest a move the rules forbid
        hint = legal[0]
    verdict, summary = _outcome(kind, ev["p_win"])
    return {
        "game": kind, "hint": hint, "line": line, "advice": advice,
        "outcome": {"verdict": verdict, "p_win": ev["p_win"], "text": summary},
        "rules": [{"id": r.id, "label": r.label, "fired": r.id in fired} for r in RULES],
        "steps": box.log, "depth": ev["depth"], "ms": round((time.perf_counter() - t0) * 1000, 1),
    }


def advice_cells(advice: list[dict[str, Any]]) -> set[int]:
    return {c for a in advice for c in a["cells"]}
