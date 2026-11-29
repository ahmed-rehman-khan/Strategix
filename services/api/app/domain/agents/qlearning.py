import json
import random
from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.domain.agent import Agent, SearchBudget
from app.domain.game import Game
from app.domain.games.tictactoe import TTTState

Table = dict[str, list[float]]
MODEL_PATH = Path(__file__).resolve().parents[2] / "models" / "tictactoe_qlearning.json"


def encode(board: Sequence[int], mark: int) -> str:
    """Board from the mover's point of view: 1 = my mark, 2 = the opponent's."""
    return "".join("0" if v == 0 else "1" if v == mark else "2" for v in board)


class QAgent(Agent[TTTState, int]):
    """Plays greedily from a Q-table learned by self-play (no search at play time)."""

    name = "q-learning"

    def __init__(self, table: Table, rng: random.Random | None = None) -> None:
        self.table = table
        self.rng = rng or random.Random()
        self.scores: dict[int, float] = {}
        self.value = 0.0
        self.nodes = 0
        self.elapsed_ms = 0.0

    def choose_move(self, game: Game[TTTState, int], state: TTTState, budget: SearchBudget = SearchBudget()) -> int:
        mark = 1 if game.to_play(state) == 0 else 2
        q = self.table.get(encode(state.board, mark), [0.0] * 9)
        self.scores = {m: q[m] for m in game.legal_moves(state)}
        self.value = max(self.scores.values())
        return self.rng.choice([m for m, v in self.scores.items() if v == self.value])


@lru_cache(maxsize=1)
def load_model() -> dict[str, Any]:
    return json.loads(MODEL_PATH.read_text())  # type: ignore[no-any-return]
