"""Chess rules on a 10x12 mailbox board (a ring of off-board cells, so moves never wrap round an edge).

Squares outside this module are numbered 0..63 (a1 = 0, h1 = 7, a8 = 56). A move is one integer:
from * 64 + to + promotion * 4096, where promotion is 0 or the piece promoted to (KNIGHT..QUEEN). Integers keep a
chess move in the same shape as a Tic-Tac-Toe cell or a Connect Four column, so history, online play and analysis
store them the same way.

Pieces are signed: positive white, negative black. `Position` is mutable with make/unmake for the engine's search;
`ChessGame` wraps it in the immutable Game interface the rest of the project uses.

Draws: stalemate, insufficient material, threefold repetition and the fifty-move rule are applied automatically (in
over-the-board chess the last two must be claimed; applying them at once keeps online games from running forever).
"""
import random
from collections.abc import Sequence
from dataclasses import dataclass, field

from app.domain.game import Game

PAWN, KNIGHT, BISHOP, ROOK, QUEEN, KING = 1, 2, 3, 4, 5, 6
OFF = 99
WHITE, BLACK = 0, 1
LETTER = {KNIGHT: "N", BISHOP: "B", ROOK: "R", QUEEN: "Q", KING: "K"}
FEN_PIECE = {"p": PAWN, "n": KNIGHT, "b": BISHOP, "r": ROOK, "q": QUEEN, "k": KING}
START_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"

KNIGHT_STEPS = (-21, -19, -12, -8, 8, 12, 19, 21)
KING_STEPS = (-11, -10, -9, -1, 1, 9, 10, 11)
DIAGONAL = (-11, -9, 9, 11)
STRAIGHT = (-10, -1, 1, 10)
SLIDES = {BISHOP: DIAGONAL, ROOK: STRAIGHT, QUEEN: DIAGONAL + STRAIGHT}


def to120(s: int) -> int:
    return 21 + (s & 7) + 10 * (s >> 3)


def to64(i: int) -> int:
    return (i - 21) % 10 + 8 * ((i - 21) // 10)


def name(s: int) -> str:
    return "abcdefgh"[s & 7] + str((s >> 3) + 1)


def encode(frm: int, to: int, promo: int = 0) -> int:
    return frm * 64 + to + promo * 4096


def decode(m: int) -> tuple[int, int, int]:
    return (m // 64) % 64, m % 64, m // 4096


def uci(m: int) -> str:
    f, t, p = decode(m)
    return name(f) + name(t) + ("nbrq"[p - KNIGHT] if p else "")


A1, E1, H1, A8, E8, H8 = (to120(s) for s in (0, 4, 7, 56, 60, 63))
TO64 = [to64(i) if 21 <= i <= 98 and 1 <= i % 10 <= 8 else -1 for i in range(120)]  # lookups beat arithmetic in the search
TO120 = [to120(s) for s in range(64)]

# Zobrist keys: each (piece, square) gets a random 64-bit number and a position's key is the XOR of its pieces',
# so a move updates the key with a few XORs instead of hashing the whole board.
_rng = random.Random(20261227)
ZP = [[_rng.getrandbits(64) for _ in range(120)] for _ in range(13)]  # index piece + 6
ZT = _rng.getrandbits(64)
ZC = [_rng.getrandbits(64) for _ in range(16)]
ZE = [_rng.getrandbits(64) for _ in range(120)]
# Castling rights left after a move touches a square: K=1, Q=2 (white), k=4, q=8 (black).
RIGHTS_KEPT = [15] * 120
RIGHTS_KEPT[A1], RIGHTS_KEPT[E1], RIGHTS_KEPT[H1] = 15 & ~2, 15 & ~3, 15 & ~1
RIGHTS_KEPT[A8], RIGHTS_KEPT[E8], RIGHTS_KEPT[H8] = 15 & ~8, 15 & ~12, 15 & ~4


class Position:
    """A chess position that can make and unmake moves in place."""

    __slots__ = ("b", "turn", "castling", "ep", "half", "full", "keys", "_undo", "kings", "z")

    def __init__(self) -> None:
        self.b = [OFF] * 120
        self.turn, self.castling, self.ep, self.half, self.full = WHITE, 0, 0, 0, 1
        self.keys: list[int] = []
        self._undo: list[tuple[int, int, int, int, int, int, int]] = []
        self.kings = [0, 0]
        self.z = 0  # Zobrist hash of the pieces alone

    # ---- setting up ----
    @classmethod
    def from_fen(cls, fen: str = START_FEN) -> "Position":
        p = cls()
        parts = fen.split()
        for i in range(64):
            p.b[to120(i)] = 0
        for r, row in enumerate(parts[0].split("/")):
            f = 0
            for ch in row:
                if ch.isdigit():
                    f += int(ch)
                    continue
                piece = FEN_PIECE[ch.lower()] * (1 if ch.isupper() else -1)
                sq = to120((7 - r) * 8 + f)
                p.b[sq] = piece
                if abs(piece) == KING:
                    p.kings[0 if piece > 0 else 1] = sq
                f += 1
        p.turn = WHITE if parts[1] == "w" else BLACK
        p.castling = sum(bit for ch, bit in (("K", 1), ("Q", 2), ("k", 4), ("q", 8)) if ch in parts[2])
        p.ep = 0 if parts[3] == "-" else to120("abcdefgh".index(parts[3][0]) + 8 * (int(parts[3][1]) - 1))
        p.half = int(parts[4]) if len(parts) > 4 else 0
        p.full = int(parts[5]) if len(parts) > 5 else 1
        p.z = 0
        for i in range(64):
            v = p.b[to120(i)]
            if v:
                p.z ^= ZP[v + 6][to120(i)]
        p.keys = [p.key()]
        return p

    @classmethod
    def start(cls) -> "Position":
        return cls.from_fen(START_FEN)

    @classmethod
    def from_moves(cls, moves: Sequence[int]) -> "Position":
        """Replay a game, refusing any move that is not legal."""
        p = cls.start()
        for m in moves:
            if m not in p.legal_moves():
                raise ValueError(f"Illegal move {m} at ply {len(p.keys)}.")
            p.make(m)
        return p

    def copy(self) -> "Position":
        q = Position.__new__(Position)
        q.b, q.turn, q.castling, q.ep, q.half, q.full = self.b[:], self.turn, self.castling, self.ep, self.half, self.full
        q.keys, q._undo, q.kings, q.z = self.keys[:], self._undo[:], self.kings[:], self.z
        return q

    def key(self) -> int:
        """Identifies the position for repetition and the search's table. The en passant square only counts when a
        pawn could actually take there, as the repetition rule says."""
        ep = self.ep
        if ep:
            sign = 1 if self.turn == WHITE else -1
            behind = ep - 10 * sign
            if self.b[behind - 1] != sign and self.b[behind + 1] != sign:
                ep = 0
        return self.z ^ (ZT if self.turn else 0) ^ ZC[self.castling] ^ (ZE[ep] if ep else 0)

    def fen(self) -> str:
        rows = []
        for r in range(7, -1, -1):
            row, empty = "", 0
            for f in range(8):
                v = self.b[to120(r * 8 + f)]
                if v == 0:
                    empty += 1
                    continue
                if empty:
                    row, empty = row + str(empty), 0
                ch = "pnbrqk"[abs(v) - 1]
                row += ch.upper() if v > 0 else ch
            rows.append(row + (str(empty) if empty else ""))
        rights = "".join(ch for ch, bit in (("K", 1), ("Q", 2), ("k", 4), ("q", 8)) if self.castling & bit) or "-"
        ep = name(to64(self.ep)) if self.ep else "-"
        return f"{'/'.join(rows)} {'w' if self.turn == WHITE else 'b'} {rights} {ep} {self.half} {self.full}"

    def board64(self) -> list[int]:
        return [self.b[to120(s)] for s in range(64)]

    # ---- attacks ----
    def attacked(self, sq: int, by: int) -> bool:
        """Is `sq` attacked by side `by`?"""
        b, sign = self.b, 1 if by == WHITE else -1
        pawn_from = -10 * sign  # a white pawn attacks upwards, so it sits below the square
        if b[sq + pawn_from - 1] == sign * PAWN or b[sq + pawn_from + 1] == sign * PAWN:
            return True
        for d in KNIGHT_STEPS:
            if b[sq + d] == sign * KNIGHT:
                return True
        for d in KING_STEPS:
            if b[sq + d] == sign * KING:
                return True
        for d in DIAGONAL:
            s = sq + d
            while b[s] == 0:
                s += d
            if b[s] == sign * BISHOP or b[s] == sign * QUEEN:
                return True
        for d in STRAIGHT:
            s = sq + d
            while b[s] == 0:
                s += d
            if b[s] == sign * ROOK or b[s] == sign * QUEEN:
                return True
        return False

    def in_check(self, side: int | None = None) -> bool:
        side = self.turn if side is None else side
        return self.attacked(self.kings[side], 1 - side)

    # ---- moves ----
    def pseudo_moves(self, captures_only: bool = False) -> list[int]:
        """Moves that follow the pieces' rules but may leave the king in check. Squares are 0..63 in the result."""
        b, out, sign = self.b, [], 1 if self.turn == WHITE else -1
        for sq in range(21, 99):
            if b[sq] == OFF:
                continue
            v = b[sq] * sign
            if v <= 0:
                continue
            f = TO64[sq] * 64
            if v == PAWN:
                up = 10 * sign
                last = (sq + up) // 10 == (9 if sign == 1 else 2)
                for d in (up - 1, up + 1):
                    t = sq + d
                    if (b[t] != OFF and b[t] * sign < 0) or t == self.ep:
                        if last:
                            out.extend(f + TO64[t] + 4096 * p for p in (QUEEN, KNIGHT, ROOK, BISHOP))
                        else:
                            out.append(f + TO64[t])
                if b[sq + up] == 0 and (not captures_only or last):
                    if last:
                        out.extend(f + TO64[sq + up] + 4096 * p for p in (QUEEN, KNIGHT, ROOK, BISHOP))
                    else:
                        out.append(f + TO64[sq + up])
                        start = (sq // 10) == (3 if sign == 1 else 8)
                        if start and b[sq + 2 * up] == 0 and not captures_only:
                            out.append(f + TO64[sq + 2 * up])
            elif v == KNIGHT or v == KING:
                for d in KNIGHT_STEPS if v == KNIGHT else KING_STEPS:
                    t = sq + d
                    x = b[t]
                    if x == OFF or x * sign > 0 or (captures_only and x == 0):
                        continue
                    out.append(f + TO64[t])
                if v == KING and not captures_only:
                    out.extend(self._castles(sq, sign))
            else:
                for d in SLIDES[v]:
                    t = sq + d
                    while b[t] == 0:
                        if not captures_only:
                            out.append(f + TO64[t])
                        t += d
                    if b[t] != OFF and b[t] * sign < 0:
                        out.append(f + TO64[t])
        return out

    def _castles(self, sq: int, sign: int) -> list[int]:
        b, enemy, out = self.b, 1 - self.turn, []
        kside, qside = (1, 2) if sign == 1 else (4, 8)
        home = E1 if sign == 1 else E8
        if sq != home or not self.castling & (kside | qside) or self.attacked(sq, enemy):
            return out
        if self.castling & kside and b[sq + 1] == 0 and b[sq + 2] == 0 and b[sq + 3] == sign * ROOK \
                and not self.attacked(sq + 1, enemy) and not self.attacked(sq + 2, enemy):
            out.append(encode(to64(sq), to64(sq + 2)))
        if self.castling & qside and b[sq - 1] == 0 and b[sq - 2] == 0 and b[sq - 3] == 0 and b[sq - 4] == sign * ROOK \
                and not self.attacked(sq - 1, enemy) and not self.attacked(sq - 2, enemy):
            out.append(encode(to64(sq), to64(sq - 2)))
        return out

    def make(self, m: int) -> bool:
        """Play a pseudo-legal move. Returns False (and leaves the move made) if it leaves the mover's king in check;
        the caller must then unmake it."""
        fr, to, promo, b = TO120[(m >> 6) & 63], TO120[m & 63], m >> 12, self.b
        piece, captured = b[fr], b[to]
        z = self.z
        sign = 1 if piece > 0 else -1
        kind = abs(piece)
        extra = 0  # en passant: the captured pawn's square; castling: the rook's start square (negative)
        if kind == PAWN and to == self.ep:
            extra = to - 10 * sign
            captured = b[extra]
            b[extra] = 0
            z ^= ZP[captured + 6][extra]
        else:
            if captured:
                z ^= ZP[captured + 6][to]
            if kind == KING and abs(to - fr) == 2:
                rook_from, rook_to = (fr + 3, fr + 1) if to > fr else (fr - 4, fr - 1)
                b[rook_to], b[rook_from] = b[rook_from], 0
                z ^= ZP[sign * ROOK + 6][rook_from] ^ ZP[sign * ROOK + 6][rook_to]
                extra = -rook_from
        self._undo.append((m, captured, self.castling, self.ep, self.half, extra, self.z))
        placed = sign * promo if promo else piece
        b[to], b[fr] = placed, 0
        self.z = z ^ ZP[piece + 6][fr] ^ ZP[placed + 6][to]
        if kind == KING:
            self.kings[self.turn] = to
        self.castling &= RIGHTS_KEPT[fr] & RIGHTS_KEPT[to]
        self.ep = fr + 10 * sign if kind == PAWN and abs(to - fr) == 20 else 0
        self.half = 0 if kind == PAWN or captured else self.half + 1
        if self.turn == BLACK:
            self.full += 1
        mover = self.turn
        self.turn = 1 - self.turn
        self.keys.append(self.key())
        return not self.attacked(self.kings[mover], self.turn)

    def make_null(self) -> None:
        """Pass the move (not legal in chess; the engine's null-move pruning uses it). Undo with `unmake`."""
        self._undo.append((0, 0, self.castling, self.ep, self.half, 0, self.z))
        self.ep, self.half, self.turn = 0, self.half + 1, 1 - self.turn
        self.keys.append(self.key())

    def unmake_null(self) -> None:
        self.unmake()

    def unmake(self) -> None:
        m, captured, self.castling, self.ep, self.half, extra, self.z = self._undo.pop()
        self.keys.pop()
        if m == 0:  # a null move (a1-a1 is never a real move)
            self.turn = 1 - self.turn
            return
        self.turn = 1 - self.turn
        if self.turn == BLACK:
            self.full -= 1
        fr, to, promo, b = TO120[(m >> 6) & 63], TO120[m & 63], m >> 12, self.b
        piece = b[to]
        sign = 1 if piece > 0 else -1
        b[fr] = sign * PAWN if promo else piece
        if abs(piece) == KING:
            self.kings[self.turn] = fr
        if extra > 0:  # en passant
            b[to], b[extra] = 0, captured
        else:
            b[to] = captured
            if extra < 0:  # castling: put the rook back
                rook_from = -extra
                rook_to = fr + 1 if to > fr else fr - 1
                b[rook_from], b[rook_to] = b[rook_to], 0

    def legal_moves(self) -> list[int]:
        out = []
        for m in self.pseudo_moves():
            if self.make(m):
                out.append(m)
            self.unmake()
        return out

    # ---- results ----
    def insufficient(self) -> bool:
        """Neither side can possibly mate: kings alone, or a single minor piece, or bishops all on one colour."""
        minors: list[tuple[int, int]] = []
        for i in range(64):
            v = self.b[to120(i)]
            kind = abs(v)
            if kind in (PAWN, ROOK, QUEEN):
                return False
            if kind in (KNIGHT, BISHOP):
                minors.append((kind, ((i & 7) + (i >> 3)) & 1))
        if len(minors) <= 1:
            return True
        return all(k == BISHOP for k, _ in minors) and len({c for _, c in minors}) == 1

    def repetitions(self) -> int:
        return self.keys.count(self.keys[-1])

    def outcome(self) -> tuple[str, int | None] | None:
        """None while the game goes on, else (reason, winner side or None for a draw)."""
        if not self.legal_moves():
            return ("checkmate", 1 - self.turn) if self.in_check() else ("stalemate", None)
        if self.insufficient():
            return ("material", None)
        if self.repetitions() >= 3:
            return ("repetition", None)
        if self.half >= 100:
            return ("fifty", None)
        return None

    # ---- notation ----
    def san(self, m: int, legal: list[int] | None = None) -> str:
        """Standard algebraic notation for a legal move in this position, with + or #."""
        legal = self.legal_moves() if legal is None else legal
        f, t, promo = decode(m)
        piece = abs(self.b[to120(f)])
        capture = self.b[to120(t)] != 0 or (piece == PAWN and to120(t) == self.ep)
        if piece == KING and abs(t - f) == 2:
            s = "O-O" if t > f else "O-O-O"
        elif piece == PAWN:
            s = (name(f)[0] + "x" if capture else "") + name(t) + ("=" + LETTER[promo] if promo else "")
        else:
            rivals = [o for o in legal if o != m and decode(o)[1] == t and abs(self.b[to120(decode(o)[0])]) == piece]
            dis = ""
            if rivals:
                files = {decode(o)[0] & 7 for o in rivals}
                ranks = {decode(o)[0] >> 3 for o in rivals}
                dis = name(f)[0] if (f & 7) not in files else name(f)[1] if (f >> 3) not in ranks else name(f)
            s = LETTER[piece] + dis + ("x" if capture else "") + name(t)
        self.make(m)
        if self.in_check():
            s += "#" if not self.legal_moves() else "+"
        self.unmake()
        return s


def perft(p: Position, depth: int) -> int:
    """Count the leaf positions `depth` moves ahead: the standard test for a move generator."""
    if depth == 0:
        return 1
    n = 0
    for m in p.pseudo_moves():
        if p.make(m):
            n += perft(p, depth - 1)
        p.unmake()
    return n


@dataclass(frozen=True)
class ChessState:
    """An immutable view for the Game interface: the moves so far and the position they lead to."""
    moves: tuple[int, ...] = ()
    pos: Position = field(default_factory=Position.start, compare=False, repr=False)


class ChessGame(Game[ChessState, int]):
    """Player 0 is white and moves first."""

    def initial_state(self) -> ChessState:
        return ChessState()

    def to_play(self, state: ChessState) -> int:
        return state.pos.turn

    def legal_moves(self, state: ChessState) -> Sequence[int]:
        return [] if state.pos.outcome() else state.pos.legal_moves()

    def apply(self, state: ChessState, move: int) -> ChessState:
        p = state.pos.copy()
        if not p.make(move):
            raise ValueError("Illegal move.")
        return ChessState((*state.moves, move), p)

    def is_terminal(self, state: ChessState) -> bool:
        return state.pos.outcome() is not None

    def utility(self, state: ChessState, player: int) -> float:
        out = state.pos.outcome()
        if out is None or out[1] is None:
            return 0.0
        return 1.0 if out[1] == player else -1.0
