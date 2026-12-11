from fastapi.testclient import TestClient

from app.domain.arena.agents import roster
from app.domain.arena.rating import elo_gap, ratings, wilson
from app.main import app

client = TestClient(app)


def play(game: str, a: str, b: str, games: int = 10, offset: int = 0) -> dict:
    res = client.post("/arena/play", json={"game": game, "a": a, "b": b, "games": games, "seed": 3, "offset": offset})
    assert res.status_code == 200
    return res.json()


def test_every_agent_is_listed_and_buildable() -> None:
    import random

    for game in ("tictactoe", "connect4"):
        listed = client.get(f"/arena/agents?game={game}").json()
        assert {a["id"] for a in listed} == {s.id for s in roster(game)} and len(listed) >= 7
        for spec in roster(game):
            assert spec.build(random.Random(1)) is not None


def test_every_game_is_recorded_move_by_move() -> None:
    from app.domain.games.tictactoe import TicTacToe, winner

    r = play("tictactoe", "search-hard", "random", 4)
    for g in r["results"]:
        assert len(g["moves"]) == g["plies"] and g["opening"] == 1
        state = TicTacToe().initial_state()
        for m in g["moves"]:
            state = TicTacToe().apply(state, m)  # replays legally
        assert (winner(state.board) == 0) == (g["score"] == 0.5)
    assert len(r["a"]["ms"]) == r["a"]["moves"] and len(r["b"]["nodes"]) == r["b"]["moves"]


def test_stronger_agents_beat_weaker_ones_in_both_games() -> None:
    ttt = play("tictactoe", "search-hard", "random", 20)
    assert ttt["played"] == 20 and all(r["score"] >= 0.5 for r in ttt["results"])  # perfect play never loses
    c4 = play("connect4", "search-medium", "random", 10)
    assert sum(r["score"] for r in c4["results"]) >= 9
    assert c4["a"]["avg_nodes"] > 0 and c4["b"]["avg_nodes"] == 0  # random does not search


def test_colours_alternate_and_matches_split_across_requests() -> None:
    first, second = play("tictactoe", "reflex", "random", 4, 0), play("tictactoe", "reflex", "random", 4, 4)
    assert [r["a_first"] for r in first["results"] + second["results"]] == [True, False] * 4
    assert [r["index"] for r in second["results"]] == [4, 5, 6, 7]


def test_arena_rejects_bad_requests() -> None:
    bad = {"game": "tictactoe", "a": "nope", "b": "random", "games": 5, "seed": 1, "offset": 0}
    assert client.post("/arena/play", json=bad).status_code == 422
    assert client.post("/arena/play", json={**bad, "a": "reflex", "games": 500}).status_code == 422


def test_ratings_recover_the_order_and_elo_maths() -> None:
    records = [{"a": "x", "b": "y", "wins_a": 18, "draws": 2, "wins_b": 0}, {"a": "y", "b": "z", "wins_a": 15, "draws": 0, "wins_b": 5},
               {"a": "x", "b": "z", "wins_a": 20, "draws": 0, "wins_b": 0}]
    ranked = ratings(["x", "y", "z"], records)
    assert [r["id"] for r in ranked] == ["x", "y", "z"] and abs(sum(r["elo"] for r in ranked) / 3 - 1500) < 1e-6
    assert all(0 <= r["points"] / r["games"] <= 1 for r in ranked) and ranked[0]["games"] == 40 and ranked[0]["points"] == 39
    assert abs(elo_gap(0.5)) < 1e-9 and elo_gap(0.76) > 100 and wilson(5, 10)[0] < 0.5 < wilson(5, 10)[1]
    res = client.post("/arena/ratings", json={"agents": ["x", "y", "z"], "records": records, "bootstrap": 100})
    top = res.json()[0]
    assert top["id"] == "x" and top["lo"] <= top["elo"] + 60 and top["lo"] < top["hi"]  # an interval, not a point
    assert client.post("/arena/ratings", json={"agents": ["x", "y"], "records": [{"a": "x", "b": "q", "wins_a": 1, "draws": 0, "wins_b": 0}]}).status_code == 422


def test_runs_are_saved_per_player() -> None:
    h = {"Authorization": f"Bearer {client.post('/auth/guest').json()['token']}"}
    body = {"game": "tictactoe", "kind": "match", "summary": {"a": "Reflex AI", "b": "Random", "share": 0.9}, "data": {"results": [1, 1, 0.5]}}
    saved = client.post("/arena/runs", json=body, headers=h).json()
    assert client.get("/arena/runs", headers=h).json()[0]["id"] == saved["id"]
    assert client.get(f"/arena/runs/{saved['id']}", headers=h).json()["data"] == {"results": [1, 1, 0.5]}
    other = {"Authorization": f"Bearer {client.post('/auth/guest').json()['token']}"}
    assert client.get(f"/arena/runs/{saved['id']}", headers=other).status_code == 404
