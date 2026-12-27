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


def test_clock_charges_thinking_time_adds_increment_and_expires() -> None:
    from app.domain.multiplayer import clock as clocks
    c = clocks.new("1+1")
    assert c is not None and clocks.control_of(c) == "1+1" and clocks.new("none") is None
    c = clocks.after_move(c, 0, now=100.0)  # first move is free; the opponent's clock starts
    assert c["running"] == 1 and c["left"] == [60_000, 60_000]
    c = clocks.after_move(c, 1, now=110.0)  # 10 s thinking, +1 s increment
    assert c["left"][1] == 51_000 and c["running"] == 0
    assert clocks.remaining(c, 0, 130.0) == 40_000 and clocks.expired(c, 130.0) is None
    assert clocks.expired(c, 170.5) == 0
    assert clocks.stop(c, 120.0)["left"][0] == 50_000
    c = clocks.after_move(clocks.after_move(clocks.new("1+1"), 0, now=100.0), 1, now=100.5)
    assert c["left"][1] == 60_000  # moved in 0.5 s: the increment cannot lift it above the start


def _started(game: str = "tictactoe", control: str = "none") -> tuple[str, dict[int, dict[str, str]], dict[int, str]]:
    """A started room; returns its code and each seat's auth headers and token."""
    t1, h1 = guest()
    t2, h2 = guest()
    code = client.post("/play/rooms", json={"game": game, "control": control}, headers=h1).json()["code"]
    me = client.post(f"/play/rooms/{code}/join", headers=h2).json()["you"]
    return code, {me: h2, 1 - me: h1}, {me: t2, 1 - me: t1}


def test_losing_on_time(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.application import multiplayer as mp
    code, h, _ = _started(control="1+1")
    assert client.post(f"/play/rooms/{code}/act", json={"type": "move", "move": 4}, headers=h[0]).json()["clock"]["running"] == 1
    real = mp.time.time
    monkeypatch.setattr(mp.time, "time", lambda: real() + 61)
    over = client.get(f"/play/rooms/{code}", headers=h[0]).json()
    assert over["status"] == "over" and over["reason"] == "time" and over["winner"] == 0 and over["clock"]["left"][1] == 0
    assert client.post(f"/play/rooms/{code}/act", json={"type": "move", "move": 0}, headers=h[1]).status_code == 409


def test_draw_offer_is_declined_by_moving_and_can_be_accepted() -> None:
    code, h, _ = _started()
    act = lambda seat, body: client.post(f"/play/rooms/{code}/act", json=body, headers=h[seat]).json()  # noqa: E731
    assert act(1, {"type": "draw"})["draw_offer"] == 1  # an offer can be made on the opponent's turn
    assert act(0, {"type": "move", "move": 4})["draw_offer"] is None  # moving declines the offer
    assert act(0, {"type": "draw"})["draw_offer"] == 0
    assert act(1, {"type": "decline"})["draw_offer"] is None
    act(1, {"type": "draw"})
    end = act(0, {"type": "draw"})  # offering back accepts
    assert end["status"] == "over" and end["reason"] == "agreed" and end["winner"] is None


def test_claiming_a_win_needs_the_opponent_gone_long_enough() -> None:
    import time
    code, h, tokens = _started(game="connect4")
    with client.websocket_connect(f"/play/ws/{code}") as ws:
        ws.send_json({"type": "hello", "token": tokens[1]})
        state(ws)
        ws.close()
    early = client.post(f"/play/rooms/{code}/act", json={"type": "claim"}, headers=h[0])
    assert early.status_code == 409 and "10 s" in early.json()["detail"]
    hub.left[(code, _pid(tokens[1]))] = time.monotonic() - 15
    seen = client.get(f"/play/rooms/{code}", headers=h[0]).json()
    assert seen["players"][1]["away_s"] >= 10 and not seen["players"][1]["online"]
    won = client.post(f"/play/rooms/{code}/act", json={"type": "claim"}, headers=h[0]).json()
    assert won["status"] == "over" and won["reason"] == "abandon" and won["winner"] == 0


def _pid(token: str) -> str:
    from app.infrastructure.security import read_token
    pid = read_token(token)
    assert pid
    return pid


def test_new_columns_are_added_to_existing_tables(tmp_path: Any) -> None:
    from sqlalchemy import create_engine, inspect, text

    from app.infrastructure.db import Base, add_missing_columns
    eng = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    Base.metadata.create_all(eng)
    with eng.begin() as conn:  # an older database: matches without the clock and draw columns
        conn.execute(text("ALTER TABLE matches DROP COLUMN clock"))
        conn.execute(text("ALTER TABLE matches DROP COLUMN draw_offer"))
    assert sorted(add_missing_columns(eng)) == ["matches.clock", "matches.draw_offer"]
    assert {"clock", "draw_offer"} <= {c["name"] for c in inspect(eng).get_columns("matches")}
    assert add_missing_columns(eng) == []


def _account() -> dict[str, str]:
    import uuid
    g = client.post("/auth/guest").json()["token"]
    n = uuid.uuid4().hex[:8]
    t = client.post("/auth/register", json={"username": f"p{n}", "email": f"{n}@example.com", "password": "correct horse 1"},
                    headers={"Authorization": f"Bearer {g}"}).json()["token"]
    return {"Authorization": f"Bearer {t}"}


def _play_out(h1: dict[str, str], h2: dict[str, str], control: str = "none") -> tuple[str, int]:
    """h1 hosts, h2 joins; whoever moves first wins the top row. Returns the code and the winner's seat."""
    code = client.post("/play/rooms", json={"game": "tictactoe", "control": control}, headers=h1).json()["code"]
    me = client.post(f"/play/rooms/{code}/join", headers=h2).json()["you"]
    h = {me: h2, 1 - me: h1}
    for i, cell in enumerate([0, 3, 1, 4, 2]):
        client.post(f"/play/rooms/{code}/act", json={"type": "move", "move": cell}, headers=h[i % 2])
    return code, 0


def test_rated_games_move_ratings_and_fill_history_and_leaderboard() -> None:
    a, b = _account(), _account()
    code, _ = _play_out(a, b, control="1+1")
    end = client.get(f"/play/rooms/{code}", headers=a).json()
    assert end["rated"] and sorted(end["rating_change"]["delta"]) == [-20, 20] and sorted(end["rating_change"]["after"]) == [1180, 1220]
    winner = a if end["you"] == end["winner"] else b
    loser = b if winner is a else a
    board = client.get("/play/leaderboard?game=tictactoe", headers=winner).json()
    assert board["you"]["rating"] == 1220 and board["you"]["wins"] == 1 and not board["guest"]
    assert client.get("/play/leaderboard?game=tictactoe", headers=loser).json()["you"]["rating"] == 1180
    # Both players get the game in History, from their own side; it stays out of the results against the AI.
    games = client.get("/history", headers=winner).json()
    assert games[0]["agent"] == "online" and games[0]["result"] == "win" and games[0]["label"].startswith("Online · ")
    assert client.get("/history", headers=loser).json()[0]["result"] == "loss"
    assert client.get("/history/stats", headers=winner).json()["games"] == 0
    assert client.post(f"/history/{games[0]['id']}/report", headers=winner).status_code == 409
    assert client.get(f"/history/{games[0]['id']}/analysis", headers=winner).status_code == 200  # the review works
    done = {x["id"] for x in client.get("/profile/achievements", headers=winner).json() if x["done"]}
    assert {"first-game", "online-win", "clock-win"} <= done and "online-ten" not in done


def test_games_with_a_guest_are_not_rated() -> None:
    _, g = guest()
    code, _ = _play_out(_account(), g)
    end = client.get(f"/play/rooms/{code}", headers=g).json()
    assert end["status"] == "over" and not end["rated"] and end["rating_change"] is None
    assert client.get("/play/leaderboard?game=tictactoe", headers=g).json()["guest"] is True
    regular = next(x for x in client.get("/profile/achievements", headers=g).json() if x["id"] == "online-ten")
    assert regular["progress"] == [1, 10]


def _uci(seq: str) -> list[int]:
    from app.domain.games.chess import Position, uci
    p, out = Position.start(), []
    for u in seq.split():
        m = {uci(x): x for x in p.legal_moves()}[u]
        p.make(m)
        out.append(m)
    return out


def test_online_chess_checks_moves_ends_on_checkmate_and_reaches_history() -> None:
    a, b = _account(), _account()
    code = client.post("/play/rooms", json={"game": "chess", "control": "10+5"}, headers=a).json()["code"]
    me = client.post(f"/play/rooms/{code}/join", headers=b).json()["you"]
    h = {me: b, 1 - me: a}
    act = lambda seat, move: client.post(f"/play/rooms/{code}/act", json={"type": "move", "move": move}, headers=h[seat])  # noqa: E731
    fools = _uci("f2f3 e7e5 g2g4 d8h4")
    assert act(1, fools[0]).status_code == 409  # black cannot move first
    assert act(0, 12 * 64 + 36).status_code == 409  # e2-e5 is not a legal move
    for i, m in enumerate(fools[:3]):
        r = act(i % 2, m)
        assert r.status_code == 200 and r.json()["to_play"] == (i + 1) % 2
    assert r.json()["clock"]["control"] == "10+5" and r.json()["clock"]["running"] == 1
    end = act(1, fools[3]).json()
    assert end["status"] == "over" and end["winner"] == 1 and end["reason"] == "checkmate" and end["rated"]
    board = client.get("/play/leaderboard?game=chess", headers=h[1]).json()
    assert board["you"]["rating"] > 1200
    game = client.get("/history", headers=h[1]).json()[0]
    assert game["game"] == "chess" and game["agent"] == "online" and game["result"] == "win"
    review = client.get(f"/history/{game['id']}/analysis", headers=h[1])
    assert review.status_code in (200, 202)  # the chess review runs in the background


def test_online_chess_draw_by_stalemate_is_recognised() -> None:
    from app.domain.multiplayer.match import play
    # A known short stalemate (Sam Loyd, 10 moves).
    seq = _uci("e2e3 a7a5 d1h5 a8a6 h5a5 h7h5 h2h4 a6h6 a5c7 f7f6 c7d7 e8f7 d7b7 d8d3 b7b8 d3h7 b8c8 f7g6")
    moves: list[int] = []
    for i, m in enumerate(seq):
        moves, outcome = play("chess", moves, i % 2, m)
        assert outcome is None
    moves, outcome = play("chess", moves, 0, _uci("e2e3 a7a5 d1h5 a8a6 h5a5 h7h5 h2h4 a6h6 a5c7 f7f6 c7d7 e8f7 d7b7 d8d3 b7b8 d3h7 b8c8 f7g6 c8e6")[-1])
    assert outcome is not None and outcome.winner is None and outcome.reason == "stalemate"
