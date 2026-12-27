"""Online play: REST for the lobby (create, quick match, join, cancel) and one WebSocket per room for the game itself.

Socket protocol (JSON):
  client -> {"type": "hello", "token": "..."} first, within 10 s (the token is sent in a message, not the URL,
            so it never appears in access logs)
  client -> {"type": "move", "move": n} | "resign" | "draw" (offer or accept) | "decline" | "claim" | "rematch" | "ping"
  server -> {"type": "state", "room": {...}} to every connected player after any change
  server -> {"type": "error", "message": "..."} to the sender only; {"type": "pong"}
The socket authenticates with a bearer token, not a cookie, so cross-site socket hijacking does not apply.
When a browser cannot open the socket it uses the backup: GET /rooms/{code}?poll=true and POST /rooms/{code}/act.
"""
import asyncio
import time
from collections import defaultdict
from collections.abc import Callable, Coroutine
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import current_player
from app.application import multiplayer as mp
from app.domain.multiplayer import clock as clocks
from app.domain.multiplayer.match import GameName, MatchError
from app.infrastructure.db import SessionLocal, get_db
from app.infrastructure.models import Match, Player, Rating
from app.infrastructure.security import read_token

router = APIRouter(prefix="/play", tags=["online"])
HELLO_SECONDS = 10
SEEN_SECONDS = 6  # a player on the backup (polling) connection counts as online this long after their last poll


class Hub:
    """Who is connected to which room, and since when someone has been away. Lives in memory: the API runs as one
    process, and a restart only drops the connections (the games are in the database, and clients reconnect)."""

    def __init__(self) -> None:
        self.rooms: dict[str, dict[WebSocket, str]] = defaultdict(dict)
        self.rematch: dict[str, set[str]] = defaultdict(set)
        self.seen: dict[tuple[str, str], float] = {}  # (room, player) -> last poll, for clients without a socket
        self.left: dict[tuple[str, str], float] = {}  # (room, player) -> when their last socket closed
        self.timers: dict[tuple[str, str], asyncio.Task[None]] = {}

    def online(self, code: str) -> set[str]:
        now = time.monotonic()
        polling = {pid for (c, pid), t in self.seen.items() if c == code and now - t < SEEN_SECONDS}
        return set(self.rooms.get(code, {}).values()) | polling

    def is_online(self, code: str, player_id: str) -> bool:
        return player_id in self.online(code)

    def away(self, code: str) -> Callable[[str], float]:
        """Seconds each player has been disconnected from this room (since the server started, if never seen)."""
        def seconds(pid: str) -> float:
            if pid in self.online(code):
                return 0.0
            marks = [t for t in (self.left.get((code, pid)), (self.seen[(code, pid)] + SEEN_SECONDS) if (code, pid) in self.seen else None) if t]
            if not marks:  # never seen in this room since the server started: count from the moment we first notice
                self.left[(code, pid)] = time.monotonic()
                return 0.0
            return time.monotonic() - max(marks)
        return seconds

    def view(self, db: Session, m: Match, pid: str) -> dict[str, Any]:
        return mp.view(db, m, pid, self.online(m.code), self.rematch.get(m.code), self.away(m.code))

    def saw(self, code: str, player_id: str) -> bool:
        """Note a poll. Returns True when the player was not counted as online just before, so others can be told."""
        was = player_id in self.online(code)
        now = time.monotonic()
        self.seen[(code, player_id)] = now
        for k in [k for k, t in self.seen.items() if now - t > 10 * SEEN_SECONDS]:
            del self.seen[k]
        self.later((code, "seen"), SEEN_SECONDS + 0.5, lambda: self.broadcast(code))  # tell the others if polls stop
        return not was

    def add(self, code: str, ws: WebSocket, player_id: str) -> None:
        self.rooms[code][ws] = player_id

    def remove(self, code: str, ws: WebSocket) -> None:
        pid = self.rooms.get(code, {}).pop(ws, None)
        if pid and pid not in self.rooms.get(code, {}).values():
            self.left[(code, pid)] = time.monotonic()
        if not self.rooms.get(code):
            self.rooms.pop(code, None)

    def later(self, key: tuple[str, str], delay: float, job: Callable[[], Coroutine[Any, Any, None]]) -> None:
        """Run `job` after `delay` seconds, replacing any job already waiting under the same key."""
        old = self.timers.pop(key, None)
        if old:
            old.cancel()

        async def run() -> None:
            await asyncio.sleep(delay)
            self.timers.pop(key, None)
            await job()
        self.timers[key] = asyncio.get_running_loop().create_task(run())

    async def broadcast(self, code: str) -> None:
        conns = list(self.rooms.get(code, {}).items())
        with SessionLocal() as db:
            m = mp.get(db, code)  # applies an expired clock
            views = {pid: self.view(db, m, pid) for _, pid in conns}
            running = m.clock["running"] if m.status == "playing" and m.clock else None
            if running is not None:  # wake up when the mover's time runs out, so everyone sees it at once
                self.later((code, "clock"), clocks.remaining(m.clock, running, time.time()) / 1000 + 0.05, lambda: self.broadcast(code))  # type: ignore[arg-type]
        for ws, pid in conns:
            try:
                await ws.send_json({"type": "state", "room": views[pid]})
            except Exception:  # noqa: BLE001  (a socket closing mid-send is cleaned up by its own handler)
                pass


hub = Hub()
Control = Literal["none", "1+1", "3+2", "5+3", "10+5"]


class NewRoom(BaseModel):
    game: GameName
    control: Control = "none"


def _refuse(exc: Exception) -> HTTPException:
    return HTTPException(404 if isinstance(exc, LookupError) else 409, str(exc))


@router.post("/rooms")
def create_room(body: NewRoom, player: Player = Depends(current_player), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        return hub.view(db, mp.create(db, player, body.game, control=body.control), player.id)
    except MatchError as exc:
        raise _refuse(exc) from exc


@router.post("/quick")
async def quick(body: NewRoom, player: Player = Depends(current_player), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        m = mp.quick_match(db, player, body.game, hub.is_online, body.control)
    except MatchError as exc:
        raise _refuse(exc) from exc
    await hub.broadcast(m.code)
    return hub.view(db, m, player.id)


@router.get("/rooms/{code}")
async def room(code: str, poll: bool = False, player: Player = Depends(current_player), db: Session = Depends(get_db)) -> dict[str, Any]:
    """The room as this player sees it. With poll=true this is the backup connection, used when a browser or network
    cannot open the socket: the page asks every second or so and the player counts as connected meanwhile."""
    try:
        m = mp.get(db, code)
    except LookupError as exc:
        raise _refuse(exc) from exc
    if poll and mp.seat_of(m, player.id) is not None and hub.saw(m.code, player.id):
        await hub.broadcast(m.code)
    return hub.view(db, m, player.id)


class Action(BaseModel):
    type: Literal["move", "resign", "draw", "decline", "claim", "rematch"]
    move: int | None = None


@router.post("/rooms/{code}/act")
async def act(code: str, body: Action, player: Player = Depends(current_player), db: Session = Depends(get_db)) -> dict[str, Any]:
    """The backup connection's way to send what the socket would; the same checks."""
    try:
        m = mp.get(db, code)
        if mp.seat_of(m, player.id) is None:
            raise MatchError("You are not playing in this game.")
        hub.saw(m.code, player.id)
        _act(m.code, player.id, body.model_dump(exclude_none=True))
    except (MatchError, LookupError) as exc:
        raise _refuse(exc) from exc
    await hub.broadcast(m.code)
    db.expire_all()
    return hub.view(db, mp.get(db, m.code), player.id)


@router.post("/rooms/{code}/join")
async def join(code: str, player: Player = Depends(current_player), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        m = mp.join(db, player, code)
    except (MatchError, LookupError) as exc:
        raise _refuse(exc) from exc
    await hub.broadcast(m.code)
    return hub.view(db, m, player.id)


@router.post("/rooms/{code}/cancel")
async def cancel(code: str, player: Player = Depends(current_player), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        m = mp.cancel(db, player, code)
    except (MatchError, LookupError) as exc:
        raise _refuse(exc) from exc
    await hub.broadcast(m.code)
    return hub.view(db, m, player.id)


@router.get("/leaderboard")
def leaderboard(game: GameName, player: Player = Depends(current_player), db: Session = Depends(get_db)) -> dict[str, Any]:
    """The top 20 rated players for one game, and where the caller stands."""
    rows = db.execute(select(Rating, Player.display_name).join(Player, Player.id == Rating.player_id)
                      .where(Rating.game == game, Rating.games > 0).order_by(Rating.rating.desc(), Rating.games.desc())).all()
    entries = [{"rank": i + 1, "name": name, "rating": r.rating, "peak": r.peak, "games": r.games, "wins": r.wins, "draws": r.draws,
                "losses": r.losses, "you": r.player_id == player.id} for i, (r, name) in enumerate(rows)]
    return {"top": entries[:20], "you": next((e for e in entries if e["you"]), None), "guest": player.email is None}


@router.get("/mine")
def mine(player: Player = Depends(current_player), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    return [hub.view(db, m, player.id) for m in mp.active(db, player)]


async def _hello(ws: WebSocket, code: str) -> tuple[str, str] | None:
    """Authenticate the socket. Returns (room code, player id), or None after telling the client why not."""
    try:
        msg = await asyncio.wait_for(ws.receive_json(), HELLO_SECONDS)
    except (asyncio.TimeoutError, ValueError, WebSocketDisconnect):
        return None
    pid = read_token(str(msg.get("token", ""))) if isinstance(msg, dict) and msg.get("type") == "hello" else None
    with SessionLocal() as db:
        try:
            m = mp.get(db, code)
        except LookupError:
            await ws.send_json({"type": "error", "fatal": True, "message": "No game has that code."})
            return None
        if pid is None or db.get(Player, pid) is None:
            await ws.send_json({"type": "error", "fatal": True, "message": "Sign-in expired. Reload the page."})
            return None
        if mp.seat_of(m, pid) is None:
            await ws.send_json({"type": "error", "fatal": True, "message": "You are not playing in this game."})
            return None
        return m.code, pid


def _act(code: str, pid: str, msg: dict[str, Any]) -> None:
    """Apply one request from a player; raises MatchError when the referee refuses it."""
    kind = msg.get("type")
    with SessionLocal() as db:
        player = db.get(Player, pid)
        if player is None:
            raise MatchError("Sign-in expired. Reload the page.")
        if kind == "move":
            if not isinstance(msg.get("move"), int):
                raise MatchError("That move is not legal.")
            mp.move(db, player, code, msg["move"])
        elif kind == "resign":
            mp.give_up(db, player, code)
        elif kind == "draw":
            mp.offer_draw(db, player, code)
        elif kind == "decline":
            mp.decline_draw(db, player, code)
        elif kind == "claim":
            m = mp.get(db, code)
            seat = mp.seat_of(m, pid)
            other = m.seat1_id if seat == 0 else m.seat0_id
            mp.claim(db, player, code, hub.away(code)(other) if other else 0.0)
        elif kind == "rematch":
            m = mp.get(db, code)
            if m.status != "over":
                raise MatchError("Finish this game first.")
            hub.rematch[code].add(pid)
            if {m.seat0_id, m.seat1_id} <= hub.rematch[code]:
                mp.rematch(db, m)
                hub.rematch.pop(code, None)
        else:
            raise MatchError("Unknown request.")


@router.websocket("/ws/{code}")
async def room_socket(ws: WebSocket, code: str) -> None:
    await ws.accept()
    who = await _hello(ws, mp.normalise(code))
    if who is None:
        await ws.close(code=4401)
        return
    code, pid = who
    hub.add(code, ws, pid)
    await hub.broadcast(code)
    try:
        while True:
            msg = await ws.receive_json()
            if not isinstance(msg, dict):
                continue
            if msg.get("type") == "ping":
                await ws.send_json({"type": "pong"})
                continue
            try:
                _act(code, pid, msg)
            except (MatchError, LookupError) as exc:
                await ws.send_json({"type": "error", "message": str(exc)})
                continue
            await hub.broadcast(code)
    except (WebSocketDisconnect, ValueError):
        pass
    finally:
        hub.remove(code, ws)
        await hub.broadcast(code)
