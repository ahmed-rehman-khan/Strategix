from fastapi import Depends, Header, HTTPException
from sqlalchemy.orm import Session

from app.infrastructure.db import get_db
from app.infrastructure.models import Player
from app.infrastructure.security import read_token


def current_player(authorization: str | None = Header(default=None), db: Session = Depends(get_db)) -> Player:
    player_id = read_token(authorization[7:]) if authorization and authorization.startswith("Bearer ") else None
    player = db.get(Player, player_id) if player_id else None
    if player is None:
        raise HTTPException(401, "Missing or invalid token.")
    return player
