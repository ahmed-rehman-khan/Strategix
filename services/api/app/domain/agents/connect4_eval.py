"""A learned evaluation function for Connect Four.

The position is described, from the side to move's point of view, by:
  * how many four-cell windows are in each (my discs, opponent discs) state, and
  * how many discs each side has in each column.
The weights of these 28 features are learned offline from self-play outcomes (see
app/training/connect4_eval_train.py). Evaluating a position is then a sum of looked-up weights.
"""
import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.domain.agents.connect4_search import WINDOWS, evaluate
from app.domain.games.connect4 import COLS, column_mask

STATES = [(a, b) for a in range(5) for b in range(5) if 0 < a + b <= 4]  # (my discs, their discs) in a window
CMASKS = [column_mask(c) for c in range(COLS)]
FEATURE_NAMES = [f"window {a} mine, {b} theirs" for a, b in STATES] + [f"my discs, column {c + 1}" for c in range(COLS)] + [f"their discs, column {c + 1}" for c in range(COLS)]
MODEL_PATH = Path(__file__).resolve().parents[2] / "models" / "connect4_eval.json"


def features(me: int, opp: int) -> list[float]:
    counts = dict.fromkeys(STATES, 0)
    for w in WINDOWS:
        a, b = (me & w).bit_count(), (opp & w).bit_count()
        if 0 < a + b <= 4:
            counts[(a, b)] += 1
    return [float(counts[s]) for s in STATES] + [float((me & m).bit_count()) for m in CMASKS] + [float((opp & m).bit_count()) for m in CMASKS]


class LearnedEval:
    """Learned value of a position from the FIRST player's point of view, returned from the side to move's.

    The weights were fitted on first-player data, so for the second player the value is negated:
    an evaluation that is exactly antisymmetric, as minimax expects.
    """

    def __init__(self, weights: list[float], bias: float, scale: float = 100.0) -> None:
        self.table = [[0.0] * 5 for _ in range(5)]
        for (a, b), w in zip(STATES, weights[: len(STATES)], strict=True):
            self.table[a][b] = w
        n = len(STATES)
        self.mine, self.theirs = weights[n : n + COLS], weights[n + COLS :]
        self.bias, self.scale = bias, scale

    def first_player_value(self, first: int, second: int) -> float:
        score, table = self.bias, self.table
        for w in WINDOWS:
            score += table[(first & w).bit_count()][(second & w).bit_count()]
        for i, m in enumerate(CMASKS):
            score += self.mine[i] * (first & m).bit_count() + self.theirs[i] * (second & m).bit_count()
        return score * self.scale

    def __call__(self, me: int, opp: int) -> float:
        if (me | opp).bit_count() % 2 == 0:  # an even number of discs: the first player is to move
            return self.first_player_value(me, opp)
        return -self.first_player_value(opp, me)


class HybridEval:
    """The hand-written evaluation plus a small learned correction: hand(me, opp) + blend * learned(me, opp)."""

    def __init__(self, learned: LearnedEval, blend: float) -> None:
        self.learned, self.blend = learned, blend

    def __call__(self, me: int, opp: int) -> float:
        return evaluate(me, opp) + self.blend * self.learned(me, opp)


@lru_cache(maxsize=1)
def load_spec() -> dict[str, Any]:
    return json.loads(MODEL_PATH.read_text())  # type: ignore[no-any-return]


def load_evaluator() -> HybridEval:
    spec = load_spec()
    return HybridEval(LearnedEval(spec["weights"], spec["bias"], spec["scale"]), spec["blend"])
