"""Rookie: the chess agent you train yourself. Each player has their own; it starts untrained (every piece worth 0)
and learns from a file of positions labelled with game results. See app/domain/agents/chess_rookie.py."""
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.chess import Moves, replay, view
from app.api.deps import current_player
from app.application.events import record
from app.domain.agents.chess_rookie import PIECES, DataError, Rookie, parse, piece_values, train
from app.infrastructure.db import get_db
from app.infrastructure.models import Player, RookieModel

router = APIRouter(prefix="/rookie", tags=["rookie"])
MAX_FILE = 3_000_000  # characters


class Upload(BaseModel):
    name: str = Field("data.csv", max_length=120)
    text: str = Field(max_length=MAX_FILE)


def _state(m: RookieModel | None) -> dict[str, Any]:
    weights = m.weights if m else [0.0] * 5
    return {"trained": m is not None, "pieces": PIECES, "weights": weights, "values": piece_values(weights),
            "training": m.training if m else None, "updated_at": m.updated_at.isoformat() if m else None}


@router.get("")
def state(player: Player = Depends(current_player), db: Session = Depends(get_db)) -> dict[str, Any]:
    return _state(db.get(RookieModel, player.id))


@router.post("/train")
def train_rookie(body: Upload, player: Player = Depends(current_player), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        X, y, skipped = parse(body.text)
    except DataError as exc:
        raise HTTPException(422, str(exc)) from exc
    result = train(X, y)
    result.update({"file": body.name, "skipped": skipped,
                   "results": {"white": int((y == 1).sum()), "black": int((y == 0).sum()), "draw": int((y == 0.5).sum())}})
    m = db.get(RookieModel, player.id)
    if m is None:
        m = RookieModel(player_id=player.id, weights=result["weights"], training=result)
        db.add(m)
    else:
        m.weights, m.training = result["weights"], result
    db.commit()
    record("rookie", {"positions": result["positions"], "ms": result["ms"]})
    return _state(m)


@router.post("/reset")
def reset(player: Player = Depends(current_player), db: Session = Depends(get_db)) -> dict[str, Any]:
    m = db.get(RookieModel, player.id)
    if m is not None:
        db.delete(m)
        db.commit()
    return _state(None)


@router.post("/move")
def move(req: Moves, player: Player = Depends(current_player), db: Session = Depends(get_db)) -> dict[str, Any]:
    p = replay(req.moves)
    if p.outcome():
        raise HTTPException(422, "The game is already over.")
    m = db.get(RookieModel, player.id)
    choice = Rookie(list(m.weights) if m else [0.0] * 5).choose(p)
    legal = p.legal_moves()
    ranked = sorted(choice.scores.items(), key=lambda kv: -kv[1])
    options = [{"san": p.san(mv, legal), "chance": round(c, 4), "played": mv == choice.move} for mv, c in ranked[:5]]
    if choice.move not in [mv for mv, _ in ranked[:5]]:
        options.append({"san": p.san(choice.move, legal), "chance": round(choice.scores[choice.move], 4), "played": True})
    tied = sum(1 for _, c in ranked if c >= ranked[0][1] - 1e-9)
    san = p.san(choice.move, legal)
    p.make(choice.move)
    return {"move": choice.move, "san": san, "options": options, "tied": tied, "considered": len(ranked),
            "trained": m is not None, "ms": round(choice.ms, 1), "position": view(p)}
