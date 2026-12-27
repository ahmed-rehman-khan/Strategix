"""Turn reviewed games into numeric features that describe how a player plays.

A game's features come from the post-game review (how much winning chance each human move gave away) plus
simple facts about the moves themselves. A player's features are averages over their games.
"""
import math
from collections.abc import Sequence
from typing import Any

from app.domain.games.connect4 import ConnectFour
from app.domain.games.tictactoe import TicTacToe

GAME_FEATURES = ("accuracy", "error_rate", "centrality", "length", "score")
PLAYER_FEATURES = (*GAME_FEATURES, "accuracy_spread")
FEATURE_LABELS = {
    "accuracy": "Accuracy",
    "error_rate": "Mistakes and blunders per move",
    "centrality": "Plays near the centre",
    "length": "Game length",
    "score": "Result (win 1, draw 0.5, loss 0)",
    "accuracy_spread": "Accuracy varies between games",
}
MAX_PLIES = {"tictactoe": 9, "connect4": 42, "chess": 160}  # chess: a long game, not a limit
ERRORS = ("mistake", "blunder")


def centrality(game: str, cell: int) -> float:
    """1 at the centre, 0 at the furthest cell or column."""
    if game == "tictactoe":
        r, c = divmod(cell, 3)
        return 1 - math.hypot(r - 1, c - 1) / math.sqrt(2)
    if game == "chess":  # the square the piece moves to, measured from the four centre squares
        r, c = divmod(cell & 63, 8)
        return 1 - math.hypot(abs(r - 3.5) - 0.5, abs(c - 3.5) - 0.5) / math.hypot(3, 3)
    return 1 - abs(cell - 3) / 3


def score_of(result: str) -> float:
    return {"win": 1.0, "draw": 0.5, "loss": 0.0}[result]


def human_steps(game: str, moves: Sequence[tuple[str, int]]) -> list[tuple[list[int], int]]:
    """For every human move: the legal moves at that moment and the move played."""
    engine = TicTacToe() if game == "tictactoe" else ConnectFour()
    state: Any = engine.initial_state()
    out = []
    for by, cell in moves:
        if by == "human":
            out.append((sorted(engine.legal_moves(state)), cell))
        state = engine.apply(state, cell)
    return out


def symbols(review: dict[str, Any]) -> list[int]:
    """The human's moves as HMM observations: 0 = best or good, 1 = inaccuracy, 2 = mistake or blunder.
    Forced moves (only one legal move) say nothing about the player and are skipped."""
    code = {"best": 0, "good": 0, "inaccuracy": 1, "mistake": 2, "blunder": 2}
    return [code[m["label"]] for m in review["moves"] if m["by"] == "human" and m["label"] != "forced"]


def game_features(game: str, result: str, moves: Sequence[tuple[str, int]], review: dict[str, Any]) -> dict[str, float]:
    human = [m for m in review["moves"] if m["by"] == "human"]
    scored = [m for m in human if m["label"] != "forced"]
    cells = [cell for by, cell in moves if by == "human"]
    return {
        "accuracy": float(review["summary"]["human"]["accuracy"]),
        "error_rate": sum(m["label"] in ERRORS for m in scored) / len(scored) if scored else 0.0,
        "centrality": sum(centrality(game, c) for c in cells) / len(cells) if cells else 0.0,
        "length": len(moves) / MAX_PLIES[game],
        "score": score_of(result),
    }


def player_features(games: Sequence[dict[str, float]]) -> dict[str, float]:
    """Average the per-game features; add how much accuracy varies (a consistency measure)."""
    n = len(games)
    if n == 0:
        raise ValueError("A player needs at least one game.")
    out = {f: sum(g[f] for g in games) / n for f in GAME_FEATURES}
    mean = out["accuracy"]
    out["accuracy_spread"] = math.sqrt(sum((g["accuracy"] - mean) ** 2 for g in games) / n)
    return out


def vector(features: dict[str, float], names: Sequence[str]) -> list[float]:
    return [float(features[n]) for n in names]
