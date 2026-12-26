"""The chess engine: iterative-deepening alpha-beta (principal variation search) with

  * a transposition table (positions already searched, keyed by Zobrist hash, mate scores stored by distance),
  * move ordering: the table's best move, captures by most valuable victim / least valuable attacker, two killer
    moves per ply, then quiet moves by a history score (how often they caused cut-offs),
  * null-move pruning (if passing still leaves us winning, this line is good enough), late-move reductions (late
    quiet moves get a shallower look first) and futility pruning of quiet moves one or two moves from the leaves,
  * a check extension and a quiescence search on captures (and every reply when in check) so it never stops counting
    halfway through an exchange or in the middle of a mating attack,
  * a small opening book of standard lines, so its first moves are sound and vary between games.

The evaluation lives in chess_eval.py. Scores are centipawns from the side to move's point of view; a mate scores
close to MATE.
"""
import random
import time

from app.domain.agent import Agent, SearchBudget
from app.domain.agents.chess_book import book_move
from app.domain.agents.chess_eval import Evaluator
from app.domain.game import Game
from app.domain.games.chess import KING, OFF, PAWN, TO120, ChessState, Position

MATE = 100_000
MATE_BOUND = MATE - 1000
INF = 10 ** 9
VALUE = [0, 100, 320, 330, 500, 900, 0]  # by piece kind, for ordering and pruning
MAX_PLY = 64


class Timeout(Exception):
    pass


class ChessAgent(Agent[ChessState, int]):
    """`depth` caps the search (None: as deep as `time_ms` allows); `epsilon` is the chance of a deliberate slip
    (a random legal move), which is how the easier levels lose; `jitter` adds a few centipawns of noise at the root
    so equal moves vary between games; `window` makes every root move within that many centipawns of the best get an
    exact score (for the candidate list), at some cost in speed; `book` plays from the opening book while it can;
    `prune` switches the selective techniques (null move, reductions, futility) on, so they can be compared."""

    name = "chess-search"

    def __init__(self, depth: int | None = 3, time_ms: int | None = None, epsilon: float = 0.0, jitter: int = 0,
                 rng: random.Random | None = None, window: int = 0, book: bool = False, evaluator: Evaluator | None = None,
                 prune: bool = True) -> None:
        self.depth, self.time_ms, self.epsilon, self.jitter = depth, time_ms, epsilon, jitter
        self.window = max(jitter, window, 1)
        self.book, self.prune = book, prune
        self.nmp = self.lmr = self.fut = prune  # the selective techniques, switchable for testing
        self.evaluate = evaluator or default_evaluator()
        self.rng = rng or random.Random()
        self.nodes = self.reached = 0
        self.value = 0.0
        self.elapsed_ms = 0.0
        self.deadline: float | None = None
        self.slipped = False
        self.opening: str | None = None  # the book line's name, when the move came from the book
        self.pv: list[int] = []  # the line the engine expects: its move, the best reply, and so on
        self.tt: dict[int, tuple[int, int, int, int]] = {}  # key -> (depth, score, flag, move); flag 0 exact, 1 lower, 2 upper
        self.killers: list[list[int]] = []
        self.history: dict[int, int] = {}
        self.scores: dict[int, int] = {}  # root move -> score from the last finished iteration
        self.exact: set[int] = set()
        self.exact_done: set[int] = set()
        self.partial: int | None = None
        self.partial_score = -INF

    # ---- the Agent interface ----
    def choose_move(self, game: Game[ChessState, int], state: ChessState, budget: SearchBudget = SearchBudget()) -> int:
        return self.best(state.pos.copy())

    # ---- search ----
    def best(self, p: Position) -> int:
        t0 = time.perf_counter()
        self.nodes, self.reached, self.slipped, self.opening, self.pv = 0, 0, False, None, []
        self.tt, self.history, self.scores, self.exact_done = {}, {}, {}, set()
        self.killers = [[0, 0] for _ in range(MAX_PLY + 8)]
        legal = p.legal_moves()
        if not legal:
            raise ValueError("No legal moves.")
        if self.book:
            hit = book_move(p, self.rng)
            if hit and hit[0] in legal:
                self.opening, self.value, self.pv = hit[1], 0.0, [hit[0]]
                self.elapsed_ms = (time.perf_counter() - t0) * 1000
                return hit[0]
        self.deadline = t0 + self.time_ms / 1000 if self.time_ms else None
        best, depth = legal[0], 0
        cap = self.depth or MAX_PLY
        made = len(p._undo)
        try:
            while depth < cap:
                depth += 1
                scores = self._root(p, legal, depth)
                self.scores, self.exact_done = scores, set(self.exact)
                best = max(legal, key=lambda m: scores[m])
                self.reached = depth
                legal.sort(key=lambda m: -scores[m])  # search the best first next time
                if abs(scores[best]) > MATE_BOUND or len(legal) == 1:
                    break
        except Timeout:
            while len(p._undo) > made:  # the search stopped mid-line: take its moves back
                p.unmake()
            if self.partial is not None and self.partial != best:
                best = self.partial  # the unfinished iteration already proved this move better than the old best
                self.scores = {**self.scores, best: self.partial_score}
                self.exact_done = {best}
        if self.scores and self.jitter:
            exact = {m: s for m, s in self.scores.items() if m in self.exact_done}
            noisy = {m: s + self.rng.randint(0, self.jitter) for m, s in exact.items()}
            best = max(noisy, key=noisy.__getitem__)
        self.value = float(self.scores.get(best, 0))
        self.pv = self._line(p, best)
        if self.epsilon and self.rng.random() < self.epsilon and len(legal) > 1:
            best, self.slipped = self.rng.choice(legal), True
            self.pv = [best]
        self.elapsed_ms = (time.perf_counter() - t0) * 1000
        return best

    def _root(self, p: Position, legal: list[int], depth: int) -> dict[int, int]:
        """Score every root move. The first gets a full window; the rest are first tested with a null window just
        above `floor` (the best so far minus `window`) and only searched exactly when they beat it. A move below the
        floor has only an upper bound, so it is marked inexact and never picked by the jitter or shown as a candidate."""
        scores, best = {}, -INF
        self.exact = set()
        self.partial, self.partial_score = None, -INF
        for m in legal:
            floor = best - self.window if best > -INF else -INF
            p.make(m)
            if floor == -INF:
                s = -self._search(p, depth - 1, -INF, INF, 1, True)
            else:
                s = -self._search(p, depth - 1, -floor - 1, -floor, 1, True)
                if s > floor:
                    s = -self._search(p, depth - 1, -INF, -floor, 1, True)
            p.unmake()
            scores[m] = s
            if s > floor:
                self.exact.add(m)
            if s > best:
                self.partial, self.partial_score = m, s  # deeper than the last iteration, so trusted on a timeout
            best = max(best, s)
        return scores

    def _tick(self) -> None:
        self.nodes += 1
        if self.deadline and self.nodes & 1023 == 0 and time.perf_counter() > self.deadline:
            raise Timeout

    def _search(self, p: Position, depth: int, alpha: int, beta: int, ply: int, can_null: bool) -> int:
        self._tick()
        keys, half = p.keys, p.half
        if half >= 100 or (half >= 4 and keys[-1] in keys[-half - 1:-1]):
            return 0  # a repetition inside the search is as good as a draw
        check = p.in_check()
        if check and ply < MAX_PLY:
            depth += 1
        if depth <= 0 or ply >= MAX_PLY:
            return self._quiesce(p, alpha, beta, ply)
        pv_node = beta - alpha > 1
        key = keys[-1]
        hit = self.tt.get(key)
        tt_move = 0
        if hit:
            d, s, flag, tt_move = hit
            if d >= depth and not pv_node:
                s = s - ply if s > MATE_BOUND else s + ply if s < -MATE_BOUND else s
                if flag == 0 or (flag == 1 and s >= beta) or (flag == 2 and s <= alpha):
                    return s
        static = 0 if check else self.evaluate(p)
        if self.prune and not pv_node and not check:
            if self.nmp and can_null and depth >= 3 and static >= beta and _has_pieces(p):
                p.make_null()
                s = -self._search(p, depth - 3, -beta, -beta + 1, ply + 1, False)
                p.unmake_null()
                if s >= beta:
                    return beta if s > MATE_BOUND else s
        b, ep = p.b, p.ep
        futile = self.fut and not pv_node and not check and depth <= 2 and static + 150 * depth <= alpha
        start_alpha, best, best_move, n = alpha, -INF, 0, 0
        killers = self.killers[ply]
        for m in self._ordered(p, p.pseudo_moves(), tt_move, ply):
            to = TO120[m & 63]
            capture = b[to] != 0 or (abs(b[TO120[(m >> 6) & 63]]) == PAWN and to == ep)
            quiet = not capture and m < 4096
            if not p.make(m):
                p.unmake()
                continue
            n += 1
            # whether the move gives check matters only for the pruning decisions below, so test it only then
            candidate = quiet and n > 1 and (futile or (self.lmr and depth >= 3 and not check and n > 3 and m not in killers))
            gives_check = candidate and p.in_check()
            if futile and candidate and not gives_check:
                p.unmake()
                continue
            if n == 1:
                s = -self._search(p, depth - 1, -beta, -alpha, ply + 1, True)
            else:
                r = 0
                if candidate and not futile and not gives_check:
                    r = 1 if n <= 8 else 2
                s = -self._search(p, depth - 1 - r, -alpha - 1, -alpha, ply + 1, True)
                if s > alpha and r:
                    s = -self._search(p, depth - 1, -alpha - 1, -alpha, ply + 1, True)
                if alpha < s < beta:
                    s = -self._search(p, depth - 1, -beta, -alpha, ply + 1, True)
            p.unmake()
            if s > best:
                best, best_move = s, m
            if s > alpha:
                alpha = s
            if alpha >= beta:
                if quiet:
                    if killers[0] != m:
                        killers[1], killers[0] = killers[0], m
                    self.history[m] = self.history.get(m, 0) + depth * depth
                break
        if n == 0:
            return -(MATE - ply) if check else 0
        flag = 2 if best <= start_alpha else 1 if best >= beta else 0
        stored = best + ply if best > MATE_BOUND else best - ply if best < -MATE_BOUND else best
        self.tt[key] = (depth, stored, flag, best_move)
        return best

    def _quiesce(self, p: Position, alpha: int, beta: int, ply: int) -> int:
        """Captures only (and promotions), so the evaluation is never taken in the middle of an exchange. In check
        every reply is searched, so a mate at the end of a capture sequence is seen."""
        self._tick()
        if ply < MAX_PLY + 6 and p.in_check():
            best, any_legal = -INF, False
            for m in self._ordered(p, p.pseudo_moves(), 0, ply):
                if not p.make(m):
                    p.unmake()
                    continue
                any_legal = True
                s = -self._quiesce(p, -beta, -alpha, ply + 1)
                p.unmake()
                if s > best:
                    best = s
                if s > alpha:
                    alpha = s
                if alpha >= beta:
                    break
            return best if any_legal else -(MATE - ply)
        stand = self.evaluate(p)
        if stand >= beta:
            return stand
        if stand > alpha:
            alpha = stand
        b = p.b
        for m in self._ordered(p, p.pseudo_moves(captures_only=True), 0, ply):
            victim = b[TO120[m & 63]]
            if m < 4096 and stand + VALUE[victim if victim > 0 else -victim] + 200 < alpha:
                continue  # delta pruning: even winning this piece cannot lift the score to alpha
            if not p.make(m):
                p.unmake()
                continue
            s = -self._quiesce(p, -beta, -alpha, ply + 1)
            p.unmake()
            if s >= beta:
                return s
            if s > alpha:
                alpha = s
        return alpha

    def _ordered(self, p: Position, moves: list[int], tt_move: int, ply: int) -> list[int]:
        b = p.b
        k0, k1 = self.killers[ply] if ply < len(self.killers) else (0, 0)
        hist = self.history

        def rank(m: int) -> int:
            if m == tt_move:
                return 10_000_000
            victim = b[TO120[m & 63]]
            if victim or m >= 4096:
                attacker = b[TO120[(m >> 6) & 63]]
                return 1_000_000 + 10 * VALUE[victim if victim > 0 else -victim] \
                    - VALUE[attacker if attacker > 0 else -attacker] // 10 + (VALUE[m >> 12] if m >= 4096 else 0)
            if m == k0:
                return 900_000
            if m == k1:
                return 800_000
            return hist.get(m, 0)
        return sorted(moves, key=rank, reverse=True)

    def _line(self, p: Position, first: int, length: int = 6) -> list[int]:
        """The expected continuation, read back from the transposition table."""
        line = [first]
        p.make(first)
        while len(line) < length:
            hit = self.tt.get(p.keys[-1])
            if not hit or not hit[3] or hit[3] not in p.legal_moves():
                break
            line.append(hit[3])
            p.make(hit[3])
        for _ in line:
            p.unmake()
        return line


def _has_pieces(p: Position) -> bool:
    """Does the side to move have a piece besides pawns and king? Null-move pruning is unsafe without one: in pawn
    endings passing would often be the best move, which chess does not allow (zugzwang)."""
    sign = 1 if p.turn == 0 else -1
    return any(v != OFF and PAWN < v * sign < KING for v in p.b)


_DEFAULT: Evaluator | None = None


def default_evaluator() -> Evaluator:
    """The shared evaluator (learned weights if trained, else hand-set), loaded once."""
    global _DEFAULT
    if _DEFAULT is None:
        _DEFAULT = Evaluator()
    return _DEFAULT


def evaluate(p: Position) -> int:
    return default_evaluator()(p)
