from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.domain.agents.catalogue import catalogue
from app.domain.agents.trace import trace
from app.domain.coach.rule_coach import advise

router = APIRouter(tags=["agents"])

Kind = Literal["tictactoe", "connect4"]


class TraceRequest(BaseModel):
    game: Kind
    moves: list[int] = Field(max_length=41, description="Cells (Tic-Tac-Toe) or columns (Connect Four) played so far.")


class CoachRequest(TraceRequest):
    human_first: bool = True


def _bad_position(exc: ValueError) -> HTTPException:
    return HTTPException(422, str(exc) if "turn" in str(exc) or "over" in str(exc) else "The move list is not a legal game.")


@router.get("/agents")
def agents() -> dict[str, Any]:
    """PEAS descriptions, task-environment properties and the agent types used in Strategix."""
    return catalogue()


@router.post("/agents/trace")
def agents_trace(req: TraceRequest) -> dict[str, Any]:
    """Every kind of agent on the same position: what each chose and why."""
    if req.game == "tictactoe" and len(req.moves) > 8:
        raise HTTPException(422, "The move list is not a legal game.")
    try:
        return {"game": req.game, "moves": req.moves, "agents": trace(req.game, req.moves)}
    except (ValueError, IndexError) as exc:
        raise _bad_position(ValueError(str(exc))) from exc


@router.post("/coach")
def coach(req: CoachRequest) -> dict[str, Any]:
    """The rule-based coach: advice and a suggested move for the player to move, with every tool call it made."""
    if req.game == "tictactoe" and len(req.moves) > 8:
        raise HTTPException(422, "The move list is not a legal game.")
    try:
        return advise(req.game, req.moves, req.human_first)
    except (ValueError, IndexError) as exc:
        raise _bad_position(ValueError(str(exc))) from exc
