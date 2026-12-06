import random
import time
from collections.abc import Callable

from app.domain.agent import Agent, SearchBudget
from app.domain.game import Game
from app.domain.games.connect4 import COLS, ROWS, C4State, H, column_mask

INF = float("inf")
WIN = 100_000
WEIGHT = (0, 1, 4, 16)  # value of 1, 2 or 3 of my discs in a window the opponent has not blocked
CENTRE = column_mask(3)


def _windows() -> tuple[int, ...]:
    out = []
    for c in range(COLS):
        for r in range(ROWS):
            for dc, dr in ((1, 0), (0, 1), (1, 1), (1, -1)):
                cells = [(c + i * dc, r + i * dr) for i in range(4)]
                if all(0 <= x < COLS and 0 <= y < ROWS for x, y in cells):
                    out.append(sum(1 << (x * H + y) for x, y in cells))
    return tuple(out)


WINDOWS = _windows()


def evaluate(me: int, opp: int) -> int:
    """Heuristic value for the player owning `me`: open windows, plus centre control."""
    score = 3 * ((me & CENTRE).bit_count() - (opp & CENTRE).bit_count())
    for w in WINDOWS:
        a, b = (me & w).bit_count(), (opp & w).bit_count()
        if b == 0 and a:
            score += WEIGHT[a]
        elif a == 0 and b:
            score -= WEIGHT[b]
    return score


class _Timeout(Exception):
    pass


class C4Agent(Agent[C4State, int]):
    """Negamax with alpha-beta pruning, centre-first ordering, iterative deepening and a time cap."""

    name = "alpha-beta"

    def __init__(self, depth: int | None = None, time_ms: int | None = None, epsilon: float = 0.0,
                 rng: random.Random | None = None, evaluator: Callable[[int, int], float] | None = None) -> None:
        self.depth, self.time_ms, self.epsilon = depth, time_ms, epsilon
        self.evaluate = evaluator or evaluate  # hand-written by default; a learned model can be plugged in
        self.rng = rng or random.Random()
        self.nodes = 0
        self.reached = 0
        self.value = 0.0
        self.elapsed_ms = 0.0
        self.slipped = False
        self._deadline: float | None = None

    def choose_move(self, game: Game[C4State, int], state: C4State, budget: SearchBudget = SearchBudget()) -> int:
        start = time.perf_counter()
        self._deadline = start + self.time_ms / 1000 if self.time_ms else None
        self.nodes, self.reached = 0, 0
        moves = list(game.legal_moves(state))
        best, value = moves[0], 0.0
        for depth in range(1, (self.depth or ROWS * COLS) + 1):
            try:
                best, value = self._root(game, state, depth, moves, best)
            except _Timeout:
                break
            self.reached = depth
            if abs(value) >= WIN // 2:
                break  # a forced result is already known
        self.value = value
        self.elapsed_ms = (time.perf_counter() - start) * 1000
        self.slipped = False
        if self.rng.random() < self.epsilon:
            pick = self.rng.choice(moves)
            self.slipped = pick != best
            return pick
        return best

    def root_values(self, game: Game[C4State, int], state: C4State, depth: int) -> dict[int, float]:
        """The exact search value of every legal move at a fixed depth (used for post-game analysis)."""
        self.nodes, self._deadline = 0, None
        return {m: -self._search(game, game.apply(state, m), depth - 1, -INF, INF) for m in game.legal_moves(state)}

    def _root(self, game: Game[C4State, int], state: C4State, depth: int, moves: list[int], first: int) -> tuple[int, float]:
        alpha, best = -INF, moves[0]
        for m in [first] + [x for x in moves if x != first]:
            v = -self._search(game, game.apply(state, m), depth - 1, -INF, -alpha)
            if v > alpha:
                alpha, best = v, m
        return best, alpha

    def _search(self, game: Game[C4State, int], s: C4State, depth: int, alpha: float, beta: float) -> float:
        self.nodes += 1
        if self._deadline and not self.nodes & 1023 and time.perf_counter() > self._deadline:
            raise _Timeout
        if s.won:
            return -(WIN + depth)  # the player to move has lost; sooner losses score lower
        if s.moves == ROWS * COLS:
            return 0
        if depth == 0:
            return self.evaluate(s.position, s.position ^ s.mask)
        best = -INF
        for m in game.legal_moves(s):
            best = max(best, -self._search(game, game.apply(s, m), depth - 1, -beta, -alpha))
            alpha = max(alpha, best)
            if alpha >= beta:
                break
        return best
