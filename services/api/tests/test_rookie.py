import random

from fastapi.testclient import TestClient

from app.domain.agents.chess_rookie import Rookie, fen_material, material, parse, piece_values, train
from app.domain.games.chess import Position, encode
from app.main import app

client = TestClient(app)
# 1.e4 e5 2.Ba6?? : the bishop can be taken for free by the b7 pawn or the b8 knight.
FREE_BISHOP = [encode(12, 28), encode(52, 36), encode(5, 40)]


def guest() -> dict[str, str]:
    return {"Authorization": f"Bearer {client.post('/auth/guest').json()['token']}"}


def _lesson(n: int = 300) -> str:
    """Synthetic positions where the side with more material won: enough for the weights to come out positive."""
    rng = random.Random(1)
    pieces = "PNBRQ"
    rows = ["fen,result"]
    for _ in range(n):
        extra = rng.choice(pieces)
        white_up = rng.random() < 0.5
        row = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR"
        # remove one piece of that kind from the side that is behind
        if white_up:
            row = row.replace(extra.lower(), "1", 1)
        else:
            row = row[::-1].replace(extra, "1", 1)[::-1]
        rows.append(f"{row} w - - 0 1,{'1-0' if white_up else '0-1'}")
    return "\n".join(rows)


def test_material_counts_agree() -> None:
    p = Position.from_moves(FREE_BISHOP)
    assert material(p) == fen_material(p.fen()) == [0, 0, 0, 0, 0]
    p.make(encode(49, 40))  # bxa6
    assert material(p) == [0, 0, -1, 0, 0]


def test_untrained_rookie_sees_every_move_as_even_and_picks_at_random() -> None:
    p = Position.from_moves(FREE_BISHOP)
    choice = Rookie().choose(p, random.Random(0))
    assert choice.random_pick and set(choice.scores.values()) == {0.5}


def test_trained_rookie_takes_the_free_piece_and_keeps_its_own() -> None:
    X, y, skipped = parse(_lesson())
    result = train(X, y)
    assert skipped == 0 and all(w > 0 for w in result["weights"])
    assert result["loss_after"] < result["loss_before"] and result["accuracy"] > 0.9
    values = piece_values(result["weights"])
    assert values is not None and values[0] == 1
    rookie = Rookie(result["weights"])
    for seed in range(5):
        choice = Rookie(result["weights"]).choose(Position.from_moves(FREE_BISHOP), random.Random(seed))
        assert choice.move % 64 == 40  # captures on a6
    # it does not hang its queen either: after 1.e4 e5 2.Qh5, no queen move to a square the black pieces can take
    p = Position.from_moves([encode(12, 28), encode(52, 36), encode(3, 39), encode(62, 45)])  # 1.e4 e5 2.Qh5 Nf6 (attacks h5)
    assert rookie.choose(p, random.Random(0)).move // 64 % 64 == 39  # the queen moves away


def test_bad_files_are_refused_with_a_reason() -> None:
    h = guest()
    r = client.post("/rookie/train", json={"name": "x.csv", "text": "hello\nworld"}, headers=h)
    assert r.status_code == 422 and "at least 20" in r.json()["detail"]
    junk = "\n".join(["nonsense"] * 30 + [f"{'8/' * 7}8 w - - 0 1,1-0"] * 20)
    assert "could not be read" in client.post("/rookie/train", json={"text": junk}, headers=h).json()["detail"]


def test_api_trains_plays_and_resets_per_player() -> None:
    h, other = guest(), guest()
    start = client.get("/rookie", headers=h).json()
    assert start["trained"] is False and start["weights"] == [0, 0, 0, 0, 0] and start["values"] is None
    before = client.post("/rookie/move", json={"moves": FREE_BISHOP}, headers=h).json()
    assert before["trained"] is False and before["tied"] == before["considered"] and before["options"][0]["chance"] == 0.5
    trained = client.post("/rookie/train", json={"name": "lesson.csv", "text": _lesson()}, headers=h).json()
    assert trained["trained"] and trained["values"][0] == 1 and trained["training"]["positions"] == 300
    assert trained["training"]["file"] == "lesson.csv" and len(trained["training"]["curve"]) > 5
    after = client.post("/rookie/move", json={"moves": FREE_BISHOP}, headers=h).json()
    assert after["san"] in ("bxa6", "Nxa6") and after["options"][0]["played"] and after["options"][0]["chance"] > 0.5
    assert all("reply" in o for o in after["options"])  # each option names the reply it expects
    t = trained["training"]
    assert len(t["history"]) == 1 and t["history"][0]["file"] == "lesson.csv"
    assert t["baseline"] is not None and sum(t["confusion"].values()) > 0 and len(t["curve"][-1]["weights"]) == 5
    assert all(0 <= b["actual"] <= 1 and b["n"] > 0 for b in t["calibration"])
    knight = next(e for e in t["evidence"] if e["piece"] == "knight")
    assert knight["up"]["n"] + knight["level"]["n"] + knight["down"]["n"] == 300
    again = client.post("/rookie/train", json={"name": "second.csv", "text": _lesson()}, headers=h).json()
    assert [r["file"] for r in again["training"]["history"]] == ["second.csv", "lesson.csv"]  # newest first
    assert client.get("/rookie", headers=other).json()["trained"] is False  # each player has their own
    assert client.post("/rookie/reset", headers=h).json()["trained"] is False
    assert client.get("/rookie", headers=h).json()["trained"] is False
    assert client.post("/rookie/move", json={"moves": []}).status_code == 401


def test_review_judges_each_move_with_the_current_weights() -> None:
    h = guest()
    blunder = FREE_BISHOP + [encode(49, 40)]  # ...bxa6 takes the free bishop
    untrained = client.post("/rookie/review", json={"moves": blunder}, headers=h).json()
    assert untrained["trained"] is False and len(untrained["plies"]) == 5 and untrained["plies"][-1]["final"]
    assert all(x["verdict"] == "pick" and x["white_chance"] == 0.5 for x in untrained["plies"][:-1])  # every move looks equal
    client.post("/rookie/train", json={"name": "lesson.csv", "text": _lesson()}, headers=h)
    r = client.post("/rookie/review", json={"moves": blunder}, headers=h).json()
    bishop_move, capture = r["plies"][2], r["plies"][3]
    assert bishop_move["san"] == "Ba6" and bishop_move["verdict"] in ("mistake", "blunder") and bishop_move["lost"] > 0.08
    assert capture["verdict"] == "pick" and capture["options"][0]["best"] and capture["nodes"] > capture["considered"]
    assert r["plies"][-1]["white_chance"] < 0.5 and r["biggest"]["san"] == "Ba6"  # down a bishop
    assert r["white"]["counts"]["pick"] >= 1 and 0 <= r["black"]["agreement"] <= 1
    assert client.post("/rookie/review", json={"moves": [0]}, headers=h).status_code == 422
