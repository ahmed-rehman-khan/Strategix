"""The referee for two-player online matches. Pure: it only checks moves against the same rules the AI games use.

Seats: seat 0 moves first (X in Tic-Tac-Toe, the first disc in Connect Four, white in chess), seat 1 second.
Chess moves are the same integers the chess page uses (from*64 + to + promotion*4096).
"""
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

from app.domain.game import Game
from app.domain.games.chess import Position
from app.domain.games.connect4 import ConnectFour
from app.domain.games.tictactoe import TicTacToe

GameName = Literal["tictactoe", "connect4", "chess"]
RULES: dict[str, Game[Any, int]] = {"tictactoe": TicTacToe(), "connect4": ConnectFour()}


class MatchError(ValueError):
    """A request the referee refuses; the message is shown to the player."""


@dataclass(frozen=True)
class Outcome:
    winner: int | None  # seat, or None for a draw
    reason: Literal["line", "full", "resign", "time", "agreed", "abandon", "checkmate", "stalemate", "material", "repetition", "fifty"]


def _chess(moves: Sequence[int]) -> Position:
    p = Position.start()
    for m in moves:
        if m not in p.legal_moves():
            raise MatchError("The stored moves are not a legal game.")
        p.make(m)
    return p


def replay(game: str, moves: Sequence[int]) -> Any:
    if game == "chess":
        return _chess(moves)
    rules = RULES[game]
    state = rules.initial_state()
    for m in moves:
        if m not in rules.legal_moves(state):
            raise MatchError("The stored moves are not a legal game.")
        state = rules.apply(state, m)
    return state


def to_play(game: str, moves: Sequence[int]) -> int | None:
    """The seat to move, or None when the game is over."""
    if game == "chess":
        p = _chess(moves)
        return None if p.outcome() else p.turn
    rules, state = RULES[game], replay(game, moves)
    return None if rules.is_terminal(state) else rules.to_play(state)


def play(game: str, moves: Sequence[int], seat: int, move: int) -> tuple[list[int], Outcome | None]:
    """Check and apply `seat`'s move. Returns the new move list and the outcome if the move ended the game."""
    if game == "chess":
        return _play_chess(moves, seat, move)
    rules, state = RULES[game], replay(game, moves)
    if rules.is_terminal(state):
        raise MatchError("The game is over.")
    if rules.to_play(state) != seat:
        raise MatchError("It is not your turn.")
    if move not in rules.legal_moves(state):
        raise MatchError("That move is not legal.")
    after = rules.apply(state, move)
    if not rules.is_terminal(after):
        return [*moves, move], None
    u = rules.utility(after, seat)
    return [*moves, move], Outcome(seat if u > 0 else None, "line" if u > 0 else "full")


def _play_chess(moves: Sequence[int], seat: int, move: int) -> tuple[list[int], Outcome | None]:
    p = _chess(moves)
    if p.outcome():
        raise MatchError("The game is over.")
    if p.turn != seat:
        raise MatchError("It is not your turn.")
    if move not in p.legal_moves():
        raise MatchError("That move is not legal.")
    p.make(move)
    end = p.outcome()
    if end is None:
        return [*moves, move], None
    reason, winner = end
    return [*moves, move], Outcome(winner, reason)  # type: ignore[arg-type]


def resign(game: str, moves: Sequence[int], seat: int) -> Outcome:
    if to_play(game, moves) is None:
        raise MatchError("The game is over.")
    return Outcome(1 - seat, "resign")
