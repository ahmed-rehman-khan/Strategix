"""Achievements: milestones worked out from a player's saved games, online matches and ratings. Nothing is stored;
each one is checked when the profile asks, so a new achievement applies to games played before it existed."""
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.infrastructure.models import Game, Match, Player, Rating


@dataclass(frozen=True)
class Facts:
    games: list[Game]
    matches: list[Match]  # finished online games
    seat: dict[str, int]  # match id -> the player's seat
    best_rating: int | None


def _beat(f: Facts, game: str, labels: tuple[str, ...], results: tuple[str, ...] = ("win",)) -> bool:
    return any(g.game == game and g.agent != "online" and g.result in results and g.label.lower().endswith(labels) for g in f.games)


def _online(f: Facts) -> list[Game]:
    return [g for g in f.games if g.agent == "online"]


@dataclass(frozen=True)
class Achievement:
    id: str
    title: str
    how: str
    done: Callable[[Facts], bool]
    progress: Callable[[Facts], tuple[int, int]] | None = None


ACHIEVEMENTS = [
    Achievement("first-game", "First game", "Finish any game.", lambda f: len(f.games) > 0),
    Achievement("ttt-hold", "Hold the line", "Draw or beat the Hard Tic-Tac-Toe AI, which never loses.",
                lambda f: _beat(f, "tictactoe", ("· hard",), ("win", "draw"))),
    Achievement("c4-medium", "Four in a row", "Beat the Connect Four AI on Medium or Hard.",
                lambda f: _beat(f, "connect4", ("· medium", "· hard", "· medium · learned eval", "· hard · learned eval"))),
    Achievement("c4-hard", "Giant slayer", "Beat the Connect Four AI on Hard.",
                lambda f: _beat(f, "connect4", ("· hard", "· hard · learned eval"))),
    Achievement("chess-medium", "Checkmate", "Beat the chess engine on Medium or Hard.",
                lambda f: _beat(f, "chess", ("· medium", "· hard"))),
    Achievement("online-win", "First online win", "Win a game against another person.", lambda f: any(g.result == "win" for g in _online(f))),
    Achievement("online-ten", "Regular", "Play 10 online games.", lambda f: len(_online(f)) >= 10, lambda f: (min(len(_online(f)), 10), 10)),
    Achievement("clock-win", "Beat the clock", "Win an online game played with a clock.",
                lambda f: any(m.clock is not None and m.winner == f.seat[m.id] for m in f.matches)),
    Achievement("rated-1300", "Climbing", "Reach a rating of 1300 in either game (needs an account).",
                lambda f: (f.best_rating or 0) >= 1300, lambda f: (min(f.best_rating or 1200, 1300) - 1200, 100)),
]


def achievements(db: Session, player: Player) -> list[dict[str, Any]]:
    games = list(db.scalars(select(Game).where(Game.player_id == player.id)))
    matches = list(db.scalars(select(Match).where(Match.status == "over", or_(Match.seat0_id == player.id, Match.seat1_id == player.id))))
    peaks = [r.peak for r in db.scalars(select(Rating).where(Rating.player_id == player.id))]
    f = Facts(games, matches, {m.id: 0 if m.seat0_id == player.id else 1 for m in matches}, max(peaks) if peaks else None)
    out = []
    for a in ACHIEVEMENTS:
        done = a.done(f)
        prog = a.progress(f) if a.progress and not done else None
        out.append({"id": a.id, "title": a.title, "how": a.how, "done": done, **({"progress": list(prog)} if prog else {})})
    return out
