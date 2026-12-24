import json
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import current_player
from app.domain.arena.agents import roster
from app.domain.arena.match import play_games
from app.domain.arena.rating import ratings
from app.infrastructure.db import get_db
from app.infrastructure.models import ArenaRun, Experiment, Player

router = APIRouter(prefix="/arena", tags=["arena"])
GameId = Literal["tictactoe", "connect4"]


@router.get("/agents")
def agents(game: GameId) -> list[dict[str, Any]]:
    return [{"id": s.id, "label": s.label, "family": s.family, "note": s.note, "slow": s.slow} for s in roster(game)]


class PlayRequest(BaseModel):
    game: GameId
    a: str
    b: str
    games: int = Field(10, ge=1, le=20)
    seed: int = Field(1, ge=0, le=1_000_000)
    offset: int = Field(0, ge=0, le=100_000)


@router.post("/play")
def play(req: PlayRequest) -> dict[str, Any]:
    known = {s.id for s in roster(req.game)}
    if req.a not in known or req.b not in known:
        raise HTTPException(422, "Unknown agent for this game.")
    return play_games(req.game, req.a, req.b, req.games, req.seed, req.offset)


class Record(BaseModel):
    a: str
    b: str
    wins_a: int = Field(ge=0)
    draws: int = Field(ge=0)
    wins_b: int = Field(ge=0)


class RatingRequest(BaseModel):
    agents: list[str] = Field(min_length=2, max_length=12)
    records: list[Record] = Field(max_length=80)
    bootstrap: int = Field(0, ge=0, le=300)


@router.post("/ratings")
def rate(req: RatingRequest) -> list[dict[str, Any]]:
    if any(r.a not in req.agents or r.b not in req.agents or r.a == r.b for r in req.records):
        raise HTTPException(422, "Records must be between two different listed agents.")
    return ratings(req.agents, [r.model_dump() for r in req.records], req.bootstrap)


class RunIn(BaseModel):
    game: GameId
    kind: Literal["match", "tournament"]
    summary: dict[str, Any]
    data: dict[str, Any]


class RunOut(BaseModel):
    id: int
    game: str
    kind: str
    created_at: datetime
    summary: dict[str, Any]


@router.post("/runs", response_model=RunOut)
def save_run(body: RunIn, player: Player = Depends(current_player), db: Session = Depends(get_db)) -> ArenaRun:
    if len(json.dumps(body.data)) > 300_000:
        raise HTTPException(413, "That run is too large to save.")
    run = ArenaRun(player_id=player.id, game=body.game, kind=body.kind, summary=body.summary, data=body.data)
    db.add(run)
    db.commit()
    return run


@router.get("/experiments/llm-player")
def llm_player_experiment(db: Session = Depends(get_db)) -> dict[str, Any]:
    """The latest run of the "language model as a player" experiment (run offline on the server), or none yet."""
    row = db.scalars(select(Experiment).where(Experiment.kind == "llm-player").order_by(Experiment.id.desc()).limit(1)).first()
    return {"created_at": row.created_at.isoformat(), **row.data} if row else {"created_at": None}


@router.get("/runs", response_model=list[RunOut])
def list_runs(player: Player = Depends(current_player), db: Session = Depends(get_db)) -> list[ArenaRun]:
    return list(db.scalars(select(ArenaRun).where(ArenaRun.player_id == player.id).order_by(ArenaRun.created_at.desc()).limit(30)))


@router.get("/runs/{run_id}")
def get_run(run_id: int, player: Player = Depends(current_player), db: Session = Depends(get_db)) -> dict[str, Any]:
    run = db.get(ArenaRun, run_id)
    if run is None or run.player_id != player.id:
        raise HTTPException(404, "Run not found.")
    return {"id": run.id, "game": run.game, "kind": run.kind, "created_at": run.created_at.isoformat(), "summary": run.summary, "data": run.data}
