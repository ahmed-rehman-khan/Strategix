"""A chess engine: iterative-deepening alpha-beta with a transposition table, quiescence search on captures,
move ordering (best move from the table, then captures by most valuable victim / least valuable attacker, then
killer moves) and a check extension.

The evaluation is material plus piece-square tables (where each piece likes to stand), with the king's table
switching from "stay sheltered" to "come to the centre" as pieces come off. Scores are centipawns from the side to
move's point of view; a mate scores close to MATE.
"""
import random
import time

from app.domain.agent import Agent, SearchBudget
from app.domain.game import Game
from app.domain.games.chess import (BISHOP, KING, KNIGHT, PAWN, QUEEN, ROOK, ChessState, Position, decode, to64, to120)

MATE = 100_000
INF = 10 ** 9
VALUE = {PAWN: 100, KNIGHT: 320, BISHOP: 330, ROOK: 500, QUEEN: 900, KING: 0}
PHASE = {KNIGHT: 1, BISHOP: 1, ROOK: 2, QUEEN: 4}  # 24 at the start, 0 with only kings and pawns

# Piece-square tables for white, a8..h8 first (as printed); black uses the mirror image.
_T = {
    PAWN: [0, 0, 0, 0, 0, 0, 0, 0, 50, 50, 50, 50, 50, 50, 50, 50, 10, 10, 20, 30, 30, 20, 10, 10, 5, 5, 10, 25, 25, 10, 5, 5,
           0, 0, 0, 20, 20, 0, 0, 0, 5, -5, -10, 0, 0, -10, -5, 5, 5, 10, 10, -20, -20, 10, 10, 5, 0, 0, 0, 0, 0, 0, 0, 0],
    KNIGHT: [-50, -40, -30, -30, -30, -30, -40, -50, -40, -20, 0, 0, 0, 0, -20, -40, -30, 0, 10, 15, 15, 10, 0, -30,
             -30, 5, 15, 20, 20, 15, 5, -30, -30, 0, 15, 20, 20, 15, 0, -30, -30, 5, 10, 15, 15, 10, 5, -30,
             -40, -20, 0, 5, 5, 0, -20, -40, -50, -40, -30, -30, -30, -30, -40, -50],
    BISHOP: [-20, -10, -10, -10, -10, -10, -10, -20, -10, 0, 0, 0, 0, 0, 0, -10, -10, 0, 5, 10, 10, 5, 0, -10,
             -10, 5, 5, 10, 10, 5, 5, -10, -10, 0, 10, 10, 10, 10, 0, -10, -10, 10, 10, 10, 10, 10, 10, -10,
             -10, 5, 0, 0, 0, 0, 5, -10, -20, -10, -10, -10, -10, -10, -10, -20],
    ROOK: [0, 0, 0, 0, 0, 0, 0, 0, 5, 10, 10, 10, 10, 10, 10, 5, -5, 0, 0, 0, 0, 0, 0, -5, -5, 0, 0, 0, 0, 0, 0, -5,
           -5, 0, 0, 0, 0, 0, 0, -5, -5, 0, 0, 0, 0, 0, 0, -5, -5, 0, 0, 0, 0, 0, 0, -5, 0, 0, 0, 5, 5, 0, 0, 0],
    QUEEN: [-20, -10, -10, -5, -5, -10, -10, -20, -10, 0, 0, 0, 0, 0, 0, -10, -10, 0, 5, 5, 5, 5, 0, -10, -5, 0, 5, 5, 5, 5, 0, -5,
            0, 0, 5, 5, 5, 5, 0, -5, -10, 5, 5, 5, 5, 5, 0, -10, -10, 0, 5, 0, 0, 0, 0, -10, -20, -10, -10, -5, -5, -10, -10, -20],
    KING: [-30, -40, -40, -50, -50, -40, -40, -30, -30, -40, -40, -50, -50, -40, -40, -30, -30, -40, -40, -50, -50, -40, -40, -30,
           -30, -40, -40, -50, -50, -40, -40, -30, -20, -30, -30, -40, -40, -30, -30, -20, -10, -20, -20, -20, -20, -20, -20, -10,
           20, 20, 0, 0, 0, 0, 20, 20, 20, 30, 10, 0, 0, 10, 30, 20],
}
_KING_END = [-50, -40, -30, -20, -20, -30, -40, -50, -30, -20, -10, 0, 0, -10, -20, -30, -30, -10, 20, 30, 30, 20, -10, -30,
             -30, -10, 30, 40, 40, 30, -10, -30, -30, -10, 30, 40, 40, 30, -10, -30, -30, -10, 20, 30, 30, 20, -10, -30,
             -30, -30, 0, 0, 0, 0, -30, -30, -50, -30, -30, -30, -30, -30, -30, -50]


def _by_square(table: list[int]) -> tuple[list[int], list[int]]:
    """Index the printed table by 120-square for white and black."""
    white, black = [0] * 120, [0] * 120
    for s in range(64):
        r, f = s >> 3, s & 7
        white[to120(s)] = table[(7 - r) * 8 + f]
        black[to120(s)] = table[r * 8 + f]
    return white, black


PST = {k: _by_square(v) for k, v in _T.items()}
KING_END = _by_square(_KING_END)
SQUARES = [to120(s) for s in range(64)]


def evaluate(p: Position) -> int:
    """Material and placement, in centipawns for the side to move."""
    b, score, phase = p.b, 0, 0
    kings = []
    for sq in SQUARES:
        v = b[sq]
        if v == 0:
            continue
        kind = v if v > 0 else -v
        side = 0 if v > 0 else 1
        if kind == KING:
            kings.append((sq, side))
            continue
        phase += PHASE.get(kind, 0)
        s = VALUE[kind] + PST[kind][side][sq]
        score += s if side == 0 else -s
    mid = min(phase, 24)
    for sq, side in kings:
        s = (PST[KING][side][sq] * mid + KING_END[side][sq] * (24 - mid)) // 24
        score += s if side == 0 else -s
    if phase <= 6 and abs(score) > 300 and len(kings) == 2:
        score += _mop_up(kings, 1 if score > 0 else -1)
    return score if p.turn == 0 else -score


def _mop_up(kings: list[tuple[int, int]], winner_sign: int) -> int:
    """With a winning material edge in the endgame, drive the losing king to the edge and bring our king close:
    the plan every mating technique needs and a shallow search cannot see on its own."""
    pos = {side: (to64(sq) & 7, to64(sq) >> 3) for sq, side in kings}
    loser = pos[1 if winner_sign > 0 else 0]
    centre = max(3 - loser[0], loser[0] - 4) + max(3 - loser[1], loser[1] - 4)
    apart = abs(pos[0][0] - pos[1][0]) + abs(pos[0][1] - pos[1][1])
    return winner_sign * (10 * centre + 4 * (14 - apart))


class Timeout(Exception):
    pass


class ChessAgent(Agent[ChessState, int]):
    """`depth` caps the search (None: as deep as `time_ms` allows); `epsilon` is the chance of a deliberate slip
    (a random legal move), which is how the easier levels lose; `jitter` adds a few centipawns of noise at the root
    so equal moves vary between games."""

    name = "chess-search"

    def __init__(self, depth: int | None = 3, time_ms: int | None = None, epsilon: float = 0.0, jitter: int = 0,
                 rng: random.Random | None = None) -> None:
        self.depth, self.time_ms, self.epsilon, self.jitter = depth, time_ms, epsilon, jitter
        self.window = max(jitter, 1)  # root moves this close to the best get exact scores
        self.exact: set[int] = set()
        self.rng = rng or random.Random()
        self.nodes = self.reached = 0
        self.value = 0.0
        self.elapsed_ms = 0.0
        self.slipped = False
        self.tt: dict[int, tuple[int, int, int, int]] = {}  # key -> (depth, score, flag, move); flag 0 exact, 1 lower, 2 upper
        self.killers: dict[int, list[int]] = {}
        self.scores: dict[int, int] = {}  # root move -> score from the last finished iteration

    def choose_move(self, game: Game[ChessState, int], state: ChessState, budget: SearchBudget | None = None) -> int:
        return self.best(state.pos.copy())

    def best(self, p: Position) -> int:
        t0 = time.perf_counter()
        self.nodes, self.slipped, self.tt, self.killers, self.scores = 0, False, {}, {}, {}
        self.exact_done: set[int] = set()
        legal = p.legal_moves()
        if not legal:
            raise ValueError("No legal moves.")
        self.deadline = t0 + self.time_ms / 1000 if self.time_ms else None
        best, depth = legal[0], 0
        cap = self.depth or 64
        made = len(p._undo)
        try:
            while depth < cap:
                depth += 1
                scores = self._root(p, legal, depth)
                self.scores, self.exact_done = scores, set(self.exact)
                best = max(legal, key=lambda m: scores[m])
                self.reached = depth
                legal.sort(key=lambda m: -scores[m])  # search the best first next time
                if abs(scores[best]) > MATE - 100:
                    break
        except Timeout:
            while len(p._undo) > made:  # the search stopped mid-line: take its moves back
                p.unmake()
        if self.scores and self.jitter:
            exact = {m: s for m, s in self.scores.items() if m in self.exact_done}
            noisy = {m: s + self.rng.randint(0, self.jitter) for m, s in exact.items()}
            best = max(noisy, key=noisy.__getitem__)
        self.value = float(self.scores.get(best, 0))
        if self.epsilon and self.rng.random() < self.epsilon and len(legal) > 1:
            best, self.slipped = self.rng.choice(legal), True
        self.elapsed_ms = (time.perf_counter() - t0) * 1000
        return best

    def _root(self, p: Position, legal: list[int], depth: int) -> dict[int, int]:
        """Score every root move. Moves within `window` of the best so far get exact scores; a move that falls
        below that gets only an upper bound (alpha-beta stops once it is shown to be worse), so it is marked
        inexact and never picked by the jitter or shown as a candidate."""
        scores, best = {}, -INF
        self.exact = set()
        for m in legal:
            floor = best - self.window if best > -INF else -INF
            p.make(m)
            s = -self._search(p, depth - 1, -INF, -floor, 1)
            p.unmake()
            scores[m] = s
            if s > floor:
                self.exact.add(m)
            best = max(best, s)
        return scores

    def _tick(self) -> None:
        self.nodes += 1
        if self.deadline and self.nodes & 1023 == 0 and time.perf_counter() > self.deadline:
            raise Timeout

    def _search(self, p: Position, depth: int, alpha: int, beta: int, ply: int) -> int:
        self._tick()
        if p.half >= 100 or p.keys.count(p.keys[-1]) >= 2:
            return 0  # a repetition inside the search is as good as a draw
        check = p.in_check()
        if check and ply < 40:
            depth += 1
        if depth <= 0:
            return self._quiesce(p, alpha, beta, ply)
        key = p.keys[-1]
        hit = self.tt.get(key)
        tt_move = 0
        if hit:
            d, s, flag, tt_move = hit
            if d >= depth:
                if flag == 0 or (flag == 1 and s >= beta) or (flag == 2 and s <= alpha):
                    return s
        start_alpha, best, best_move, any_legal = alpha, -INF, 0, False
        for m in self._ordered(p, p.pseudo_moves(), tt_move, ply):
            if not p.make(m):
                p.unmake()
                continue
            any_legal = True
            s = -self._search(p, depth - 1, -beta, -alpha, ply + 1)
            p.unmake()
            if s > best:
                best, best_move = s, m
            if s > alpha:
                alpha = s
            if alpha >= beta:
                if not self._is_capture(p, m):
                    k = self.killers.setdefault(ply, [])
                    if m not in k:
                        k.insert(0, m)
                        del k[2:]
                break
        if not any_legal:
            return -(MATE - ply) if check else 0
        flag = 2 if best <= start_alpha else 1 if best >= beta else 0
        self.tt[key] = (depth, best, flag, best_move)
        return best

    def _quiesce(self, p: Position, alpha: int, beta: int, ply: int) -> int:
        self._tick()
        stand = evaluate(p)
        if stand >= beta:
            return stand
        alpha = max(alpha, stand)
        for m in self._ordered(p, p.pseudo_moves(captures_only=True), 0, ply):
            if not p.make(m):
                p.unmake()
                continue
            s = -self._quiesce(p, -beta, -alpha, ply + 1)
            p.unmake()
            if s >= beta:
                return s
            alpha = max(alpha, s)
        return alpha

    @staticmethod
    def _is_capture(p: Position, m: int) -> bool:
        return p.b[to120(m % 64)] != 0

    def _ordered(self, p: Position, moves: list[int], tt_move: int, ply: int) -> list[int]:
        b, killers = p.b, self.killers.get(ply, [])

        def rank(m: int) -> int:
            if m == tt_move:
                return 1_000_000
            f, t, promo = decode(m)
            victim = b[to120(t)]
            if victim or promo:
                return 100_000 + 10 * VALUE.get(abs(victim), 0) - VALUE[abs(b[to120(f)])] // 10 + VALUE.get(promo, 0)
            return 50_000 if m in killers else 0
        return sorted(moves, key=rank, reverse=True)
