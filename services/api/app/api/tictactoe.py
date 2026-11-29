from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.domain.agents.minimax import MinimaxAgent
from app.domain.agents.qlearning import QAgent, load_model
from app.domain.agents.ttt_reflex import ReflexAgent
from app.domain.games.tictactoe import TicTacToe, TTTState, winner

router = APIRouter(prefix="/games/tictactoe", tags=["tic-tac-toe"])

Level = Literal["beginner", "easy", "medium", "hard", "master"]
# depth = how far the search AI looks ahead; epsilon = chance it plays a random move on purpose.
LEVELS: dict[str, dict[str, float | int | None]] = {
    "beginner": {"depth": 1, "epsilon": 0.7},
    "easy": {"depth": 2, "epsilon": 0.4},
    "medium": {"depth": 3, "epsilon": 0.2},
    "hard": {"depth": 4, "epsilon": 0.06},
    "master": {"depth": None, "epsilon": 0.0},
}


class MoveRequest(BaseModel):
    board: list[int] = Field(min_length=9, max_length=9)
    agent: Literal["search", "reflex", "learner"] = "search"
    level: Level = "master"  # used by the search agent
    version: Literal["v1", "v2", "v3"] = "v3"  # used by the learning agent
    algorithm: Literal["minimax", "alphabeta"] = "alphabeta"


class MoveResponse(BaseModel):
    move: int
    value: float
    nodes: int
    time_ms: float
    scores: dict[int, float]
    reason: str


def _search_reason(state: TTTState, move: int, value: float, slipped: bool) -> str:
    """A short key describing why the search agent played this move."""
    if slipped:
        return "slip"
    mine = 1 if TicTacToe().to_play(state) == 0 else 2
    after = list(state.board)
    after[move] = mine
    if winner(tuple(after)) == mine:
        return "win"
    probe = list(state.board)
    probe[move] = 3 - mine
    if winner(tuple(probe)) == 3 - mine:
        return "block"
    return "forced_win" if value > 0 else "lost" if value < 0 else "solid"


def _respond(agent: Any, move: int, reason: str) -> MoveResponse:
    return MoveResponse(
        move=move,
        value=agent.value,
        nodes=agent.nodes,
        time_ms=round(agent.elapsed_ms, 2),
        scores=agent.scores,
        reason=reason,
    )


@router.post("/move", response_model=MoveResponse)
def choose_move(req: MoveRequest) -> MoveResponse:
    if any(v not in (0, 1, 2) for v in req.board):
        raise HTTPException(422, "Board cells must be 0 (empty), 1 (X) or 2 (O).")
    if req.board.count(1) - req.board.count(2) not in (0, 1):
        raise HTTPException(422, "Board is not a reachable position.")
    game, state = TicTacToe(), TTTState(tuple(req.board))
    if game.is_terminal(state):
        raise HTTPException(422, "The game is already over.")

    if req.agent == "reflex":
        reflex = ReflexAgent()
        return _respond(reflex, reflex.choose_move(game, state), reflex.reason)
    if req.agent == "learner":
        learner = QAgent(load_model()["versions"][req.version]["q"])
        return _respond(learner, learner.choose_move(game, state), "learned")

    cfg = LEVELS[req.level]
    search: MinimaxAgent[TTTState, int] = MinimaxAgent(
        depth=cfg["depth"],  # type: ignore[arg-type]
        alpha_beta=req.algorithm == "alphabeta",
        epsilon=float(cfg["epsilon"] or 0),
    )
    move = search.choose_move(game, state)
    return _respond(search, move, _search_reason(state, move, search.value, search.slipped))


@router.get("/models")
def models() -> dict[str, Any]:
    """Training results for the learning agent: versions and the learning curve (no Q-tables)."""
    m = load_model()
    versions = [
        {"id": k, **{f: v[f] for f in ("episodes", "win_vs_random", "draw_vs_random", "loss_vs_random", "loss_vs_perfect")}}
        for k, v in m["versions"].items()
    ]
    return {"versions": versions, "curve": m["curve"]}
