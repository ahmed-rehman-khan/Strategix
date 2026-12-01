"""Connect Four on 64-bit bitboards (column-major, 7 bits per column: 6 cells plus a sentinel)."""
from collections.abc import Sequence
from dataclasses import dataclass

from app.domain.game import Game

ROWS, COLS = 6, 7
H = ROWS + 1
ORDER = (3, 2, 4, 1, 5, 0, 6)  # centre columns first: better pruning and better play


def bottom(col: int) -> int:
    return 1 << (col * H)


def column_mask(col: int) -> int:
    return ((1 << ROWS) - 1) << (col * H)


def aligned(bb: int) -> bool:
    """True if the bitboard contains four in a row in any direction."""
    for shift in (H, H - 1, H + 1, 1):
        m = bb & (bb >> shift)
        if m & (m >> (2 * shift)):
            return True
    return False


def wins_at(stones: int, mask: int, col: int) -> bool:
    """Would dropping a disc of `stones` into `col` complete four in a row?"""
    return aligned(stones | ((mask + bottom(col)) & column_mask(col)))


@dataclass(frozen=True)
class C4State:
    position: int = 0  # discs of the player to move
    mask: int = 0  # all discs
    moves: int = 0
    won: bool = False  # the player who just moved has four in a row

    def can_play(self, col: int) -> bool:
        return not self.mask & (1 << (col * H + ROWS - 1))


class ConnectFour(Game[C4State, int]):
    """Player 0 (red) moves first. A move is the column index 0..6."""

    def initial_state(self) -> C4State:
        return C4State()

    def to_play(self, state: C4State) -> int:
        return state.moves % 2

    def is_terminal(self, state: C4State) -> bool:
        return state.won or state.moves == ROWS * COLS

    def legal_moves(self, state: C4State) -> Sequence[int]:
        return [] if self.is_terminal(state) else [c for c in ORDER if state.can_play(c)]

    def apply(self, state: C4State, move: int) -> C4State:
        new_mask = state.mask | (state.mask + bottom(move))
        mover = state.position | (new_mask ^ state.mask)
        return C4State(state.position ^ state.mask, new_mask, state.moves + 1, aligned(mover))

    def utility(self, state: C4State, player: int) -> float:
        if not state.won:
            return 0.0
        return 1.0 if player == (state.moves - 1) % 2 else -1.0


def from_moves(moves: Sequence[int]) -> C4State:
    """Rebuild a position from the columns played so far, rejecting illegal sequences."""
    game, state = ConnectFour(), C4State()
    for col in moves:
        if col not in game.legal_moves(state):
            raise ValueError("Illegal move sequence.")
        state = game.apply(state, col)
    return state
