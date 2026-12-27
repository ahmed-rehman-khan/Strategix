import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import JSON, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.infrastructure.db import Base


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _id() -> str:
    return uuid.uuid4().hex


class Player(Base):
    __tablename__ = "players"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    display_name: Mapped[str] = mapped_column(String(60))
    email: Mapped[str | None] = mapped_column(String(254), unique=True, index=True)
    password_hash: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(default=_now)


class Game(Base):
    __tablename__ = "games"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    player_id: Mapped[str] = mapped_column(ForeignKey("players.id"), index=True)
    game: Mapped[str] = mapped_column(String(20))
    agent: Mapped[str] = mapped_column(String(20))
    label: Mapped[str] = mapped_column(String(60))
    human_mark: Mapped[int]
    result: Mapped[str] = mapped_column(String(4))  # win | loss | draw, from the human's side
    created_at: Mapped[datetime] = mapped_column(default=_now, index=True)
    moves: Mapped[list["Move"]] = relationship(order_by="Move.ply", cascade="all, delete-orphan")


class Analysis(Base):
    """A cached post-game review, computed once per game."""
    __tablename__ = "analyses"
    game_id: Mapped[str] = mapped_column(ForeignKey("games.id"), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(default=_now)
    data: Mapped[dict[str, Any]] = mapped_column(JSON)


class ArenaRun(Base):
    """A saved Arena result: a head-to-head match or a round-robin tournament."""
    __tablename__ = "arena_runs"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    player_id: Mapped[str] = mapped_column(ForeignKey("players.id"), index=True)
    game: Mapped[str] = mapped_column(String(20))
    kind: Mapped[str] = mapped_column(String(12))
    created_at: Mapped[datetime] = mapped_column(default=_now, index=True)
    summary: Mapped[dict[str, Any]] = mapped_column(JSON)
    data: Mapped[dict[str, Any]] = mapped_column(JSON)


class Move(Base):
    __tablename__ = "moves"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    game_id: Mapped[str] = mapped_column(ForeignKey("games.id"), index=True)
    ply: Mapped[int]
    by: Mapped[str] = mapped_column(String(5))  # human | ai
    cell: Mapped[int]
    value: Mapped[float | None]
    reason: Mapped[str | None] = mapped_column(String(20))
    nodes: Mapped[int] = mapped_column(default=0)
    time_ms: Mapped[float] = mapped_column(default=0.0)
    scores: Mapped[dict[str, float] | None] = mapped_column(JSON)


class Experiment(Base):
    """The result of an offline experiment run on the server, such as a language model playing the engines."""
    __tablename__ = "experiments"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(40), index=True)
    created_at: Mapped[datetime] = mapped_column(default=_now, index=True)
    data: Mapped[dict[str, Any]] = mapped_column(JSON)


class Event(Base):
    """Something the AI did that the admin health page summarises: a coach answer, a report, a model call."""
    __tablename__ = "events"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(40), index=True)
    at: Mapped[datetime] = mapped_column(default=_now, index=True)
    data: Mapped[dict[str, Any]] = mapped_column(JSON)


class Match(Base):
    """A two-player online game. The server holds the moves; each move is checked by the referee before it is stored."""
    __tablename__ = "matches"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    code: Mapped[str] = mapped_column(String(8), unique=True, index=True)  # the short code in the invite link
    game: Mapped[str] = mapped_column(String(20))
    public: Mapped[bool] = mapped_column(default=False)  # open to quick match
    status: Mapped[str] = mapped_column(String(10), default="waiting", index=True)  # waiting | playing | over | cancelled
    host_id: Mapped[str] = mapped_column(ForeignKey("players.id"), index=True)
    seat0_id: Mapped[str | None] = mapped_column(ForeignKey("players.id"))  # moves first
    seat1_id: Mapped[str | None] = mapped_column(ForeignKey("players.id"))
    moves: Mapped[list[int]] = mapped_column(JSON, default=list)
    winner: Mapped[int | None]  # seat; None with status "over" is a draw
    reason: Mapped[str | None] = mapped_column(String(12))  # line | full | resign | time | agreed | abandon
    draw_offer: Mapped[int | None]  # the seat offering a draw, until the other player answers or moves
    clock: Mapped[dict[str, Any] | None] = mapped_column(JSON)  # see domain.multiplayer.clock; None = no clock
    rated: Mapped[bool | None]  # both players had accounts when the game started
    rating_change: Mapped[dict[str, Any] | None] = mapped_column(JSON)  # {"delta": [d0, d1], "after": [r0, r1]}
    rematch_code: Mapped[str | None] = mapped_column(String(8))
    created_at: Mapped[datetime] = mapped_column(default=_now)
    updated_at: Mapped[datetime] = mapped_column(default=_now, onupdate=_now)


class Rating(Base):
    """A registered player's Elo rating for one game, from rated online games."""
    __tablename__ = "ratings"
    player_id: Mapped[str] = mapped_column(ForeignKey("players.id"), primary_key=True)
    game: Mapped[str] = mapped_column(String(20), primary_key=True)
    rating: Mapped[int] = mapped_column(default=1200)
    peak: Mapped[int] = mapped_column(default=1200)
    games: Mapped[int] = mapped_column(default=0)
    wins: Mapped[int] = mapped_column(default=0)
    draws: Mapped[int] = mapped_column(default=0)
    losses: Mapped[int] = mapped_column(default=0)
    updated_at: Mapped[datetime] = mapped_column(default=_now, onupdate=_now)


class RookieModel(Base):
    """One player's trained Rookie (the chess agent that learns piece values from an uploaded file)."""
    __tablename__ = "rookie_models"
    player_id: Mapped[str] = mapped_column(ForeignKey("players.id"), primary_key=True)
    weights: Mapped[list[float]] = mapped_column(JSON)
    training: Mapped[dict[str, Any]] = mapped_column(JSON)  # the last run: file name, sizes, loss curve, accuracy, time
    updated_at: Mapped[datetime] = mapped_column(default=_now, onupdate=_now)
