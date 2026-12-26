"""Online play: REST for the lobby (create, quick match, join, cancel) and one WebSocket per room for the game itself.

Socket protocol (JSON):
  client -> {"type": "hello", "token": "..."} first, within 10 s (the token is sent in a message, not the URL,
            so it never appears in access logs)
  client -> {"type": "move", "move": n} | {"type": "resign"} | {"type": "rematch"} | {"type": "ping"}
  server -> {"type": "state", "room": {...}} to every connected player after any change
  server -> {"type": "error", "message": "..."} to the sender only; {"type": "pong"}
The socket authenticates with a bearer token, not a cookie, so cross-site socket hijacking does not apply.
"""
import asyncio
import time
from collections import defaultdict
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import current_player
from app.application import multiplayer as mp
from app.domain.multiplayer.match import GameName, MatchError
from app.infrastructure.db import SessionLocal, get_db
from app.infrastructure.models import Player
from app.infrastructure.security import read_token

router = APIRouter(prefix="/play", tags=["online"])
HELLO_SECONDS = 10
SEEN_SECONDS = 6  # a player on the backup (polling) connection counts as online this long after their last poll


class Hub:
    """Who is connected to which room. Lives in memory: the API runs as one process, and a restart only drops the
    connections (the games themselves are in the database, and clients reconnect)."""

    def __init__(self) -> None:
        self.rooms: dict[str, dict[WebSocket, str]] = defaultdict(dict)
        self.rematch: dict[str, set[str]] = defaultdict(set)
        self.seen: dict[tuple[str, str], float] = {}  # (room, player) -> last poll, for clients without a socket

    def online(self, code: str) -> set[str]:
        now = time.monotonic()
        polling = {pid for (c, pid), t in self.seen.items() if c == code and now - t < SEEN_SECONDS}
        return set(self.rooms.get(code, {}).values()) | polling

    def saw(self, code: str, player_id: str) -> bool:
        """Note a poll. Returns True when the player was not counted as online just before, so others can be told."""
        was = player_id in self.online(code)
        self.seen[(code, player_id)] = time.monotonic()
        stale = [k for k, t in self.seen.items() if time.monotonic() - t > 10 * SEEN_SECONDS]
        for k in stale:
            del self.seen[k]
        return not was

    def is_online(self, code: str, player_id: str) -> bool:
        return player_id in self.online(code)

    def add(self, code: str, ws: WebSocket, player_id: str) -> None:
        self.rooms[code][ws] = player_id

    def remove(self, code: str, ws: WebSocket) -> None:
        self.rooms.get(code, {}).pop(ws, None)
        if not self.rooms.get(code):
            self.rooms.pop(code, None)

    async def broadcast(self, code: str) -> None:
        conns = list(self.rooms.get(code, {}).items())
        if not conns:
            return
        with SessionLocal() as db:
            m = mp.get(db, code)
            views = {pid: mp.view(db, m, pid, self.online(code), self.rematch.get(code)) for _, pid in conns}
        for ws, pid in conns:
            try:
                await ws.send_json({"type": "state", "room": views[pid]})
            except Exception:  # noqa: BLE001  (a socket closing mid-send is cleaned up by its own handler)
                pass


hub = Hub()


class NewRoom(BaseModel):
    game: GameName


def _refuse(exc: Exception) -> HTTPException:
    return HTTPException(404 if isinstance(exc, LookupError) else 409, str(exc))


@router.post("/rooms")
def create_room(body: NewRoom, player: Player = Depends(current_player), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        return mp.view(db, mp.create(db, player, body.game), player.id)
    except MatchError as exc:
        raise _refuse(exc) from exc


@router.post("/quick")
async def quick(body: NewRoom, player: Player = Depends(current_player), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        m = mp.quick_match(db, player, body.game, hub.is_online)
    except MatchError as exc:
        raise _refuse(exc) from exc
    await hub.broadcast(m.code)
    return mp.view(db, m, player.id, hub.online(m.code))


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
    return mp.view(db, m, player.id, hub.online(m.code), hub.rematch.get(m.code))


class Action(BaseModel):
    type: Literal["move", "resign", "rematch"]
    move: int | None = None


@router.post("/rooms/{code}/act")
async def act(code: str, body: Action, player: Player = Depends(current_player), db: Session = Depends(get_db)) -> dict[str, Any]:
    """The backup connection's way to move, resign or ask for a rematch; the same checks as the socket."""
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
    return mp.view(db, mp.get(db, m.code), player.id, hub.online(m.code), hub.rematch.get(m.code))


@router.post("/rooms/{code}/join")
async def join(code: str, player: Player = Depends(current_player), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        m = mp.join(db, player, code)
    except (MatchError, LookupError) as exc:
        raise _refuse(exc) from exc
    await hub.broadcast(m.code)
    return mp.view(db, m, player.id, hub.online(m.code))


@router.post("/rooms/{code}/cancel")
async def cancel(code: str, player: Player = Depends(current_player), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        m = mp.cancel(db, player, code)
    except (MatchError, LookupError) as exc:
        raise _refuse(exc) from exc
    await hub.broadcast(m.code)
    return mp.view(db, m, player.id)


@router.get("/mine")
def mine(player: Player = Depends(current_player), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    return [mp.view(db, m, player.id, hub.online(m.code)) for m in mp.active(db, player)]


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


def _act(code: str, pid: str, msg: dict[str, Any]) -> bool:
    """Apply one message. Returns True when the room changed and everyone needs the new state."""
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
    return True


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
                changed = _act(code, pid, msg)
            except (MatchError, LookupError) as exc:
                await ws.send_json({"type": "error", "message": str(exc)})
                continue
            if changed:
                await hub.broadcast(code)
    except (WebSocketDisconnect, ValueError):
        pass
    finally:
        hub.remove(code, ws)
        await hub.broadcast(code)
