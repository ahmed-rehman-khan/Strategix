from collections.abc import Sequence
from dataclasses import dataclass

from app.domain.game import Game

LINES = ((0, 1, 2), (3, 4, 5), (6, 7, 8), (0, 3, 6), (1, 4, 7), (2, 5, 8), (0, 4, 8), (2, 4, 6))


def winner(board: tuple[int, ...]) -> int:
    """Return 1 or 2 for the winning mark, or 0 if nobody has won."""
    for a, b, c in LINES:
        if board[a] and board[a] == board[b] == board[c]:
            return board[a]
    return 0


@dataclass(frozen=True)
class TTTState:
    board: tuple[int, ...] = (0,) * 9


class TicTacToe(Game[TTTState, int]):
    """Player 0 plays mark 1 (X) and moves first; player 1 plays mark 2 (O)."""

    def initial_state(self) -> TTTState:
        return TTTState()

    def to_play(self, state: TTTState) -> int:
        return 0 if state.board.count(1) == state.board.count(2) else 1

    def is_terminal(self, state: TTTState) -> bool:
        return winner(state.board) != 0 or 0 not in state.board

    def legal_moves(self, state: TTTState) -> Sequence[int]:
        if self.is_terminal(state):
            return []
        return [i for i, v in enumerate(state.board) if v == 0]

    def apply(self, state: TTTState, move: int) -> TTTState:
        board = list(state.board)
        board[move] = 1 if self.to_play(state) == 0 else 2
        return TTTState(tuple(board))

    def utility(self, state: TTTState, player: int) -> float:
        w = winner(state.board)
        if w == 0:
            return 0.0
        return 1.0 if w == player + 1 else -1.0
