"""Core game abstraction. Every game engine implements this; every agent consumes it."""
from abc import ABC, abstractmethod
from collections.abc import Hashable, Sequence
from typing import Generic, TypeVar

S = TypeVar("S")
M = TypeVar("M", bound=Hashable)


class Game(ABC, Generic[S, M]):
    @abstractmethod
    def initial_state(self) -> S: ...

    @abstractmethod
    def to_play(self, state: S) -> int:
        """Index of the player to move (0 or 1)."""

    @abstractmethod
    def legal_moves(self, state: S) -> Sequence[M]: ...

    @abstractmethod
    def apply(self, state: S, move: M) -> S:
        """Return a new state; never mutate the input."""

    @abstractmethod
    def is_terminal(self, state: S) -> bool: ...

    @abstractmethod
    def utility(self, state: S, player: int) -> float:
        """Outcome for `player` at a terminal state: +1 win, 0 draw, -1 loss."""
