import os

from fastapi import Depends, Header, HTTPException, Request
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


def is_admin(player: Player) -> bool:
    """Admins are the registered accounts whose email is listed in ADMIN_EMAILS (comma-separated). Guests never are."""
    admins = {e.strip().lower() for e in os.environ.get("ADMIN_EMAILS", "").split(",") if e.strip()}
    return bool(player.email) and player.email.lower() in admins  # type: ignore[union-attr]


def admin_player(player: Player = Depends(current_player)) -> Player:
    if not is_admin(player):
        raise HTTPException(403, "Admins only.")
    return player


def client_id(request: Request) -> str:
    """The caller's address, for rate limits. Behind Caddy every request comes from the proxy; Caddy sets
    X-Forwarded-For to the real client address."""
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    return forwarded or (request.client.host if request.client else "unknown")
