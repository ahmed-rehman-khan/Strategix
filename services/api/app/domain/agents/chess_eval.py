"""The chess evaluation: how good a position looks without searching further, in centipawns.

It is a weighted sum of features, each counted for white minus black:
  material (5 piece kinds), bishop pair, doubled / isolated / passed pawns (plus how far passed pawns have run),
  rooks on open and half-open files, pawns sheltering the king, and a bonus for the side to move,
plus fixed piece-square tables (where each piece likes to stand). Every feature has a middlegame and an endgame
weight, blended by how much material is left (the "phase"), so a passed pawn can matter more as pieces come off.

Because the evaluation is linear in its weights, the weights can be learned: app/training/chess_tune.py fits them
to the results of engine games with logistic regression ("Texel tuning") and writes app/models/chess_eval.json. The
hand-set weights below are used when that file is missing, and are kept so the two can be compared.
"""
import json
from pathlib import Path

from app.domain.games.chess import BISHOP, KING, KNIGHT, PAWN, QUEEN, ROOK, Position, to64, to120

MODEL_PATH = Path(__file__).resolve().parents[2] / "models" / "chess_eval.json"
FEATURES = ["pawn", "knight", "bishop", "rook", "queen", "bishop_pair", "doubled_pawn", "isolated_pawn", "passed_pawn",
            "passed_advance", "rook_open_file", "rook_half_open", "king_shield", "tempo"]
LABELS = {
    "pawn": "Pawn", "knight": "Knight", "bishop": "Bishop", "rook": "Rook", "queen": "Queen",
    "bishop_pair": "Bishop pair", "doubled_pawn": "Doubled pawn", "isolated_pawn": "Isolated pawn",
    "passed_pawn": "Passed pawn", "passed_advance": "Passed pawn, per rank advanced", "rook_open_file": "Rook on an open file",
    "rook_half_open": "Rook on a half-open file", "king_shield": "Pawn sheltering the king", "tempo": "Side to move",
}
# (middlegame, endgame) weights in centipawns, set by hand from common chess-programming values.
HAND: dict[str, tuple[float, float]] = {
    "pawn": (82, 94), "knight": (337, 281), "bishop": (365, 297), "rook": (477, 512), "queen": (1025, 936),
    "bishop_pair": (30, 50), "doubled_pawn": (-10, -25), "isolated_pawn": (-10, -15), "passed_pawn": (5, 20),
    "passed_advance": (5, 15), "rook_open_file": (25, 10), "rook_half_open": (12, 6), "king_shield": (10, 0), "tempo": (10, 5),
}
PHASE = {KNIGHT: 1, BISHOP: 1, ROOK: 2, QUEEN: 4}  # 24 at the start, 0 with only kings and pawns
KIND_FEATURE = {PAWN: "pawn", KNIGHT: "knight", BISHOP: "bishop", ROOK: "rook", QUEEN: "queen"}

# Piece-square tables for white, a8..h8 first (as printed); black uses the mirror image. Not tuned.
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
    white, black = [0] * 120, [0] * 120
    for s in range(64):
        r, f = s >> 3, s & 7
        white[to120(s)] = table[(7 - r) * 8 + f]
        black[to120(s)] = table[r * 8 + f]
    return white, black


PST = {k: _by_square(v) for k, v in _T.items()}
KING_END = _by_square(_KING_END)
SQUARES = [to120(s) for s in range(64)]
FILE = [-1] * 120
RANK = [-1] * 120  # 0..7 from white's side
for _s in range(64):
    FILE[to120(_s)], RANK[to120(_s)] = _s & 7, _s >> 3


def load_weights() -> tuple[dict[str, tuple[float, float]], str]:
    """The learned weights if they have been trained and passed their benchmark (the model file says "use"), else
    the hand-set ones. Returns (weights, source)."""
    try:
        spec = json.loads(MODEL_PATH.read_text(encoding="utf-8"))
        if not spec.get("use"):
            return dict(HAND), "hand"
        return {k: (float(v[0]), float(v[1])) for k, v in spec["weights"].items()}, "learned"
    except (OSError, ValueError, KeyError):
        return dict(HAND), "hand"


def features(p: Position) -> tuple[dict[str, float], int, int]:
    """(feature counts white minus black, phase 0..24, fixed piece-square score for white). Used by training and tests;
    `Evaluator.__call__` computes the same sum faster."""
    b = p.b
    count = dict.fromkeys(FEATURES, 0.0)
    pawns: list[list[int]] = [[0] * 8, [0] * 8]
    pawn_list: list[list[tuple[int, int]]] = [[], []]
    bishops, rooks, kings, phase, pst_mg, king_sq = [0, 0], [[], []], [0, 0], 0, 0, [0, 0]
    for sq in SQUARES:
        v = b[sq]
        if v == 0:
            continue
        kind, side = (v, 0) if v > 0 else (-v, 1)
        sign = 1 if side == 0 else -1
        if kind == KING:
            king_sq[side] = sq
            kings[side] = 1
            continue
        count[KIND_FEATURE[kind]] += sign
        phase += PHASE.get(kind, 0)
        pst_mg += sign * PST[kind][side][sq]
        if kind == PAWN:
            pawns[side][FILE[sq]] += 1
            pawn_list[side].append((FILE[sq], RANK[sq]))
        elif kind == BISHOP:
            bishops[side] += 1
        elif kind == ROOK:
            rooks[side].append(FILE[sq])
    _structure(count, pawns, pawn_list, bishops, rooks, king_sq, b)
    count["tempo"] = 1.0 if p.turn == 0 else -1.0
    phase = min(phase, 24)
    king = 0
    for side in (0, 1):
        sq = king_sq[side]
        s = (PST[KING][side][sq] * phase + KING_END[side][sq] * (24 - phase)) // 24
        king += s if side == 0 else -s
    return count, phase, pst_mg + king


def _structure(count: dict[str, float], pawns: list[list[int]], pawn_list: list[list[tuple[int, int]]], bishops: list[int],
               rooks: list[list[int]], king_sq: list[int], b: list[int]) -> None:
    for side in (0, 1):
        sign = 1 if side == 0 else -1
        mine, theirs = pawns[side], pawns[1 - side]
        if bishops[side] >= 2:
            count["bishop_pair"] += sign
        for f in range(8):
            if mine[f] > 1:
                count["doubled_pawn"] += sign * (mine[f] - 1)
        for f, r in pawn_list[side]:
            if (f == 0 or mine[f - 1] == 0) and (f == 7 or mine[f + 1] == 0):
                count["isolated_pawn"] += sign
            if _passed(f, r, side, pawn_list[1 - side]):
                count["passed_pawn"] += sign
                count["passed_advance"] += sign * ((r - 1) if side == 0 else (6 - r))
        for f in rooks[side]:
            if mine[f] == 0:
                count["rook_open_file" if theirs[f] == 0 else "rook_half_open"] += sign
        ks = king_sq[side]
        if ks:
            ahead = 10 if side == 0 else -10
            pawn = PAWN * sign
            count["king_shield"] += sign * sum(1 for d in (-1, 0, 1) for step in (1, 2) if b[ks + d + ahead * step] == pawn)


def _passed(f: int, r: int, side: int, enemy: list[tuple[int, int]]) -> bool:
    for ef, er in enemy:
        if abs(ef - f) <= 1 and (er > r if side == 0 else er < r):
            return False
    return True


def linear_score(p: Position, weights: dict[str, tuple[float, float]]) -> float:
    """The evaluation as the plain weighted sum of `features()`, for white, before the endgame mop-up term. This is
    the formula the training fits; `Evaluator` must agree with it."""
    count, phase, fixed = features(p)
    return fixed + sum(c * (weights[k][0] * phase + weights[k][1] * (24 - phase)) / 24 for k, c in count.items())


PAWN_TERMS = ("doubled_pawn", "isolated_pawn", "passed_pawn", "passed_advance")


def _pawn_terms(white: list[tuple[int, int]], black: list[tuple[int, int]]) -> dict[str, float]:
    """Doubled, isolated and passed pawns, white minus black, from the two pawn lists."""
    count = dict.fromkeys(PAWN_TERMS, 0.0)
    files = [[0] * 8, [0] * 8]
    for f, _ in white:
        files[0][f] += 1
    for f, _ in black:
        files[1][f] += 1
    for side, mine, enemy in ((0, white, black), (1, black, white)):
        sign = 1 if side == 0 else -1
        fl = files[side]
        for f in range(8):
            if fl[f] > 1:
                count["doubled_pawn"] += sign * (fl[f] - 1)
        for f, r in mine:
            if (f == 0 or fl[f - 1] == 0) and (f == 7 or fl[f + 1] == 0):
                count["isolated_pawn"] += sign
            if _passed(f, r, side, enemy):
                count["passed_pawn"] += sign
                count["passed_advance"] += sign * ((r - 1) if side == 0 else (6 - r))
    return count


class Evaluator:
    """Scores positions with a given set of weights. Call it with a position: centipawns for the side to move.

    The same sum as `features()` with the weights applied (a test checks they agree), computed faster: material and
    piece-square values are looked up per piece, and the pawn-structure terms are cached by pawn layout, which
    rarely changes inside a search."""

    def __init__(self, weights: dict[str, tuple[float, float]] | None = None, source: str | None = None) -> None:
        if weights is None:
            weights, source = load_weights()
        self.weights, self.source = weights, source or "custom"
        self.mg = {k: v[0] for k, v in weights.items()}
        self.eg = {k: v[1] for k, v in weights.items()}
        self.mat_mg = [0.0] * 7
        self.mat_eg = [0.0] * 7
        for kind, name in KIND_FEATURE.items():
            self.mat_mg[kind], self.mat_eg[kind] = weights[name]
        self.pawn_cache: dict[tuple[tuple[int, int], ...], tuple[float, float]] = {}

    def __call__(self, p: Position) -> int:
        b = p.b
        mg_sum = eg_sum = 0.0
        fixed = phase = 0
        wp: list[tuple[int, int]] = []
        bp: list[tuple[int, int]] = []
        wfiles, bfiles = [0] * 8, [0] * 8
        wb = bb = 0
        wr: list[int] = []
        br: list[int] = []
        mat_mg, mat_eg = self.mat_mg, self.mat_eg
        for sq in SQUARES:
            v = b[sq]
            if v == 0:
                continue
            if v > 0:
                if v == KING:
                    continue
                mg_sum += mat_mg[v]
                eg_sum += mat_eg[v]
                fixed += PST[v][0][sq]
                if v == PAWN:
                    wp.append((FILE[sq], RANK[sq]))
                    wfiles[FILE[sq]] += 1
                else:
                    phase += PHASE[v]
                    if v == BISHOP:
                        wb += 1
                    elif v == ROOK:
                        wr.append(FILE[sq])
            else:
                v = -v
                if v == KING:
                    continue
                mg_sum -= mat_mg[v]
                eg_sum -= mat_eg[v]
                fixed -= PST[v][1][sq]
                if v == PAWN:
                    bp.append((FILE[sq], RANK[sq]))
                    bfiles[FILE[sq]] += 1
                else:
                    phase += PHASE[v]
                    if v == BISHOP:
                        bb += 1
                    elif v == ROOK:
                        br.append(FILE[sq])
        mg, eg = self.mg, self.eg
        key = (*wp, (9, 9), *bp)
        cached = self.pawn_cache.get(key)
        if cached is None:
            terms = _pawn_terms(wp, bp)
            cached = (sum(c * mg[k] for k, c in terms.items()), sum(c * eg[k] for k, c in terms.items()))
            if len(self.pawn_cache) > 200_000:
                self.pawn_cache.clear()
            self.pawn_cache[key] = cached
        mg_sum += cached[0]
        eg_sum += cached[1]
        pair = (wb >= 2) - (bb >= 2)
        if pair:
            mg_sum += pair * mg["bishop_pair"]
            eg_sum += pair * eg["bishop_pair"]
        for files, own, theirs, sign in ((wr, wfiles, bfiles, 1), (br, bfiles, wfiles, -1)):
            for f in files:
                if own[f] == 0:
                    k = "rook_open_file" if theirs[f] == 0 else "rook_half_open"
                    mg_sum += sign * mg[k]
                    eg_sum += sign * eg[k]
        shield = 0
        for side, ahead, pawn in ((0, 10, PAWN), (1, -10, -PAWN)):
            ks = p.kings[side]
            n = 0
            for d in (-1, 0, 1):
                if b[ks + d + ahead] == pawn:
                    n += 1
                if b[ks + d + 2 * ahead] == pawn:
                    n += 1
            shield += n if side == 0 else -n
        if shield:
            mg_sum += shield * mg["king_shield"]
            eg_sum += shield * eg["king_shield"]
        tempo = 1 if p.turn == 0 else -1
        mg_sum += tempo * mg["tempo"]
        eg_sum += tempo * eg["tempo"]
        phase = min(phase, 24)
        for side in (0, 1):
            sq = p.kings[side]
            k = (PST[KING][side][sq] * phase + KING_END[side][sq] * (24 - phase)) // 24
            fixed += k if side == 0 else -k
        score = fixed + (mg_sum * phase + eg_sum * (24 - phase)) / 24
        if phase <= 6 and abs(score) > 300 and (len(wr) + len(br) + wb + bb or _has_minor_or_queen(b)):
            score += _mop_up(p, 1 if score > 0 else -1)
        s = int(score)
        return s if p.turn == 0 else -s


def _has_minor_or_queen(b: list[int]) -> bool:
    return any(v in (KNIGHT, -KNIGHT, QUEEN, -QUEEN) for v in b)


def _mop_up(p: Position, winner_sign: int) -> int:
    """With a winning piece edge in the endgame, drive the losing king to the edge and bring our king close: the plan
    every mating technique needs and a shallow search cannot see on its own."""
    w, k = to64(p.kings[0]), to64(p.kings[1])
    pos = {0: (w & 7, w >> 3), 1: (k & 7, k >> 3)}
    loser = pos[1 if winner_sign > 0 else 0]
    centre = max(3 - loser[0], loser[0] - 4) + max(3 - loser[1], loser[1] - 4)
    apart = abs(pos[0][0] - pos[1][0]) + abs(pos[0][1] - pos[1][1])
    return winner_sign * (10 * centre + 4 * (14 - apart))
