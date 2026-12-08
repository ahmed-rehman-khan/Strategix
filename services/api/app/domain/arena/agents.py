"""Every opponent the Arena can field, for each game."""
import random
from collections.abc import Callable
from dataclasses import dataclass

from app.api.connect4 import LEVELS as C4_LEVELS
from app.api.tictactoe import LEVELS as TTT_LEVELS
from app.domain.agent import Agent, SearchBudget
from app.domain.agents.connect4_eval import load_evaluator
from app.domain.agents.connect4_search import C4Agent
from app.domain.agents.mcts import MctsAgent
from app.domain.agents.minimax import MinimaxAgent
from app.domain.agents.qlearning import QAgent, load_model
from app.domain.agents.ttt_reflex import ReflexAgent
from app.domain.game import Game, M, S


class RandomAgent(Agent[S, M]):
    name = "random"

    def __init__(self, rng: random.Random) -> None:
        self.rng = rng
        self.nodes = 0
        self.elapsed_ms = 0.0

    def choose_move(self, game: Game[S, M], state: S, budget: SearchBudget = SearchBudget()) -> M:
        return self.rng.choice(game.legal_moves(state))


@dataclass(frozen=True)
class AgentSpec:
    id: str
    label: str
    family: str
    note: str
    build: Callable[[random.Random], Agent]  # type: ignore[type-arg]
    slow: bool = False


def _ttt() -> list[AgentSpec]:
    specs = [
        AgentSpec("random", "Random", "Baseline", "Plays any legal move.", lambda r: RandomAgent(r)),
        AgentSpec("reflex", "Reflex AI", "Reflex", "Fixed rules: win, block, centre, corner, side.", lambda r: ReflexAgent(r)),
    ]
    for level, cfg in TTT_LEVELS.items():
        specs.append(AgentSpec(f"search-{level}", f"Search AI · {level.title()}", "Search", f"Minimax with alpha-beta pruning ({'full depth' if cfg['depth'] is None else str(cfg['depth']) + ' ply'}, {round(float(cfg['epsilon'] or 0) * 100)}% deliberate slips).",
                               lambda r, c=cfg: MinimaxAgent(depth=c["depth"], epsilon=float(c["epsilon"] or 0), rng=r)))  # type: ignore[misc,arg-type]
    for version, m in load_model()["versions"].items():
        specs.append(AgentSpec(f"learner-{version}", f"Learning AI · {version}", "Learning", f"Q-learning after {m['episodes']:,} self-play games.",
                               lambda r, q=m["q"]: QAgent(q, r)))
    return specs


def _c4() -> list[AgentSpec]:
    easy, medium = C4_LEVELS["easy"], C4_LEVELS["medium"]
    return [
        AgentSpec("random", "Random", "Baseline", "Plays any legal column.", lambda r: RandomAgent(r)),
        AgentSpec("search-easy", "Search AI · Easy", "Search", "Alpha-beta, 2 ply, 35% deliberate slips.", lambda r: C4Agent(depth=2, epsilon=float(easy["epsilon"] or 0), rng=r)),
        AgentSpec("search-medium", "Search AI · Medium", "Search", "Alpha-beta, 4 ply, 10% deliberate slips.", lambda r: C4Agent(depth=4, epsilon=float(medium["epsilon"] or 0), rng=r)),
        AgentSpec("search-d6", "Search AI · Depth 6", "Search", "Alpha-beta searching 6 plies, no slips.", lambda r: C4Agent(depth=6, rng=r)),
        AgentSpec("learned-d4", "Learned correction · Depth 4", "Search", "Alpha-beta, 4 ply, with the learned evaluation correction.", lambda r: C4Agent(depth=4, rng=r, evaluator=load_evaluator())),
        AgentSpec("mcts-100", "MCTS · 100 playouts", "Monte Carlo", "Tree search from 100 random playouts per move.", lambda r: MctsAgent(100, rng=r)),
        AgentSpec("mcts-400", "MCTS · 400 playouts", "Monte Carlo", "Tree search from 400 random playouts per move.", lambda r: MctsAgent(400, rng=r), slow=True),
    ]


def roster(game: str) -> list[AgentSpec]:
    return _ttt() if game == "tictactoe" else _c4()
