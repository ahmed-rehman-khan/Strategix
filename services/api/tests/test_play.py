from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.api.play import hub
from app.domain.multiplayer.match import MatchError, play, resign, to_play
from app.main import app

client = TestClient(app)


def guest() -> tuple[str, dict[str, str]]:
    token = client.post("/auth/guest").json()["token"]
    return token, {"Authorization": f"Bearer {token}"}


def state(ws: Any) -> dict[str, Any]:
    """Read messages until the next room state (skipping errors is the caller's job)."""
    while True:
        msg = ws.receive_json()
        if msg["type"] == "state":
            return msg["room"]
        if msg["type"] == "error":
            raise AssertionError(msg["message"])


def test_referee_checks_turn_legality_and_results() -> None:
    with pytest.raises(MatchError, match="not your turn"):
        play("tictactoe", [], 1, 4)
    with pytest.raises(MatchError, match="not legal"):
        play("tictactoe", [4], 1, 4)
    moves, out = play("tictactoe", [0, 3, 1, 4], 0, 2)  # X completes the top row
    assert moves == [0, 3, 1, 4, 2] and out is not None and out.winner == 0 and out.reason == "line"
    assert to_play("tictactoe", moves) is None
    _, draw = play("tictactoe", [0, 4, 8, 1, 7, 6, 2, 5], 0, 3)
    assert draw is not None and draw.winner is None and draw.reason == "full"
    with pytest.raises(MatchError, match="not legal"):
        play("connect4", [3] * 6, 0, 3)  # full column
    assert resign("connect4", [3], 0).winner == 1


def test_invite_join_and_full_game_over_sockets() -> None:
    t1, h1 = guest()
    t2, h2 = guest()
    room = client.post("/play/rooms", json={"game": "tictactoe"}, headers=h1).json()
    code = room["code"]
    assert room["status"] == "waiting" and room["you"] == 0 and room["players"][1] is None
    assert client.post(f"/play/rooms/{code.lower()}/join", headers=h2).json()["status"] == "playing"  # codes ignore case
    _, h3 = guest()
    assert client.post(f"/play/rooms/{code}/join", headers=h3).status_code == 409  # room is full

    with client.websocket_connect(f"/play/ws/{code}") as a, client.websocket_connect(f"/play/ws/{code}") as b:
        a.send_json({"type": "hello", "token": t1})
        first = state(a)
        b.send_json({"type": "hello", "token": t2})
        state(a)
        seen = state(b)
        assert all(p["online"] for p in seen["players"]) and "id" not in str(seen["players"])  # ids never leave the server
        sock = {first["you"]: a, 1 - first["you"]: b}
        mover = sock[seen["to_play"]]
        other = sock[1 - seen["to_play"]]
        other.send_json({"type": "move", "move": 0})
        assert other.receive_json() == {"type": "error", "message": "It is not your turn."}
        for i, cell in enumerate([0, 3, 1, 4, 2]):
            (mover if i % 2 == 0 else other).send_json({"type": "move", "move": cell})
            state(a)
            end = state(b)
        assert end["status"] == "over" and end["winner"] == seen["to_play"] and end["reason"] == "line"

        a.send_json({"type": "rematch"})
        state(a)
        assert state(b)["players"][first["you"]]["rematch"] is True
        b.send_json({"type": "rematch"})
        state(a)
        new_code = state(b)["rematch_code"]
    again = client.get(f"/play/rooms/{new_code}", headers=h1).json()
    assert again["status"] == "playing" and again["you"] == 1 - first["you"]  # seats swap for the rematch
    assert not hub.online(code)  # sockets closed, room left


def test_strangers_and_bad_tokens_are_refused() -> None:
    _, h1 = guest()
    t3, _ = guest()
    code = client.post("/play/rooms", json={"game": "connect4"}, headers=h1).json()["code"]
    for token in (t3, "not-a-token"):
        with client.websocket_connect(f"/play/ws/{code}") as ws:
            ws.send_json({"type": "hello", "token": token})
            assert ws.receive_json()["fatal"] is True
    assert client.get("/play/rooms/ZZZZZZ", headers=h1).status_code == 404


def test_quick_match_pairs_only_with_a_connected_host() -> None:
    t1, h1 = guest()
    _, h2 = guest()
    _, h3 = guest()
    waiting = client.post("/play/quick", json={"game": "connect4"}, headers=h1).json()
    assert waiting["status"] == "waiting" and waiting["public"]
    assert client.post("/play/quick", json={"game": "connect4"}, headers=h1).json()["code"] == waiting["code"]  # no duplicates
    # The host is not connected yet, so a second player gets a new room instead of a ghost.
    ghost = client.post("/play/quick", json={"game": "connect4"}, headers=h2).json()
    assert ghost["code"] != waiting["code"]
    client.post(f"/play/rooms/{ghost['code']}/cancel", headers=h2)
    with client.websocket_connect(f"/play/ws/{waiting['code']}") as ws:
        ws.send_json({"type": "hello", "token": t1})
        state(ws)
        paired = client.post("/play/quick", json={"game": "connect4"}, headers=h3).json()
        assert paired["code"] == waiting["code"] and paired["status"] == "playing"
        assert state(ws)["status"] == "playing"  # the host hears about it at once


def test_resign_ends_the_game_and_cancel_is_host_only() -> None:
    t1, h1 = guest()
    t2, h2 = guest()
    code = client.post("/play/rooms", json={"game": "tictactoe"}, headers=h1).json()["code"]
    assert client.post(f"/play/rooms/{code}/cancel", headers=h2).status_code == 409
    client.post(f"/play/rooms/{code}/join", headers=h2)
    with client.websocket_connect(f"/play/ws/{code}") as ws:
        ws.send_json({"type": "hello", "token": t2})
        me = state(ws)["you"]
        ws.send_json({"type": "resign"})
        end = state(ws)
    assert end["status"] == "over" and end["winner"] == 1 - me and end["reason"] == "resign"
    assert client.get("/play/mine", headers=h1).json() == []


def test_open_invites_are_capped() -> None:
    _, h = guest()
    for _ in range(5):
        assert client.post("/play/rooms", json={"game": "tictactoe"}, headers=h).status_code == 200
    assert client.post("/play/rooms", json={"game": "tictactoe"}, headers=h).status_code == 409


def test_backup_connection_plays_a_whole_game_without_sockets() -> None:
    t1, h1 = guest()
    _, h2 = guest()
    code = client.post("/play/rooms", json={"game": "tictactoe"}, headers=h1).json()["code"]
    client.post(f"/play/rooms/{code}/join", headers=h2)
    with client.websocket_connect(f"/play/ws/{code}") as ws:  # one player on a socket, the other polling
        ws.send_json({"type": "hello", "token": t1})
        state(ws)
        seen = client.get(f"/play/rooms/{code}?poll=true", headers=h2).json()
        assert all(p["online"] for p in seen["players"])
        assert state(ws)["players"][seen["you"]]["online"]  # the socket player hears the poller arrive
        headers = {seen["you"]: h2, 1 - seen["you"]: h1}
        first, second = headers[seen["to_play"]], headers[1 - seen["to_play"]]
        assert client.post(f"/play/rooms/{code}/act", json={"type": "move", "move": 0}, headers=second).status_code == 409
        for i, cell in enumerate([0, 3, 1, 4, 2]):
            r = client.post(f"/play/rooms/{code}/act", json={"type": "move", "move": cell}, headers=first if i % 2 == 0 else second)
            assert r.status_code == 200 and r.json()["moves"][-1] == cell
        assert r.json()["status"] == "over" and r.json()["winner"] == seen["to_play"]
        assert state(ws)["moves"] == [0]  # the socket player was told about every move as it happened
    _, h3 = guest()
    assert client.post(f"/play/rooms/{code}/act", json={"type": "resign"}, headers=h3).status_code == 409
