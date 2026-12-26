"""Textbook search algorithms side by side on one chess position, for the "how would other algorithms play this?"
panel. All use the same evaluation as the engine; they differ only in how they search:

  greedy      - looks one move ahead and takes the best-scoring result (no thought about the reply)
  minimax     - looks two moves ahead and assumes the best reply, visiting every position (no pruning)
  alpha-beta  - three moves ahead; skips lines that cannot change the result, so it visits far fewer positions
  engine      - the full engine at the chosen level (see chess_search.py)

None of the first three has a quiescence search, so they can stop counting halfway through an exchange: that is the
"horizon effect", and seeing it next to the full engine is the point of the comparison.
"""
import time
from dataclasses import dataclass

from app.domain.agents.chess_eval import Evaluator
from app.domain.agents.chess_search import MATE, default_evaluator
from app.domain.games.chess import TO120, Position


@dataclass
class Opinion:
    algorithm: str
    move: int
    value: int  # centipawns for the side to move
    nodes: int
    time_ms: float


class _Counter:
    def __init__(self, ev: Evaluator) -> None:
        self.ev, self.nodes = ev, 0

    def leaf(self, p: Position) -> int:
        self.nodes += 1
        return self.ev(p)

    def minimax(self, p: Position, depth: int) -> int:
        if depth == 0:
            return self.leaf(p)
        moves = p.legal_moves()
        if not moves:
            self.nodes += 1
            return -MATE if p.in_check() else 0
        best = -MATE * 2
        for m in moves:
            p.make(m)
            best = max(best, -self.minimax(p, depth - 1))
            p.unmake()
        return best

    def alphabeta(self, p: Position, depth: int, alpha: int, beta: int) -> int:
        if depth == 0:
            return self.leaf(p)
        moves = p.legal_moves()
        if not moves:
            self.nodes += 1
            return -MATE if p.in_check() else 0
        moves.sort(key=lambda m: p.b[_to(m)] == 0)  # captures first: better ordering, more pruning
        for m in moves:
            p.make(m)
            s = -self.alphabeta(p, depth - 1, -beta, -alpha)
            p.unmake()
            if s >= beta:
                return s
            alpha = max(alpha, s)
        return alpha


def _to(m: int) -> int:
    return TO120[m & 63]


def _root(p: Position, c: _Counter, search) -> tuple[int, int]:
    best_m, best = 0, -MATE * 2
    for m in p.legal_moves():
        p.make(m)
        s = -search(p)
        p.unmake()
        if s > best:
            best_m, best = m, s
    return best_m, best


def opinions(p: Position) -> list[Opinion]:
    """What greedy, minimax (2 ply) and alpha-beta (3 ply) would play here."""
    out = []
    for label, make in (
        ("Greedy, 1 move ahead", lambda c: (lambda q: c.leaf(q))),
        ("Minimax, 2 moves ahead", lambda c: (lambda q: c.minimax(q, 1))),
        ("Alpha-beta, 3 moves ahead", lambda c: (lambda q: c.alphabeta(q, 2, -MATE * 2, MATE * 2))),
    ):
        c = _Counter(default_evaluator())
        t0 = time.perf_counter()
        m, v = _root(p, c, make(c))
        out.append(Opinion(label, m, v, c.nodes, round((time.perf_counter() - t0) * 1000, 1)))
    return out
