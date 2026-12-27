"""The rule-based coach for chess, the same kind of agent as the Tic-Tac-Toe and Connect Four coach.

Perceive: the position and the player's colour. Act: call tools (the engine's search, what the last move did,
which pieces hang, which moves give material away), then run ordered condition-action rules over those facts to
choose advice and a suggested move. Every sentence is filled from a tool result, and the suggestion is the engine's
move, checked against the legal moves.
"""
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from app.domain.agents.chess_explain import PIECE, WORTH, describe, hanging
from app.domain.agents.chess_search import MATE, ChessAgent
from app.domain.analysis.chess_review import classify, win_chance
from app.domain.games.chess import KING, TO64, TO120, Position, name

MATE_BOUND = MATE - 1000
SEARCH_MS = 900
LAST_MOVE_MS = 300
WINDOW = 150  # moves more than 1.5 pawns below the best have only a bound: they are what "avoid" looks at


@dataclass(frozen=True)
class Rule:
    id: str
    label: str


RULES = (
    Rule("mate_now", "You can checkmate this move"),
    Rule("in_check", "You are in check"),
    Rule("forced_win", "The engine finds a forced mate for you"),
    Rule("their_threat", "The engine's last move threatens something"),
    Rule("hanging", "One of your pieces can be taken for free"),
    Rule("avoid", "Some moves give material away"),
    Rule("last_move", "Your previous move lost ground"),
    Rule("plan", "Otherwise: explain the engine's best move"),
)


@dataclass
class Log:
    steps: list[dict[str, Any]] = field(default_factory=list)

    def call(self, tool: str, args: dict[str, Any], fn: Callable[[], Any], summary: Callable[[Any], str]) -> Any:
        t0 = time.perf_counter()
        out = fn()
        self.steps.append({"tool": tool, "args": args, "result": summary(out), "ms": round((time.perf_counter() - t0) * 1000, 1)})
        return out


def _join(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def search(p: Position, time_ms: int = SEARCH_MS) -> ChessAgent:
    agent = ChessAgent(depth=None, time_ms=time_ms, window=WINDOW)
    agent.best(p.copy())
    return agent


def line_san(p: Position, line: list[int]) -> list[str]:
    q, out = p.copy(), []
    for m in line:
        legal = q.legal_moves()
        if m not in legal:
            break
        out.append(q.san(m, legal))
        q.make(m)
    return out


def hanging_pieces(p: Position, side: int) -> list[tuple[int, int]]:
    """(square 0..63, piece kind) of `side`'s pieces that hang, most valuable first."""
    sign = 1 if side == 0 else -1
    found = [(TO64[sq], abs(v)) for sq in TO120 for v in [p.b[sq]] if v and v * sign > 0 and abs(v) != KING and hanging(p, sq)]
    return sorted(found, key=lambda x: -WORTH[x[1]])


def chances_text(value: float, depth: int) -> tuple[str, float, str]:
    p = win_chance(value)
    if value >= MATE_BOUND:
        return "win", 1.0, f"The engine sees a forced mate for you in {int((MATE - value + 1) // 2)}."
    if value <= -MATE_BOUND:
        return "loss", 0.0, "The engine sees a forced mate against you; make it as hard as possible."
    return "estimate", p, f"The engine rates your chances at about {round(p * 100)}% (searching {depth} moves ahead)."


def advise_chess(moves: list[int]) -> dict[str, Any]:
    t0 = time.perf_counter()
    p = Position.from_moves(moves)
    if p.outcome():
        raise ValueError("The game is already over.")
    me = p.turn
    log, advice, fired = Log(), [], set()

    def say(rule: str, tone: str, text: str, squares: list[int] | None = None) -> None:
        fired.add(rule)
        advice.append({"rule": rule, "tone": tone, "text": text, "cells": squares or []})

    legal = log.call("legal_moves", {}, p.legal_moves, lambda r: f"{len(r)} moves")
    agent = log.call("engine_search", {"time_ms": SEARCH_MS}, lambda: search(p), lambda a: f"best {p.san(a.pv[0] if a.pv else legal[0], legal)}, {a.value / 100:+.2f}, depth {a.reached}")
    best = agent.pv[0] if agent.pv and agent.pv[0] in legal else max(agent.scores, key=agent.scores.__getitem__)
    best_san = p.san(best, legal)
    value = agent.value
    line: list[str] = []

    if value >= MATE_BOUND and MATE - value <= 1:
        say("mate_now", "good", f"You can checkmate right now: play {best_san}.", [best % 64])
    elif p.in_check():
        say("in_check", "warn", f"You are in check, so you must move the king, block or capture. The engine's choice is {best_san}.", [best % 64])
    if value >= MATE_BOUND and "mate_now" not in fired:
        line = line_san(p, agent.pv)
        say("forced_win", "good", f"You have a forced mate. Start with {best_san}; the engine's line is below.", [best % 64])

    if moves:  # what the engine's last move did
        before = Position.from_moves(moves[:-1])
        facts = log.call("last_move_facts", {"move": before.san(moves[-1])}, lambda: describe(before, moves[-1], "its", "your"), lambda r: f"{len(r)} facts")
        threats = [f for f in facts if f.startswith(("Attacks", "Forks", "Gives check", "Takes"))]
        if threats and "mate_now" not in fired:
            said = " ".join(threats)
            say("their_threat", "warn", f"The engine's last move, {before.san(moves[-1])}, {said[0].lower() + said[1:]}", [moves[-1] % 64])

    loose = log.call("hanging_pieces", {}, lambda: hanging_pieces(p, me), lambda r: f"{len(r)} found")
    if loose and not {"mate_now", "forced_win"} & fired:
        what = [f"your {PIECE[k]} on {name(sq)}" for sq, k in loose[:2]]
        it = "them" if len(what) > 1 else "it"
        say("hanging", "warn", f"{_join(what)[0].upper() + _join(what)[1:]} can be taken without a fair trade. Move {it}, defend {it}, or make a bigger threat.",
            [sq for sq, _ in loose[:2]])

    if not {"mate_now", "forced_win", "in_check"} & fired:
        bad = log.call("moves_that_give_material", {}, lambda: _giveaways(p, agent, legal), lambda r: f"{len(r)} found")
        if bad:
            say("avoid", "warn", f"Avoid {_join([b[0] for b in bad])}: {'each' if len(bad) > 1 else 'it'} leaves a piece where it can be taken and the engine rates "
                f"{'them' if len(bad) > 1 else 'it'} well below {best_san}.", [b[1] for b in bad])

    mine = [i for i in range(len(moves)) if i % 2 == me]
    if mine:
        last = mine[-1]
        before = Position.from_moves(moves[:last])
        then = log.call("review_move", {"move": before.san(moves[last])}, lambda: search(before, LAST_MOVE_MS), lambda a: f"{a.value / 100:+.2f} before your move")
        loss = max(0.0, win_chance(then.value) - win_chance(value))
        label = classify(loss)
        if label in ("mistake", "blunder") and then.pv and then.pv[0] != moves[last]:
            say("last_move", "info", f"Your last move, {before.san(moves[last])}, was {'an' if label[0] in 'aeiou' else 'a'} {label}: "
                f"{before.san(then.pv[0])} was stronger.", [then.pv[0] % 64])

    if not {"mate_now", "forced_win"} & fired:
        facts = log.call("move_facts", {"move": best_san}, lambda: describe(p, best, "your", "the engine's"), lambda r: f"{len(r)} facts")
        low = [f[0].lower() + f[1:] for f in facts[:2]]
        text = (f"Suggested: {best_san}. It {low[0]}" + (f" It also {low[1]}" if len(low) > 1 else "")) if low \
            else f"Suggested: {best_san}, the move the engine's {agent.reached}-move search rates highest ({value / 100:+.2f})."
        say("plan", "info", text, [best % 64])

    verdict, p_win, summary = chances_text(value, agent.reached)
    return {
        "game": "chess", "hint": best, "hint_san": best_san, "line": [], "line_san": line, "advice": advice,
        "outcome": {"verdict": verdict, "p_win": round(p_win, 3), "text": summary},
        "rules": [{"id": r.id, "label": r.label, "fired": r.id in fired} for r in RULES],
        "steps": log.steps, "depth": agent.reached, "ms": round((time.perf_counter() - t0) * 1000, 1),
    }


def _giveaways(p: Position, agent: ChessAgent, legal: list[int]) -> list[tuple[str, int]]:
    """Up to 3 moves that leave the moved piece (a knight or more) hanging and that the search proved much worse
    than its best (they fell below its exact-score window)."""
    out = []
    for m in legal:
        if m in agent.exact_done:
            continue
        piece = abs(p.b[TO120[(m >> 6) & 63]])
        if WORTH.get(piece, 0) < 3 or piece == KING or p.b[TO120[m & 63]]:
            continue
        q = p.copy()
        q.make(m)
        if hanging(q, TO120[m & 63]):
            out.append((WORTH[piece], p.san(m, legal), m % 64))
    out.sort(key=lambda x: -x[0])
    return [(s, sq) for _, s, sq in out[:3]]
