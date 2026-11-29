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
