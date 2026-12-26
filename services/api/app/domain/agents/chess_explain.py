"""Plain-language facts about a chess move, read off the board: what it captures, attacks, defends or escapes, and
what kind of move it is. The engine chooses moves by searching; these facts only describe the result, so the
explanation always matches what is on the board (and the LLM coach can be given them as its only source)."""
from app.domain.games.chess import BISHOP, KING, KNIGHT, PAWN, QUEEN, ROOK, TO64, TO120, Position, name

PIECE = {PAWN: "pawn", KNIGHT: "knight", BISHOP: "bishop", ROOK: "rook", QUEEN: "queen", KING: "king"}
WORTH = {PAWN: 1, KNIGHT: 3, BISHOP: 3, ROOK: 5, QUEEN: 9, KING: 100}
KNIGHT_STEPS = (-21, -19, -12, -8, 8, 12, 19, 21)
KING_STEPS = (-11, -10, -9, -1, 1, 9, 10, 11)
SLIDES = {BISHOP: (-11, -9, 9, 11), ROOK: (-10, -1, 1, 10), QUEEN: (-11, -9, 9, 11, -10, -1, 1, 10)}


def targets(p: Position, sq: int) -> list[int]:
    """Squares (120-numbering) the piece on `sq` attacks."""
    b, v = p.b, p.b[sq]
    kind, sign = abs(v), 1 if v > 0 else -1
    if kind == PAWN:
        return [t for t in (sq + 10 * sign - 1, sq + 10 * sign + 1) if b[t] != 99]
    if kind in (KNIGHT, KING):
        return [sq + d for d in (KNIGHT_STEPS if kind == KNIGHT else KING_STEPS) if b[sq + d] != 99]
    out = []
    for d in SLIDES[kind]:
        t = sq + d
        while b[t] == 0:
            out.append(t)
            t += d
        if b[t] != 99:
            out.append(t)
    return out


def hanging(p: Position, sq: int) -> bool:
    """Is the piece on `sq` attacked by the other side and either undefended or attacked by something cheaper?"""
    v = p.b[sq]
    side = 0 if v > 0 else 1
    if not p.attacked(sq, 1 - side):
        return False
    if not p.attacked(sq, side):
        return True
    return _cheapest_attacker(p, sq, 1 - side) < WORTH[abs(v)]


def _cheapest_attacker(p: Position, sq: int, by: int) -> int:
    sign = 1 if by == 0 else -1
    best = 1000
    for s in range(21, 99):
        v = p.b[s]
        if v != 99 and v * sign > 0 and sq in targets(p, s):
            best = min(best, WORTH[abs(v)])
    return best


def describe(before: Position, move: int, owner: str = "its", foe: str = "your") -> list[str]:
    """Facts about `move` played in `before` (which is left unchanged). `owner`/`foe` word the sentences, e.g.
    ("its", "your") when the engine moved, ("your", "the engine's") when the player did."""
    f, t, promo = TO120[(move >> 6) & 63], TO120[move & 63], move >> 12
    b = before.b
    piece = abs(b[f])
    side = before.turn
    facts: list[str] = []
    victim = abs(b[t])
    en_passant = piece == PAWN and t == before.ep
    was_hanging = hanging(before, f) and piece != KING
    p = before.copy()
    p.make(move)
    if piece == KING and abs(t - f) == 2:
        facts.append(f"Castles {'kingside' if t > f else 'queenside'}, tucking {owner} king away and bringing a rook to the centre.")
    if victim or en_passant:
        what = PIECE[victim] if victim else "pawn"
        facts.append(f"Takes {foe} {what}{'' if en_passant else ' on ' + name(TO64[t])}"
                     f"{' with ' + owner + ' ' + PIECE[piece] if victim and piece != PAWN else ''}"
                     f"{' en passant' if en_passant else ''}.")
    if promo:
        facts.append(f"Promotes a pawn to a {PIECE[promo]}.")
    mated = p.in_check() and not p.legal_moves()
    if mated:
        facts.append("Checkmate.")
    elif p.in_check():
        facts.append(f"Gives check, so {foe} king must respond.")
    if not mated:
        threatened = []
        for s in targets(p, t):
            v = p.b[s]
            if v and v != 99 and (v > 0) != (side == 0) and abs(v) != KING:
                if WORTH[abs(v)] > WORTH[abs(p.b[t])] or not p.attacked(s, 1 - side):
                    threatened.append((WORTH[abs(v)], s, abs(v)))
        threatened.sort(reverse=True)
        if len(threatened) >= 2:
            a, c = threatened[0], threatened[1]
            facts.append(f"Forks {foe} {PIECE[a[2]]} on {name(TO64[a[1]])} and {PIECE[c[2]]} on {name(TO64[c[1]])}: both cannot be saved.")
        elif threatened:
            a = threatened[0]
            facts.append(f"Attacks {foe} {PIECE[a[2]]} on {name(TO64[a[1]])}.")
    if was_hanging and not hanging(p, t) and not victim:
        facts.append(f"Moves {owner} {PIECE[piece]} out of danger.")
    if hanging(p, t) and not mated and not victim:
        facts.append(f"Leaves the {PIECE[piece if not promo else promo]} on {name(TO64[t])} where it can be taken.")
    if not facts:
        rank_from = TO64[f] >> 3
        home = 0 if side == 0 else 7
        if piece in (KNIGHT, BISHOP) and rank_from == home and len(before._undo) < 24:
            facts.append(f"Develops {owner} {PIECE[piece]} towards the centre.")
        elif piece == PAWN and (TO64[t] & 7) in (3, 4) and len(before._undo) < 20:
            facts.append("Claims space in the centre with a pawn.")
        elif piece == PAWN and _passed(p, t):
            facts.append("Pushes a passed pawn towards promotion.")
        elif piece == ROOK and not any(abs(p.b[TO120[(TO64[t] & 7) + 8 * r]]) == PAWN for r in range(8)):
            facts.append("Puts a rook on an open file.")
        elif piece == KING and len(before._undo) > 50:
            facts.append(f"Brings {owner} king towards the action, as kings should in the endgame.")
    return facts


def _passed(p: Position, sq: int) -> bool:
    v = p.b[sq]
    sign = 1 if v > 0 else -1
    f, r = TO64[sq] & 7, TO64[sq] >> 3
    for s in range(64):
        x = p.b[TO120[s]]
        if x == -sign * PAWN and abs((s & 7) - f) <= 1 and ((s >> 3) > r if sign == 1 else (s >> 3) < r):
            return False
    return True
