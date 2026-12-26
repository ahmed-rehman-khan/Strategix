"""A small opening book: standard first moves of well-known openings, written in UCI notation.

The engine plays from it while the game follows one of these lines (choosing at random among the moves the book
allows), so its openings are sound and vary from game to game. It is a hand-written list, not a learned model.
"""
import random

from app.domain.games.chess import Position, uci

LINES: dict[str, str] = {
    "Ruy Lopez": "e2e4 e7e5 g1f3 b8c6 f1b5 a7a6 b5a4 g8f6 e1g1 f8e7 f1e1 b7b5 a4b3 d7d6",
    "Italian Game": "e2e4 e7e5 g1f3 b8c6 f1c4 f8c5 c2c3 g8f6 d2d3 d7d6 e1g1 e8g8",
    "Two Knights Defence": "e2e4 e7e5 g1f3 b8c6 f1c4 g8f6 d2d3 f8e7 e1g1 e8g8",
    "Scotch Game": "e2e4 e7e5 g1f3 b8c6 d2d4 e5d4 f3d4 g8f6 d4c6 b7c6 e4e5 d8e7",
    "Petrov Defence": "e2e4 e7e5 g1f3 g8f6 f3e5 d7d6 e5f3 f6e4 d2d4 d6d5 f1d3",
    "Sicilian Najdorf": "e2e4 c7c5 g1f3 d7d6 d2d4 c5d4 f3d4 g8f6 b1c3 a7a6 c1e3 e7e5",
    "Sicilian Classical": "e2e4 c7c5 g1f3 b8c6 d2d4 c5d4 f3d4 g8f6 b1c3 d7d6 c1g5 e7e6",
    "Closed Sicilian": "e2e4 c7c5 b1c3 b8c6 g2g3 g7g6 f1g2 f8g7 d2d3 d7d6",
    "French Defence": "e2e4 e7e6 d2d4 d7d5 b1c3 g8f6 c1g5 f8e7 e4e5 f6d7",
    "Caro-Kann Defence": "e2e4 c7c6 d2d4 d7d5 b1c3 d5e4 c3e4 c8f5 e4g3 f5g6 h2h4 h7h6",
    "Scandinavian Defence": "e2e4 d7d5 e4d5 d8d5 b1c3 d5a5 d2d4 g8f6 g1f3 c8f5",
    "Pirc Defence": "e2e4 d7d6 d2d4 g8f6 b1c3 g7g6 g1f3 f8g7 f1e2 e8g8",
    "Queen's Gambit Declined": "d2d4 d7d5 c2c4 e7e6 b1c3 g8f6 c1g5 f8e7 e2e3 e8g8 g1f3 h7h6",
    "Slav Defence": "d2d4 d7d5 c2c4 c7c6 g1f3 g8f6 b1c3 d5c4 a2a4 c8f5",
    "Queen's Gambit Accepted": "d2d4 d7d5 c2c4 d5c4 g1f3 g8f6 e2e3 e7e6 f1c4 c7c5",
    "Nimzo-Indian Defence": "d2d4 g8f6 c2c4 e7e6 b1c3 f8b4 e2e3 e8g8 f1d3 d7d5",
    "Queen's Indian Defence": "d2d4 g8f6 c2c4 e7e6 g1f3 b7b6 g2g3 c8b7 f1g2 f8e7",
    "King's Indian Defence": "d2d4 g8f6 c2c4 g7g6 b1c3 f8g7 e2e4 d7d6 g1f3 e8g8 f1e2 e7e5",
    "Grünfeld Defence": "d2d4 g8f6 c2c4 g7g6 b1c3 d7d5 c4d5 f6d5 e2e4 d5c3 b2c3 f8g7",
    "London System": "d2d4 d7d5 c1f4 g8f6 e2e3 e7e6 g1f3 c7c5 c2c3 b8c6",
    "English Opening": "c2c4 e7e5 b1c3 g8f6 g1f3 b8c6 g2g3 d7d5 c4d5 f6d5",
    "Réti Opening": "g1f3 d7d5 g2g3 g8f6 f1g2 e7e6 e1g1 f8e7 d2d3 e8g8",
}


def _build() -> dict[tuple[str, ...], list[tuple[str, str]]]:
    book: dict[tuple[str, ...], list[tuple[str, str]]] = {}
    for opening, line in LINES.items():
        moves = line.split()
        for i, m in enumerate(moves):
            options = book.setdefault(tuple(moves[:i]), [])
            if all(m != x for x, _ in options):
                options.append((m, opening))
    return book


BOOK = _build()


FAMILY = {  # names for a few moves in, while several book lines still match
    ("e2e4",): "King's Pawn Opening", ("d2d4",): "Queen's Pawn Opening", ("c2c4",): "English Opening", ("g1f3",): "Réti Opening",
    ("e2e4", "e7e5"): "Open Game", ("e2e4", "c7c5"): "Sicilian Defence", ("d2d4", "d7d5"): "Queen's Pawn Game",
    ("d2d4", "g8f6"): "Indian Defence", ("e2e4", "e7e5", "g1f3", "b8c6"): "Open Game",
    ("d2d4", "d7d5", "c2c4"): "Queen's Gambit", ("e2e4", "e7e5", "g1f3", "b8c6", "f1c4"): "Italian Game",
}


def opening_name(history: list[str] | tuple[str, ...]) -> str | None:
    """The opening a game is in: the book line it follows if only one matches, else the family name."""
    matches = [name for name, line in LINES.items() if line.split()[:len(history)] == list(history)]
    if len(matches) == 1:
        return matches[0]
    if not matches:
        return None
    for n in range(len(history), 0, -1):
        if tuple(history[:n]) in FAMILY:
            return FAMILY[tuple(history[:n])]
    return None


def book_move(p: Position, rng: random.Random) -> tuple[int, str] | None:
    """A book move for this position, with its opening's name, or None once the game has left the book."""
    if not p._undo and p.fen().split()[0] != "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR":
        return None  # a set-up position, not a game from the start
    history = tuple(uci(entry[0]) for entry in p._undo)
    options = BOOK.get(history)
    if not options:
        return None
    m, opening = rng.choice(options)
    legal = {uci(x): x for x in p.legal_moves()}
    if m not in legal:
        return None
    # name the opening by what the game has become after this move
    return legal[m], opening_name((*history, m)) or opening
