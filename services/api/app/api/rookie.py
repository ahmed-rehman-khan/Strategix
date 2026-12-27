"""Rookie: the chess agent you train yourself. Each player has their own; it starts untrained (every piece worth 0)
and learns from a file of positions labelled with game results. See app/domain/agents/chess_rookie.py."""
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.chess import Moves, replay, view
from app.api.deps import current_player
from app.application.events import record
from app.domain.agents.chess_rookie import PIECES, DataError, Rookie, parse, piece_values, review, train
from app.infrastructure.db import get_db
from app.infrastructure.models import Player, RookieModel

router = APIRouter(prefix="/rookie", tags=["rookie"])
MAX_FILE = 3_000_000  # characters
HISTORY = 8  # training runs remembered per player, newest first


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
    run = {"file": body.name, "positions": result["positions"], "loss_after": result["loss_after"], "accuracy": result["accuracy"],
           "values": piece_values(result["weights"]), "weights": result["weights"], "ms": result["ms"],
           "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    result["history"] = [run, *((m.training or {}).get("history", []) if m else [])][:HISTORY]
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
    ranked = sorted(choice.scores.items(), key=lambda kv: (-kv[1], kv[0] != choice.move))  # the played move leads its tie

    def option(mv: int, c: float) -> dict[str, Any]:
        reply = choice.replies.get(mv)
        reply_san = None
        if reply is not None:
            p.make(mv)
            reply_san = p.san(reply, p.legal_moves())
            p.unmake()
        return {"san": p.san(mv, legal), "chance": round(c, 4), "played": mv == choice.move, "reply": reply_san}

    options = [option(mv, c) for mv, c in ranked[:6]]
    if choice.move not in [mv for mv, _ in ranked[:6]]:
        options.append(option(choice.move, choice.scores[choice.move]))
    tied = sum(1 for _, c in ranked if c >= ranked[0][1] - 1e-9)
    san = p.san(choice.move, legal)
    p.make(choice.move)
    return {"move": choice.move, "san": san, "options": options, "tied": tied, "considered": len(ranked),
            "trained": m is not None, "ms": round(choice.ms, 1), "position": view(p)}


@router.post("/review")
def review_game(req: Moves, player: Player = Depends(current_player), db: Session = Depends(get_db)) -> dict[str, Any]:
    """Rookie's own review of a game, judged with the weights it has now."""
    if not req.moves:
        raise HTTPException(422, "There are no moves to review.")
    m = db.get(RookieModel, player.id)
    try:
        plies = review(req.moves, list(m.weights) if m else [0.0] * 5)
    except ValueError as exc:
        raise HTTPException(422, f"The move list is not a legal game: {exc}.") from exc
    moves = [x for x in plies if not x.get("final")]
    def side(name: str) -> dict[str, Any]:
        mine = [x for x in moves if x["side"] == name]
        counts = {v: sum(x["verdict"] == v for x in mine) for v in ("pick", "fine", "inaccuracy", "mistake", "blunder")}
        return {"moves": len(mine), "agreement": (counts["pick"] / len(mine)) if mine else None, "counts": counts,
                "lost": round(sum(x["lost"] for x in mine), 4)}
    swing = max(moves, key=lambda x: x["lost"], default=None)
    return {"trained": m is not None, "file": (m.training or {}).get("file") if m else None, "plies": plies,
            "white": side("white"), "black": side("black"),
            "nodes": sum(x["nodes"] for x in moves), "ms": round(sum(x["ms"] for x in moves), 1),
            "biggest": None if swing is None or swing["lost"] <= 0 else {"ply": swing["ply"], "san": swing["san"], "lost": swing["lost"]}}
