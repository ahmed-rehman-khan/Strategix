"""Simulated players ("personas") used to build a labelled population for the player models.

Real players are few, so the population models are trained on simulated players whose style is known, and the
evaluation checks whether each model recovers what was planted: K-means should find the four styles, the Isolation
Forest should flag the two anomalous kinds, the HMM should find the Streaky player's hidden careless spells and the
Markov chain should predict the Habitual player best. Everything a persona does goes through the real game engines.
"""
import random
from dataclasses import dataclass
from typing import Any

from app.domain.agents.connect4_search import C4Agent
from app.domain.agents.minimax import MinimaxAgent
from app.domain.games.connect4 import ConnectFour
from app.domain.games.tictactoe import TicTacToe
from app.domain.modelling.features import centrality

FOCUSED, CARELESS = 0, 1


@dataclass(frozen=True)
class Persona:
    id: str
    label: str
    description: str
    depth: dict[str, int | None]  # search depth per game (None = to the end)
    slip: tuple[float, float]  # chance of a random move when focused / careless
    switch: tuple[float, float] = (0.0, 0.0)  # chance per move of focused -> careless, careless -> focused
    habit: float = 0.0  # chance of playing its personal habitual follow-up move
    centre_bias: float = 0.0  # random moves lean towards the centre
    throw: float = 0.0  # chance of deliberately choosing the worst move
    anomaly: bool = False


PERSONAS: tuple[Persona, ...] = (
    Persona("calculator", "Calculator", "Searches deeply and rarely slips.", {"tictactoe": None, "connect4": 6}, (0.03, 0.03)),
    Persona("casual", "Casual", "Looks two moves ahead and often plays on instinct.", {"tictactoe": 2, "connect4": 2}, (0.3, 0.3), centre_bias=0.6),
    Persona("streaky", "Streaky", "Strong when focused, but slips into careless spells (a hidden state).",
            {"tictactoe": None, "connect4": 5}, (0.03, 0.65), switch=(0.12, 0.25)),
    Persona("habitual", "Habitual", "Medium strength with personal move habits that repeat.", {"tictactoe": 2, "connect4": 3}, (0.1, 0.1), habit=0.6),
    Persona("random", "Random clicker", "Plays any legal move at random (anomaly).", {"tictactoe": 1, "connect4": 1}, (1.0, 1.0), anomaly=True),
    Persona("thrower", "Throwing games", "Often picks the worst move on purpose (anomaly).", {"tictactoe": None, "connect4": 4}, (0.0, 0.0), throw=0.7, anomaly=True),
)
BY_ID = {p.id: p for p in PERSONAS}


class PersonaPlayer:
    """One simulated person: a persona plus their own random habits and hidden-state history."""

    def __init__(self, persona: Persona, game: str, seed: int) -> None:
        self.p, self.game = persona, game
        self.rng = random.Random(seed)
        self.engine: Any = TicTacToe() if game == "tictactoe" else ConnectFour()
        cells = list(range(9 if game == "tictactoe" else 7))
        # Habit: after playing X (or at the start, -1), this person likes to play next_of[X].
        self.next_of = {prev: self.rng.choice(cells) for prev in [-1, *cells]}
        self.state = FOCUSED

    def _random(self, legal: list[int]) -> int:
        weights = [1 + 4 * self.p.centre_bias * centrality(self.game, m) for m in legal]
        return self.rng.choices(legal, weights)[0]

    def _scores(self, s: Any, depth: int | None) -> dict[int, float]:
        if self.game == "tictactoe":
            agent: MinimaxAgent[Any, int] = MinimaxAgent(depth=depth, rng=self.rng)
            agent.choose_move(self.engine, s)
            return dict(agent.scores)
        return C4Agent().root_values(self.engine, s, depth or 4)

    def choose(self, s: Any, own: list[int]) -> tuple[int, int]:
        """Returns (move, hidden state used for this move)."""
        to_careless, to_focused = self.p.switch
        if self.state == FOCUSED and self.rng.random() < to_careless:
            self.state = CARELESS
        elif self.state == CARELESS and self.rng.random() < to_focused:
            self.state = FOCUSED
        legal = list(self.engine.legal_moves(s))
        if self.p.throw and self.rng.random() < self.p.throw:
            scores = self._scores(s, self.p.depth[self.game])
            worst = min(scores.values())
            return self.rng.choice([m for m, v in scores.items() if v == worst]), self.state
        habitual = self.next_of[own[-1] if own else -1]
        if self.p.habit and habitual in legal and self.rng.random() < self.p.habit:
            return habitual, self.state
        if self.rng.random() < self.p.slip[self.state]:
            return self._random(legal), self.state
        depth = self.p.depth[self.game]
        if self.game == "tictactoe":
            agent: MinimaxAgent[Any, int] = MinimaxAgent(depth=depth, rng=self.rng)
            return agent.choose_move(self.engine, s), self.state
        return C4Agent(depth=depth, rng=self.rng).choose_move(self.engine, s), self.state


# The site's opponents, as the simulated players meet them. Connect Four "hard" is a fixed depth 6 here (the site
# uses a 1.5 s time cap) so simulation does not depend on the speed of the machine.
OPPONENTS: dict[str, dict[str, tuple[int | None, float]]] = {
    "tictactoe": {"easy": (1, 0.5), "medium": (3, 0.15), "hard": (None, 0.0)},
    "connect4": {"easy": (2, 0.35), "medium": (4, 0.1), "hard": (6, 0.0)},
}


def play_game(player: PersonaPlayer, level: str, human_first: bool, seed: int) -> dict[str, Any]:
    """One full game against a site opponent. Returns moves as (by, cell), the result and hidden states."""
    rng = random.Random(seed)
    game, engine = player.game, player.engine
    depth, eps = OPPONENTS[game][level]
    opp: Any = MinimaxAgent(depth=depth, epsilon=eps, rng=rng) if game == "tictactoe" else C4Agent(depth=depth, epsilon=eps, rng=rng)
    s, moves, own, states = engine.initial_state(), [], [], []
    human = 0 if human_first else 1
    while not engine.is_terminal(s):
        if engine.to_play(s) == human:
            m, hidden = player.choose(s, own)
            own.append(m)
            states.append(hidden)
            moves.append(("human", m))
        else:
            m = opp.choose_move(engine, s)
            moves.append(("ai", m))
        s = engine.apply(s, m)
    u = engine.utility(s, human)
    return {"moves": moves, "human_mark": 1 if human_first else 2, "level": level,
            "result": "win" if u > 0 else "loss" if u < 0 else "draw", "states": states}
