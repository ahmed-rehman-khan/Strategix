from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.domain.agents.minimax import MinimaxAgent
from app.domain.games.tictactoe import TicTacToe, TTTState

router = APIRouter(prefix="/games/tictactoe", tags=["tic-tac-toe"])

Level = Literal["beginner", "easy", "medium", "hard", "master"]
# depth = how far the AI looks ahead; epsilon = chance it plays a random move on purpose.
LEVELS: dict[str, dict[str, float | int | None]] = {
    "beginner": {"depth": 1, "epsilon": 0.6},
    "easy": {"depth": 2, "epsilon": 0.3},
    "medium": {"depth": 3, "epsilon": 0.12},
    "hard": {"depth": 4, "epsilon": 0.0},
    "master": {"depth": None, "epsilon": 0.0},
}


class MoveRequest(BaseModel):
    board: list[int] = Field(min_length=9, max_length=9)
    level: Level = "master"
    algorithm: Literal["minimax", "alphabeta"] = "alphabeta"


class MoveResponse(BaseModel):
    move: int
    value: float
    nodes: int
    time_ms: float
    scores: dict[int, float]


@router.post("/move", response_model=MoveResponse)
def choose_move(req: MoveRequest) -> MoveResponse:
    if any(v not in (0, 1, 2) for v in req.board):
        raise HTTPException(422, "Board cells must be 0 (empty), 1 (X) or 2 (O).")
    if req.board.count(1) - req.board.count(2) not in (0, 1):
        raise HTTPException(422, "Board is not a reachable position.")
    game, state = TicTacToe(), TTTState(tuple(req.board))
    if game.is_terminal(state):
        raise HTTPException(422, "The game is already over.")
    cfg = LEVELS[req.level]
    agent: MinimaxAgent[TTTState, int] = MinimaxAgent(
        depth=cfg["depth"],  # type: ignore[arg-type]
        alpha_beta=req.algorithm == "alphabeta",
        epsilon=float(cfg["epsilon"] or 0),
    )
    move = agent.choose_move(game, state)
    return MoveResponse(
        move=move,
        value=agent.value,
        nodes=agent.nodes,
        time_ms=round(agent.elapsed_ms, 2),
        scores=agent.scores,
    )
