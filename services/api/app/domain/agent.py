"""Agent abstraction: anything that can choose a move under a compute budget."""
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Generic

from app.domain.game import Game, M, S


@dataclass(frozen=True)
class SearchBudget:
    time_ms: int = 1000
    max_depth: int | None = None


class Agent(ABC, Generic[S, M]):
    name: str = "agent"

    @abstractmethod
    def choose_move(self, game: Game[S, M], state: S, budget: SearchBudget) -> M: ...
