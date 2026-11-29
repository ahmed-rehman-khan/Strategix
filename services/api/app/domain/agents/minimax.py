import random
import time

from app.domain.agent import Agent, SearchBudget
from app.domain.game import Game, M, S

INF = float("inf")


class MinimaxAgent(Agent[S, M]):
    """Negamax search with optional alpha-beta pruning, a depth limit and a deliberate error rate.

    Root moves are scored exactly, so `scores` can be shown to the player; pruning only
    happens inside each subtree.
    """

    def __init__(
        self,
        depth: int | None = None,
        alpha_beta: bool = True,
        epsilon: float = 0.0,
        rng: random.Random | None = None,
        name: str = "minimax",
    ) -> None:
        self.depth = depth
        self.alpha_beta = alpha_beta
        self.epsilon = epsilon
        self.rng = rng or random.Random()
        self.name = name
        self.nodes = 0
        self.value = 0.0
        self.elapsed_ms = 0.0
        self.scores: dict[M, float] = {}
        self.slipped = False

    def choose_move(self, game: Game[S, M], state: S, budget: SearchBudget = SearchBudget()) -> M:
        start = time.perf_counter()
        self.nodes = 0
        depth = self.depth if self.depth is not None else 99
        self.scores = {
            m: -self._search(game, game.apply(state, m), depth - 1, -INF, INF)
            for m in game.legal_moves(state)
        }
        self.value = max(self.scores.values())
        best = [m for m, v in self.scores.items() if v == self.value]
        self.elapsed_ms = (time.perf_counter() - start) * 1000
        self.slipped = False
        if self.rng.random() < self.epsilon:
            pick = self.rng.choice(list(self.scores))
            self.slipped = self.scores[pick] < self.value
            return pick
        return self.rng.choice(best)

    def _search(self, game: Game[S, M], state: S, depth: int, alpha: float, beta: float) -> float:
        self.nodes += 1
        if game.is_terminal(state):
            # Scale by remaining depth so faster wins (and slower losses) score higher.
            return game.utility(state, game.to_play(state)) * (1 + 0.01 * max(depth, 0))
        if depth <= 0:
            return 0.0
        best = -INF
        for m in game.legal_moves(state):
            best = max(best, -self._search(game, game.apply(state, m), depth - 1, -beta, -alpha))
            if self.alpha_beta:
                alpha = max(alpha, best)
                if alpha >= beta:
                    break
        return best
