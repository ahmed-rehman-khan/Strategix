from fastapi.testclient import TestClient

from app.domain.analysis.review import classify, review
from app.main import app

client = TestClient(app)


def seq(cells: list[int]) -> list[tuple[str, int]]:
    return [("human" if i % 2 == 0 else "ai", c) for i, c in enumerate(cells)]


def test_labels_follow_the_probability_lost() -> None:
    assert classify(0.0, 1.0) == "best" and classify(0.04, 0.9) == "good" and classify(0.08, 0.5) == "inaccuracy"
    assert classify(0.4, 0.5) == "mistake" and classify(0.5, 0.0) == "blunder"


def test_tictactoe_review_flags_a_missed_block() -> None:
    r = review("tictactoe", seq([0, 4, 1, 2, 3, 6]))  # X ignores the threat on cell 6 and O wins there
    moves = r["moves"]
    assert moves[4]["label"] == "blunder" and moves[4]["best"] == 6 and moves[4]["p_after"] == 0.0
    assert moves[5]["label"] == "best" and r["critical"][0] == 4
    assert r["summary"]["human"]["accuracy"] < r["summary"]["ai"]["accuracy"]


def test_perfect_tictactoe_play_has_no_mistakes() -> None:
    r = review("tictactoe", seq([4, 0, 2, 6, 3, 5, 1, 7, 8]))  # a drawn game
    assert all(m["label"] in ("best", "forced") for m in r["moves"])


def test_connect4_review_flags_a_missed_block() -> None:
    r = review("connect4", seq([0, 3, 0, 3, 1, 3, 1, 3]))  # red leaves column 3 open and yellow stacks four
    moves = r["moves"]
    assert moves[6]["label"] == "blunder" and moves[6]["best"] == 3 and moves[6]["p_after"] == 0.0 and moves[6]["loss"] > 0.3
    assert moves[7]["label"] == "best"
    assert r["depth"] == 7 and set(r["summary"]) == {"human", "ai"}


def test_analysis_endpoint_caches_and_protects_games() -> None:
    token = client.post("/auth/guest").json()["token"]
    h = {"Authorization": f"Bearer {token}"}
    moves = [{"cell": c, "by": "human" if i % 2 == 0 else "ai"} for i, c in enumerate([0, 4, 1, 2, 3, 6])]
    saved = client.post("/history/tictactoe", json={"agent": "search", "label": "Search AI · hard", "human_mark": 1, "moves": moves}, headers=h).json()
    first = client.get(f"/history/{saved['id']}/analysis", headers=h).json()
    assert first["game"] == "tictactoe" and first["moves"][4]["label"] == "blunder"
    assert client.get(f"/history/{saved['id']}/analysis", headers=h).json() == first  # served from the cache
    other = {"Authorization": f"Bearer {client.post('/auth/guest').json()['token']}"}
    assert client.get(f"/history/{saved['id']}/analysis", headers=other).status_code == 404
