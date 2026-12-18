import math
import random
import time

from app.domain.agent import Agent, SearchBudget
from app.domain.game import Game, M, S


class _Node:
    __slots__ = ("state", "parent", "move", "children", "untried", "visits", "wins", "mover")

    def __init__(self, game: Game[S, M], state: S, parent: "_Node | None", move: M | None, mover: int | None) -> None:
        self.state, self.parent, self.move, self.mover = state, parent, move, mover
        self.children: list[_Node] = []
        self.untried = list(game.legal_moves(state))
        self.visits, self.wins = 0, 0.0  # wins: from the point of view of the player who moved into this node


class MctsAgent(Agent[S, M]):
    """Monte Carlo Tree Search with UCT: grow a search tree from random playouts, then play the most visited move."""

    name = "mcts"

    def __init__(self, simulations: int = 200, exploration: float = 1.4, rng: random.Random | None = None) -> None:
        self.simulations, self.c = simulations, exploration
        self.rng = rng or random.Random()
        self.nodes = 0
        self.elapsed_ms = 0.0
        self.visits: dict[M, int] = {}
        self.win_rate: dict[M, float] = {}

    def choose_move(self, game: Game[S, M], state: S, budget: SearchBudget = SearchBudget()) -> M:
        t0 = time.perf_counter()
        root = _Node(game, state, None, None, None)
        for _ in range(self.simulations):
            node = root
            while not node.untried and node.children:  # select: follow the best upper confidence bound
                log_n = math.log(node.visits)
                node = max(node.children, key=lambda ch: ch.wins / ch.visits + self.c * math.sqrt(log_n / ch.visits))
            if node.untried:  # expand one new child
                move = node.untried.pop(self.rng.randrange(len(node.untried)))
                node = self._child(game, node, move)
            end = node.state  # simulate: random moves to the end of the game
            while not game.is_terminal(end):
                end = game.apply(end, self.rng.choice(game.legal_moves(end)))
            while node is not None:  # back up the result
                node.visits += 1
                if node.mover is not None:
                    node.wins += (game.utility(end, node.mover) + 1) / 2
                node = node.parent
        self.nodes = self.simulations
        self.visits = {ch.move: ch.visits for ch in root.children}
        self.win_rate = {ch.move: round(ch.wins / ch.visits, 3) for ch in root.children}
        self.elapsed_ms = (time.perf_counter() - t0) * 1000
        return max(root.children, key=lambda ch: ch.visits).move  # type: ignore[return-value]

    @staticmethod
    def _child(game: Game[S, M], parent: _Node, move: M) -> _Node:
        child = _Node(game, game.apply(parent.state, move), parent, move, game.to_play(parent.state))
        parent.children.append(child)
        return child
