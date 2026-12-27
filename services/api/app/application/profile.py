"""Load a player's games with their analyses, then hand them to the pure profile builder."""
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.application.analysis import ensure_analysis
from app.domain.modelling.profile import GameRecord
from app.infrastructure.models import Analysis, Game

MAX_GAMES = 120
# A Connect Four analysis takes several seconds, so a request never computes one itself: missing ones are queued
# in the background (games are normally analysed right after they are saved). A Tic-Tac-Toe analysis takes
# well under a second, so a few are computed on the spot.
ON_DEMAND = {"tictactoe": 5, "connect4": 0, "chess": 0}  # chess reviews run in the background after each game


def player_records(db: Session, player_id: str, game: str) -> tuple[list[GameRecord], list[str]]:
    """The player's most recent games of one kind (oldest first) and the ids of those still awaiting analysis."""
    rows = list(db.scalars(select(Game).where(Game.player_id == player_id, Game.game == game, Game.agent != "online")
                           .order_by(Game.created_at.desc()).limit(MAX_GAMES)))
    budget, out = ON_DEMAND[game], []
    pending: list[str] = []
    for g in reversed(rows):
        cached = db.get(Analysis, g.id)
        data: dict[str, Any] | None = cached.data if cached else None
        if data is None and budget > 0:
            budget -= 1
            data = ensure_analysis(db, g)
        if data is None:
            pending.append(g.id)
            continue
        out.append(GameRecord(id=g.id, created_at=g.created_at.isoformat(), label=g.label, result=g.result,
                              moves=[(m.by, m.cell) for m in g.moves], review=data))
    return out, pending
