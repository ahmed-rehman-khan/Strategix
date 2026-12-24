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
