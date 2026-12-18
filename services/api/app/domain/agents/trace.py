"""Run every kind of agent on one position and record what each one perceived, considered and chose."""
import random
import time
from typing import Any

from app.domain.agents.connect4_eval import load_evaluator
from app.domain.agents.connect4_search import C4Agent
from app.domain.agents.mcts import MctsAgent
from app.domain.agents.minimax import MinimaxAgent
from app.domain.agents.qlearning import QAgent, load_model
from app.domain.agents.ttt_reflex import ReflexAgent
from app.domain.coach.rule_coach import advise
from app.domain.coach.tools import GameKind, Position

REFLEX_RULES = {
    "win": "Rule 1 fired: a move completes three in a row.",
    "block": "Rule 2 fired: the opponent has two in a row, so block it.",
    "centre": "Rule 3 fired: the centre is free.",
    "corner": "Rule 4 fired: a corner is free.",
    "side": "Rule 5 fired: only sides are left.",
}


def _row(agent: str, kind: str, move: int, why: str, scores: dict[int, float], unit: str, work: str, ms: float) -> dict[str, Any]:
    return {"agent": agent, "type": kind, "move": move, "why": why, "scores": {str(k): v for k, v in scores.items()},
            "unit": unit, "work": work, "ms": round(ms, 1)}


def _timed(fn: Any) -> tuple[Any, float]:
    t0 = time.perf_counter()
    out = fn()
    return out, (time.perf_counter() - t0) * 1000


def trace(kind: GameKind, moves: list[int]) -> list[dict[str, Any]]:
    pos = Position.build(kind, moves)
    if pos.over():
        raise ValueError("The game is already over.")
    game, state, rows = pos.game, pos.state, []

    if kind == "tictactoe":
        reflex = ReflexAgent(random.Random(0))
        m, ms = _timed(lambda: reflex.choose_move(game, state))
        rows.append(_row("Reflex AI", "Simple reflex", m, REFLEX_RULES[reflex.reason], {}, "", "5 rules checked in order", ms))

        search: MinimaxAgent[Any, int] = MinimaxAgent(rng=random.Random(0))
        m, ms = _timed(lambda: search.choose_move(game, state))
        rows.append(_row("Search AI · Hard", "Goal-based", m, "Searched to the end of the game; +1 means a forced win, 0 a draw, −1 a loss.",
                         {k: round(v, 3) for k, v in search.scores.items()}, "value", f"{search.nodes:,} positions searched", ms))

        versions = load_model()["versions"]
        newest = max(versions, key=lambda k: versions[k]["episodes"])
        learner = QAgent(versions[newest]["q"], random.Random(0))
        m, ms = _timed(lambda: learner.choose_move(game, state))
        rows.append(_row(f"Learning AI · {newest}", "Learning", m, "Looked up the learned value of each move; no search.",
                         {k: round(v, 3) for k, v in learner.scores.items()}, "Q-value", "1 table lookup", ms))
    else:
        search4 = C4Agent()
        values, ms = _timed(lambda: search4.root_values(game, state, 6))
        m = max(pos.legal(), key=lambda c: values[c])
        rows.append(_row("Search AI · depth 6", "Utility-based", m, "Alpha-beta 6 moves deep; positions at the cut-off are scored by open lines and the centre.",
                         {k: round(v, 1) for k, v in values.items()}, "score", f"{search4.nodes:,} positions searched", ms))

        learned = C4Agent(evaluator=load_evaluator())
        values, ms = _timed(lambda: learned.root_values(game, state, 4))
        m = max(pos.legal(), key=lambda c: values[c])
        rows.append(_row("Learned correction · depth 4", "Utility-based + learned", m, "Alpha-beta 4 moves deep, with a scoring correction learned offline.",
                         {k: round(v, 1) for k, v in values.items()}, "score", f"{learned.nodes:,} positions searched", ms))

    mcts: MctsAgent[Any, int] = MctsAgent(400, rng=random.Random(0))
    m, ms = _timed(lambda: mcts.choose_move(game, state))
    rows.append(_row("MCTS · 400 playouts", "Utility-based (sampling)", m, "Grew a tree from 400 random playouts and played the most visited move.",
                     {k: float(v) for k, v in mcts.visits.items()}, "visits", "400 playouts", ms))

    coach, ms = _timed(lambda: advise(kind, moves, human_first=len(moves) % 2 == 0))
    rows.append(_row("Coach", "Tool-using", coach["hint"], next((a["text"] for a in coach["advice"] if coach["hint"] in a["cells"]), "Suggested the engine's best move."),
                     {}, "", f"{len(coach['steps'])} tool calls, {sum(r['fired'] for r in coach['rules'])} rules fired", ms))
    return rows
