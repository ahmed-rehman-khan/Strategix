"""Online matches: rooms, invites, quick match and moves. The referee (domain.multiplayer) decides what is legal;
this layer stores the result and says who may do what.

All functions are synchronous and finish without awaiting, so two players acting at once are handled one after the
other on the server's single event loop.
"""
import random
import secrets
from collections.abc import Callable
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.domain.multiplayer.match import MatchError, Outcome, play, resign, to_play
from app.infrastructure.models import Match, Player

ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no 0/O, 1/I/L: codes are read aloud and typed on phones
CODE_LENGTH = 6
OPEN = ("waiting", "playing")
MAX_WAITING = 5  # open invites per player, so nobody can fill the table with empty rooms


def _code(db: Session) -> str:
    while True:
        code = "".join(secrets.choice(ALPHABET) for _ in range(CODE_LENGTH))
        if db.scalar(select(Match.id).where(Match.code == code)) is None:
            return code


def normalise(code: str) -> str:
    return code.strip().upper().replace("-", "").replace(" ", "")


def get(db: Session, code: str) -> Match:
    m = db.scalar(select(Match).where(Match.code == normalise(code)))
    if m is None:
        raise LookupError("No game has that code.")
    return m


def seat_of(m: Match, player_id: str) -> int | None:
    return 0 if m.seat0_id == player_id else 1 if m.seat1_id == player_id else None


def create(db: Session, player: Player, game: str, public: bool = False) -> Match:
    waiting = db.scalars(select(Match.id).where(Match.host_id == player.id, Match.status == "waiting")).all()
    if len(waiting) >= MAX_WAITING:
        raise MatchError(f"You already have {MAX_WAITING} open invites. Cancel one first.")
    m = Match(code=_code(db), game=game, public=public, host_id=player.id, seat0_id=player.id, moves=[])
    db.add(m)
    db.commit()
    return m


def join(db: Session, player: Player, code: str) -> Match:
    """Take the free seat. Who moves first is decided by a coin toss when the second player arrives."""
    m = get(db, code)
    if seat_of(m, player.id) is not None:
        return m
    if m.status != "waiting":
        raise MatchError("This game already has two players." if m.status != "cancelled" else "This invite was cancelled.")
    first, second = (m.host_id, player.id) if random.random() < 0.5 else (player.id, m.host_id)
    m.seat0_id, m.seat1_id, m.status = first, second, "playing"
    db.commit()
    return m


def quick_match(db: Session, player: Player, game: str, online: Callable[[str, str], bool]) -> Match:
    """Join the longest-waiting open room whose host is still connected, or open one and wait in it."""
    mine = db.scalar(select(Match).where(Match.host_id == player.id, Match.public, Match.game == game, Match.status == "waiting"))
    if mine is not None:
        return mine
    rooms = db.scalars(select(Match).where(Match.public, Match.game == game, Match.status == "waiting",
                                           Match.host_id != player.id).order_by(Match.created_at)).all()
    for room in rooms:
        if online(room.code, room.host_id):
            return join(db, player, room.code)
    return create(db, player, game, public=True)


def cancel(db: Session, player: Player, code: str) -> Match:
    m = get(db, code)
    if m.host_id != player.id or m.status != "waiting":
        raise MatchError("Only the host can cancel a game that has not started.")
    m.status = "cancelled"
    db.commit()
    return m


def _finish(m: Match, outcome: Outcome) -> None:
    m.status, m.winner, m.reason = "over", outcome.winner, outcome.reason


def move(db: Session, player: Player, code: str, cell: int) -> Match:
    m = get(db, code)
    seat = _playing_seat(m, player)
    m.moves, outcome = play(m.game, m.moves, seat, cell)
    if outcome:
        _finish(m, outcome)
    db.commit()
    return m


def give_up(db: Session, player: Player, code: str) -> Match:
    m = get(db, code)
    _finish(m, resign(m.game, m.moves, _playing_seat(m, player)))
    db.commit()
    return m


def rematch(db: Session, m: Match) -> Match:
    """Both players asked for another game: same players, seats swapped so the other player moves first."""
    if m.rematch_code:
        return get(db, m.rematch_code)
    new = Match(code=_code(db), game=m.game, public=False, host_id=m.host_id, seat0_id=m.seat1_id, seat1_id=m.seat0_id,
                status="playing", moves=[])
    db.add(new)
    m.rematch_code = new.code
    db.commit()
    return new


def _playing_seat(m: Match, player: Player) -> int:
    seat = seat_of(m, player.id)
    if seat is None:
        raise MatchError("You are not playing in this game.")
    if m.status == "waiting":
        raise MatchError("Wait for your opponent to join.")
    if m.status != "playing":
        raise MatchError("The game is over.")
    return seat


def active(db: Session, player: Player) -> list[Match]:
    return list(db.scalars(select(Match).where(Match.status.in_(OPEN), or_(Match.seat0_id == player.id, Match.seat1_id == player.id))
                           .order_by(Match.updated_at.desc()).limit(10)))


def view(db: Session, m: Match, viewer_id: str, online: set[str] | None = None, rematch_from: set[str] | None = None) -> dict[str, Any]:
    """What one player sees. Player ids stay on the server; only seats, names and flags are sent."""
    online, rematch_from = online or set(), rematch_from or set()

    def seat(pid: str | None, n: int) -> dict[str, Any] | None:
        p = db.get(Player, pid) if pid else None
        return None if p is None else {"seat": n, "name": p.display_name, "guest": p.email is None, "online": pid in online,
                                       "rematch": pid in rematch_from}

    return {"code": m.code, "game": m.game, "public": m.public, "status": m.status, "you": seat_of(m, viewer_id),
            "host": m.host_id == viewer_id, "players": [seat(m.seat0_id, 0), seat(m.seat1_id, 1)], "moves": m.moves,
            "to_play": to_play(m.game, m.moves) if m.status == "playing" else None, "winner": m.winner, "reason": m.reason,
            "rematch_code": m.rematch_code}
