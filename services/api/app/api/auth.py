import secrets

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import current_player, is_admin
from app.infrastructure.db import get_db
from app.infrastructure.models import Player
from app.infrastructure.security import create_token, hash_password, verify_password

router = APIRouter(prefix="/auth", tags=["auth"])
EMAIL = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
USERNAME = r"^[A-Za-z0-9_]{3,20}$"


class PlayerOut(BaseModel):
    id: str
    display_name: str
    email: str | None
    is_guest: bool
    is_admin: bool = False


class AuthOut(BaseModel):
    token: str
    player: PlayerOut


class RegisterIn(BaseModel):
    username: str = Field(pattern=USERNAME)
    email: str = Field(pattern=EMAIL, max_length=254)
    password: str = Field(min_length=8, max_length=128)


class LoginIn(BaseModel):
    identifier: str = Field(min_length=3, max_length=254)  # email or username
    password: str = Field(min_length=1, max_length=128)


def _out(p: Player) -> PlayerOut:
    return PlayerOut(id=p.id, display_name=p.display_name, email=p.email, is_guest=p.email is None, is_admin=is_admin(p))


def _auth(p: Player) -> AuthOut:
    return AuthOut(token=create_token(p.id), player=_out(p))


@router.post("/guest", response_model=AuthOut)
def guest(db: Session = Depends(get_db)) -> AuthOut:
    player = Player(display_name=f"Guest {secrets.randbelow(9000) + 1000}")
    db.add(player)
    db.commit()
    return _auth(player)


@router.post("/register", response_model=AuthOut)
def register(body: RegisterIn, player: Player = Depends(current_player), db: Session = Depends(get_db)) -> AuthOut:
    """Upgrade the current guest into an account; its games and history are kept."""
    email = body.email.lower()
    if player.email:
        raise HTTPException(409, "This profile already has an account.")
    if body.username.lower().startswith("guest"):
        raise HTTPException(422, "Usernames starting with \"guest\" are reserved.")
    if db.scalar(select(Player).where(func.lower(Player.display_name) == body.username.lower())):
        raise HTTPException(409, "That username is taken.")
    if db.scalar(select(Player).where(Player.email == email)):
        raise HTTPException(409, "That email is already registered.")
    player.email, player.password_hash, player.display_name = email, hash_password(body.password), body.username
    db.commit()
    return _auth(player)


@router.post("/login", response_model=AuthOut)
def login(body: LoginIn, db: Session = Depends(get_db)) -> AuthOut:
    key = body.identifier.strip().lower()
    match = Player.email == key if "@" in key else func.lower(Player.display_name) == key
    player = db.scalar(select(Player).where(match, Player.email.is_not(None)))
    if player is None or not player.password_hash or not verify_password(player.password_hash, body.password):
        raise HTTPException(401, "Wrong username, email or password.")
    return _auth(player)


@router.get("/me", response_model=PlayerOut)
def me(player: Player = Depends(current_player)) -> PlayerOut:
    return _out(player)
