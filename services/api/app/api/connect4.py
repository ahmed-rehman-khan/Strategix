from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.domain.coach.move_facts import move_facts
from app.domain.agents.connect4_eval import load_evaluator
from app.domain.agents.connect4_search import WIN, C4Agent
from app.domain.games.connect4 import C4State, ConnectFour, from_moves, wins_at
from app.domain.modelling.fuzzy import DEFAULT_CHALLENGE, engine_settings

router = APIRouter(prefix="/games/connect4", tags=["connect-four"])

Level = Literal["easy", "medium", "hard", "adaptive"]
# depth = plies searched (None = as deep as the time budget allows); epsilon = deliberate-slip chance.
LEVELS: dict[str, dict[str, float | int | None]] = {
    "easy": {"depth": 2, "time_ms": None, "epsilon": 0.35},
    "medium": {"depth": 4, "time_ms": None, "epsilon": 0.1},
    "hard": {"depth": None, "time_ms": 1500, "epsilon": 0.0},
}


class MoveRequest(BaseModel):
    moves: list[int] = Field(max_length=41, description="Columns played so far, first player first.")
    level: Level = "medium"
    challenge: float | None = Field(None, ge=0, le=100)  # used by the adaptive level (from /profile/adaptive)
    evaluation: Literal["hand", "learned"] = "hand"  # hand-written scoring, or with the learned correction added


class MoveResponse(BaseModel):
    move: int
    value: float
    depth: int
    nodes: int
    time_ms: float
    reason: str
    facts: list[str] = []


def _reason(state: C4State, move: int, value: float, slipped: bool) -> str:
    if slipped:
        return "slip"
    if wins_at(state.position, state.mask, move):
        return "win"
    if wins_at(state.position ^ state.mask, state.mask, move):
        return "block"
    return "forced_win" if value >= WIN // 2 else "lost" if value <= -(WIN // 2) else "solid"


@router.post("/move", response_model=MoveResponse)
def choose_move(req: MoveRequest) -> MoveResponse:
    try:
        state = from_moves(req.moves)
    except ValueError as exc:
        raise HTTPException(422, "The move list is not a legal game.") from exc
    game = ConnectFour()
    if game.is_terminal(state):
        raise HTTPException(422, "The game is already over.")
    cfg = {**engine_settings("connect4", req.challenge if req.challenge is not None else DEFAULT_CHALLENGE), "time_ms": None} \
        if req.level == "adaptive" else LEVELS[req.level]
    agent = C4Agent(depth=cfg["depth"], time_ms=cfg["time_ms"], epsilon=float(cfg["epsilon"] or 0),  # type: ignore[arg-type]
                    evaluator=load_evaluator() if req.evaluation == "learned" else None)
    move = agent.choose_move(game, state)
    return MoveResponse(move=move, value=agent.value, depth=agent.reached, nodes=agent.nodes,
                        time_ms=round(agent.elapsed_ms, 1), reason=_reason(state, move, agent.value, agent.slipped),
                        facts=move_facts("connect4", req.moves, move))
