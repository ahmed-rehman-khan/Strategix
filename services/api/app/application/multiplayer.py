"""Online matches: rooms, invites, quick match, moves, clocks, draws and abandoned games. The referee
(domain.multiplayer) decides what is legal; this layer stores the result and says who may do what.

All functions are synchronous and finish without awaiting, so two players acting at once are handled one after the
other on the server's single event loop.
"""
import random
import secrets
import time
from collections.abc import Callable
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.domain.multiplayer import clock as clocks
from app.domain.multiplayer import elo
from app.domain.multiplayer.match import MatchError, Outcome, play, resign, to_play
from app.infrastructure.models import Game, Match, Move, Player, Rating

ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no 0/O, 1/I/L: codes are read aloud and typed on phones
CODE_LENGTH = 6
OPEN = ("waiting", "playing")
MAX_WAITING = 5  # open invites per player, so nobody can fill the table with empty rooms
ABANDON_SECONDS = 10  # how long an opponent must stay disconnected before the other player may claim the win


def _code(db: Session) -> str:
    while True:
        code = "".join(secrets.choice(ALPHABET) for _ in range(CODE_LENGTH))
        if db.scalar(select(Match.id).where(Match.code == code)) is None:
            return code


def normalise(code: str) -> str:
    return code.strip().upper().replace("-", "").replace(" ", "")


def get(db: Session, code: str) -> Match:
    """The room, with an expired clock applied first, so every reader sees a game lost on time as lost."""
    m = db.scalar(select(Match).where(Match.code == normalise(code)))
    if m is None:
        raise LookupError("No game has that code.")
    check_time(db, m)
    return m


def seat_of(m: Match, player_id: str) -> int | None:
    return 0 if m.seat0_id == player_id else 1 if m.seat1_id == player_id else None


def create(db: Session, player: Player, game: str, public: bool = False, control: str = "none") -> Match:
    waiting = db.scalars(select(Match.id).where(Match.host_id == player.id, Match.status == "waiting")).all()
    if len(waiting) >= MAX_WAITING:
        raise MatchError(f"You already have {MAX_WAITING} open invites. Cancel one first.")
    m = Match(code=_code(db), game=game, public=public, host_id=player.id, seat0_id=player.id, moves=[], clock=clocks.new(control))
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
    host = db.get(Player, m.host_id)
    m.rated = player.email is not None and host is not None and host.email is not None
    db.commit()
    return m


def quick_match(db: Session, player: Player, game: str, online: Callable[[str, str], bool], control: str = "none") -> Match:
    """Join the longest-waiting open room with the same game and clock whose host is still connected, or open one."""
    same = lambda m: clocks.control_of(m.clock) == control  # noqa: E731
    mine = [m for m in db.scalars(select(Match).where(Match.host_id == player.id, Match.public, Match.game == game,
                                                      Match.status == "waiting")) if same(m)]
    if mine:
        return mine[0]
    rooms = db.scalars(select(Match).where(Match.public, Match.game == game, Match.status == "waiting",
                                           Match.host_id != player.id).order_by(Match.created_at)).all()
    for room in rooms:
        if same(room) and online(room.code, room.host_id):
            return join(db, player, room.code)
    return create(db, player, game, public=True, control=control)


def cancel(db: Session, player: Player, code: str) -> Match:
    m = get(db, code)
    if m.host_id != player.id or m.status != "waiting":
        raise MatchError("Only the host can cancel a game that has not started.")
    m.status = "cancelled"
    db.commit()
    return m


def _finish(db: Session, m: Match, outcome: Outcome, now: float) -> None:
    """End the game: freeze the clocks, update ratings if it was rated, and add it to both players' history."""
    m.status, m.winner, m.reason, m.draw_offer = "over", outcome.winner, outcome.reason, None
    m.clock = clocks.stop(m.clock, now)
    if m.rated:
        _rate(db, m)
    _to_history(db, m)


def _score(m: Match, seat: int) -> float:
    return 0.5 if m.winner is None else 1.0 if m.winner == seat else 0.0


def rating_of(db: Session, player_id: str, game: str) -> Rating:
    r = db.get(Rating, (player_id, game))
    if r is None:
        r = Rating(player_id=player_id, game=game, rating=elo.START, peak=elo.START, games=0, wins=0, draws=0, losses=0)
        db.add(r)
    return r


def _rate(db: Session, m: Match) -> None:
    a, b = rating_of(db, m.seat0_id, m.game), rating_of(db, m.seat1_id, m.game)  # type: ignore[arg-type]
    before = (a.rating, b.rating)
    a.rating, b.rating = elo.update(a.rating, b.rating, _score(m, 0), a.games, b.games)
    for r, seat in ((a, 0), (b, 1)):
        s = _score(m, seat)
        r.games += 1
        r.wins, r.draws, r.losses = r.wins + (s == 1), r.draws + (s == 0.5), r.losses + (s == 0)
        r.peak = max(r.peak, r.rating)
    m.rating_change = {"delta": [a.rating - before[0], b.rating - before[1]], "after": [a.rating, b.rating]}


def _to_history(db: Session, m: Match) -> None:
    """Save the game in each player's History, from their side: their moves are "human", the opponent's "ai" (the
    column's name predates online play; the History page shows the opponent's name for online games)."""
    if not m.moves:
        return  # resigned or abandoned before anyone moved: nothing to replay
    for seat, pid in ((0, m.seat0_id), (1, m.seat1_id)):
        other = db.get(Player, m.seat1_id if seat == 0 else m.seat0_id)
        s = _score(m, seat)
        g = Game(player_id=pid, game=m.game, agent="online", label=f"Online · {other.display_name if other else 'opponent'}"[:60],
                 human_mark=seat + 1, result="win" if s == 1 else "draw" if s == 0.5 else "loss")
        g.moves = [Move(ply=i, by="human" if i % 2 == seat else "ai", cell=c) for i, c in enumerate(m.moves)]
        db.add(g)


def check_time(db: Session, m: Match, now: float | None = None) -> bool:
    """End the game if the player to move has run out of time. Returns True if it did."""
    now = time.time() if now is None else now
    seat = clocks.expired(m.clock, now) if m.status == "playing" else None
    if seat is None:
        return False
    _finish(db, m, Outcome(1 - seat, "time"), now)
    db.commit()
    return True


def move(db: Session, player: Player, code: str, cell: int) -> Match:
    m = get(db, code)
    seat = _playing_seat(m, player)
    now = time.time()
    m.moves, outcome = play(m.game, m.moves, seat, cell)
    if m.clock is not None:
        m.clock = clocks.after_move(m.clock, seat, now)
    if m.draw_offer is not None and m.draw_offer != seat:
        m.draw_offer = None  # moving instead of answering declines the offer
    if outcome:
        _finish(db, m, outcome, now)
    db.commit()
    return m


def give_up(db: Session, player: Player, code: str) -> Match:
    m = get(db, code)
    _finish(db, m, resign(m.game, m.moves, _playing_seat(m, player)), time.time())
    db.commit()
    return m


def offer_draw(db: Session, player: Player, code: str) -> Match:
    """Offer a draw, or accept the opponent's standing offer."""
    m = get(db, code)
    seat = _playing_seat(m, player)
    if m.draw_offer == 1 - seat:
        _finish(db, m, Outcome(None, "agreed"), time.time())
    elif m.draw_offer is None:
        m.draw_offer = seat
    db.commit()
    return m


def decline_draw(db: Session, player: Player, code: str) -> Match:
    m = get(db, code)
    seat = _playing_seat(m, player)
    if m.draw_offer == 1 - seat:
        m.draw_offer = None
        db.commit()
    return m


def claim(db: Session, player: Player, code: str, opponent_away_s: float) -> Match:
    """Claim the win because the opponent left: they must have been disconnected for ABANDON_SECONDS."""
    m = get(db, code)
    seat = _playing_seat(m, player)
    if opponent_away_s < ABANDON_SECONDS:
        raise MatchError(f"Your opponent may still come back. You can claim the win after {ABANDON_SECONDS} s away.")
    _finish(db, m, Outcome(seat, "abandon"), time.time())
    db.commit()
    return m


def rematch(db: Session, m: Match) -> Match:
    """Both players asked for another game: same players and clock, seats swapped so the other player moves first."""
    if m.rematch_code:
        return get(db, m.rematch_code)
    new = Match(code=_code(db), game=m.game, public=False, host_id=m.host_id, seat0_id=m.seat1_id, seat1_id=m.seat0_id,
                status="playing", moves=[], clock=clocks.new(clocks.control_of(m.clock)), rated=m.rated)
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
    rows = db.scalars(select(Match).where(Match.status.in_(OPEN), or_(Match.seat0_id == player.id, Match.seat1_id == player.id))
                      .order_by(Match.updated_at.desc()).limit(10)).all()
    for m in rows:
        check_time(db, m)
    return [m for m in rows if m.status in OPEN]


def view(db: Session, m: Match, viewer_id: str, online: set[str] | None = None, rematch_from: set[str] | None = None,
         away: Callable[[str], float] | None = None) -> dict[str, Any]:
    """What one player sees. Player ids stay on the server; only seats, names and flags are sent. Clock times are
    the milliseconds left at the moment of sending, so the browser can count down without trusting its own clock."""
    online, rematch_from, now = online or set(), rematch_from or set(), time.time()

    def seat(pid: str | None, n: int) -> dict[str, Any] | None:
        p = db.get(Player, pid) if pid else None
        return None if p is None else {"seat": n, "name": p.display_name, "guest": p.email is None, "online": pid in online,
                                       "away_s": 0 if pid in online or away is None else round(away(pid)),
                                       "rematch": pid in rematch_from}

    clock = None if m.clock is None else {"control": clocks.control_of(m.clock), "left": [clocks.remaining(m.clock, s, now) for s in (0, 1)],
                                           "running": m.clock["running"]}
    return {"code": m.code, "game": m.game, "public": m.public, "status": m.status, "you": seat_of(m, viewer_id),
            "host": m.host_id == viewer_id, "players": [seat(m.seat0_id, 0), seat(m.seat1_id, 1)], "moves": m.moves,
            "to_play": to_play(m.game, m.moves) if m.status == "playing" else None, "winner": m.winner, "reason": m.reason,
            "draw_offer": m.draw_offer, "clock": clock, "rated": bool(m.rated), "rating_change": m.rating_change, "abandon_after_s": ABANDON_SECONDS, "rematch_code": m.rematch_code}
