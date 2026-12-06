"""Post-game review: how good was every move, judged by the engine.

For each position the engine scores every legal move (exactly for Tic-Tac-Toe, to a fixed search depth for
Connect Four). Each score becomes the probability that the side moving goes on to win; a move's "loss" is the
probability it gave away compared with the best move. The loss decides the label.
"""
import math
from typing import Any

from app.domain.agents.connect4_search import WIN, C4Agent
from app.domain.agents.minimax import MinimaxAgent
from app.domain.games.connect4 import ConnectFour
from app.domain.games.tictactoe import TicTacToe

C4_DEPTH = 7
LABELS = ("best", "good", "inaccuracy", "mistake", "blunder", "forced")


def c4_prob(v: float) -> float:
    if v >= WIN // 2:
        return 1.0
    if v <= -(WIN // 2):
        return 0.0
    return 1 / (1 + math.exp(-v / 25))  # a heuristic score of about +25 reads as roughly a 73% chance


def ttt_prob(v: float) -> float:
    return 1.0 if v > 0.5 else 0.0 if v < -0.5 else 0.5  # exact: win, draw or loss with best play


def classify(loss: float, p_played: float) -> str:
    if loss <= 0.02:
        return "best"
    if loss <= 0.05:
        return "good"
    if loss <= 0.10:
        return "inaccuracy"
    return "mistake" if p_played >= 0.2 else "blunder"  # a blunder leaves a position that is as good as lost


def _side(moves: list[dict[str, Any]]) -> dict[str, Any]:
    scored = [m for m in moves if m["label"] != "forced"]
    accuracy = sum(100 * math.exp(-4 * m["loss"]) for m in scored) / len(scored) if scored else 100.0
    return {"accuracy": round(accuracy, 1), "counts": {label: sum(m["label"] == label for m in moves) for label in LABELS}}


def review(game_type: str, moves: list[tuple[str, int]]) -> dict[str, Any]:
    """`moves` is a list of (who moved: "human" or "ai", cell or column), in order."""
    ttt = game_type == "tictactoe"
    game = TicTacToe() if ttt else ConnectFour()
    ttt_engine, c4_engine = MinimaxAgent(), C4Agent()
    state, out = game.initial_state(), []
    for ply, (by, cell) in enumerate(moves):
        legal = list(game.legal_moves(state))
        if ttt:
            ttt_engine.choose_move(game, state)  # type: ignore[arg-type]
            values, prob = dict(ttt_engine.scores), ttt_prob
        else:
            values, prob = c4_engine.root_values(game, state, C4_DEPTH), c4_prob  # type: ignore[arg-type]
        probs = {m: prob(values[m]) for m in legal}
        best = max(legal, key=lambda m: (probs[m], values[m]))  # equal chances: prefer the faster win
        loss = max(0.0, probs[best] - probs[cell])
        human = by == "human"
        out.append({
            "ply": ply, "by": by, "cell": cell, "best": best,
            "label": "forced" if len(legal) == 1 else classify(loss, probs[cell]), "loss": round(loss, 3),
            "p_before": round(probs[best] if human else 1 - probs[best], 3),  # the human's chance of winning, with best play
            "p_after": round(probs[cell] if human else 1 - probs[cell], 3),
        })
        state = game.apply(state, cell)  # type: ignore[arg-type]
    costly = sorted((m for m in out if m["label"] in ("inaccuracy", "mistake", "blunder")), key=lambda m: -m["loss"])
    return {
        "depth": None if ttt else C4_DEPTH, "moves": out,
        "summary": {"human": _side([m for m in out if m["by"] == "human"]), "ai": _side([m for m in out if m["by"] == "ai"])},
        "critical": [m["ply"] for m in costly[:3]],
    }
