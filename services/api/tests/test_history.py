from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)
WIN = [
    {"cell": 0, "by": "human"}, {"cell": 3, "by": "ai", "value": 0.0, "reason": "solid", "nodes": 12, "time_ms": 1.5},
    {"cell": 1, "by": "human"}, {"cell": 4, "by": "ai"}, {"cell": 2, "by": "human"},
]


def guest() -> dict[str, str]:
    res = client.post("/auth/guest").json()
    return {"Authorization": f"Bearer {res['token']}"}


def test_requires_a_token() -> None:
    assert client.get("/history").status_code == 401


def test_records_replays_and_lists_a_game() -> None:
    h = guest()
    body = {"agent": "search", "label": "Search AI · hard", "human_mark": 1, "moves": WIN}
    saved = client.post("/history/tictactoe", json=body, headers=h).json()
    assert saved["result"] == "win" and saved["moves"] == 5
    detail = client.get(f"/history/{saved['id']}", headers=h).json()
    assert [m["cell"] for m in detail["moves"]] == [0, 3, 1, 4, 2]
    assert client.get("/history", headers=h).json()[0]["id"] == saved["id"]
    assert client.get("/history/stats", headers=h).json()["wins"] == 1
    assert client.get(f"/history/{saved['id']}", headers=guest()).status_code == 404  # not someone else's


def test_rejects_forged_games() -> None:
    h = guest()
    illegal = [{"cell": 0, "by": "human"}, {"cell": 0, "by": "ai"}]
    unfinished = WIN[:3]
    for moves in (illegal, unfinished):
        body = {"agent": "reflex", "label": "Reflex AI", "human_mark": 1, "moves": moves}
        assert client.post("/history/tictactoe", json=body, headers=h).status_code == 422


def test_guest_upgrades_to_account_and_keeps_games() -> None:
    h = guest()
    body = {"agent": "reflex", "label": "Reflex AI", "human_mark": 1, "moves": WIN}
    client.post("/history/tictactoe", json=body, headers=h)
    reg = {"username": "Ada_L", "email": "Ada@Example.com", "password": "correct horse"}
    up = client.post("/auth/register", json=reg, headers=h).json()
    assert up["player"]["is_guest"] is False and up["player"]["display_name"] == "Ada_L"
    other = {**reg, "email": "other@example.com", "username": "ada_l"}
    assert client.post("/auth/register", json=other, headers=guest()).status_code == 409  # username taken, any case
    assert client.post("/auth/register", json={**reg, "username": "ada2"}, headers=guest()).status_code == 409  # email taken
    reserved = {**reg, "username": "Guest_9", "email": "g@example.com"}
    assert client.post("/auth/register", json=reserved, headers=guest()).status_code == 422
    for who in ("ada@example.com", "ada_l"):
        token = client.post("/auth/login", json={"identifier": who, "password": "correct horse"}).json()["token"]
        assert len(client.get("/history", headers={"Authorization": f"Bearer {token}"}).json()) == 1
    assert client.post("/auth/login", json={"identifier": "ada_l", "password": "wrong password"}).status_code == 401


def test_decisions_list_ai_moves_with_the_position_they_saw() -> None:
    h = guest()
    ttt = [{"cell": 0, "by": "human"}, {"cell": 3, "by": "ai", "value": 0.0, "reason": "solid", "nodes": 12, "time_ms": 1.5, "scores": {"3": 0.0}},
           {"cell": 1, "by": "human"}, {"cell": 4, "by": "ai", "reason": "slip", "nodes": 9, "time_ms": 0.8}, {"cell": 2, "by": "human"}]
    client.post("/history/tictactoe", json={"agent": "search", "label": "Search AI · hard", "human_mark": 1, "moves": ttt}, headers=h)
    c4 = [{"cell": c, "by": "human" if i % 2 == 0 else "ai", "nodes": 5} for i, c in enumerate([0, 1, 0, 1, 0, 1, 0])]
    client.post("/history/connect4", json={"agent": "search", "label": "Search AI · easy", "human_mark": 1, "moves": c4}, headers=h)
    rows = client.get("/history/decisions", headers=h).json()
    assert len(rows) == 5 and {r["game"] for r in rows} == {"tictactoe", "connect4"}
    first = next(r for r in rows if r["game"] == "tictactoe" and r["ply"] == 1)
    assert first["before"] == [1, 0, 0, 0, 0, 0, 0, 0, 0] and first["cell"] == 3 and first["scores"] == {"3": 0.0}
    last_c4 = next(r for r in rows if r["game"] == "connect4" and r["ply"] == 5)
    assert last_c4["before"] == [0, 1, 0, 1, 0]
    assert len(client.get("/history/decisions?game=connect4", headers=h).json()) == 3
    assert client.get("/history/decisions", headers=guest()).json() == []
    assert client.get("/history/decisions").status_code == 401
