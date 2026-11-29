import random

from app.domain.agent import Agent, SearchBudget
from app.domain.game import Game
from app.domain.games.tictactoe import TTTState, winner


class ReflexAgent(Agent[TTTState, int]):
    """Simple reflex agent: fixed condition-action rules over the current board only."""

    name = "reflex"

    def __init__(self, rng: random.Random | None = None) -> None:
        self.rng = rng or random.Random()
        self.reason = "side"
        self.scores: dict[int, float] = {}
        self.value = 0.0
        self.nodes = 0
        self.elapsed_ms = 0.0

    def choose_move(self, game: Game[TTTState, int], state: TTTState, budget: SearchBudget = SearchBudget()) -> int:
        board = list(state.board)
        me = 1 if game.to_play(state) == 0 else 2
        legal = [i for i, v in enumerate(board) if v == 0]

        def wins(mark: int, cell: int) -> bool:
            trial = board[:]
            trial[cell] = mark
            return winner(tuple(trial)) == mark

        for cell in legal:
            if wins(me, cell):
                self.reason = "win"
                return cell
        for cell in legal:
            if wins(3 - me, cell):
                self.reason = "block"
                return cell
        for group, reason in (([4], "centre"), ([0, 2, 6, 8], "corner"), ([1, 3, 5, 7], "side")):
            options = [c for c in group if c in legal]
            if options:
                self.reason = reason
                return self.rng.choice(options)
        raise ValueError("No legal moves")
