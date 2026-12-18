import random

from fastapi.testclient import TestClient

from app.domain.coach.rule_coach import advise
from app.domain.coach.tools import Position, gives_away, threats_after, winning_moves
from app.main import app

client = TestClient(app)


def fired(result: dict) -> set[str]:  # type: ignore[type-arg]
    return {r["id"] for r in result["rules"] if r["fired"]}


def test_tools_find_wins_threats_and_forks() -> None:
    pos = Position.build("tictactoe", [0, 3, 1, 4])  # X on 0,1; O on 3,4; X to move
    assert winning_moves(pos, "me") == [2]
    assert winning_moves(pos, "opponent") == [5]
    corner = Position.build("tictactoe", [0, 4, 8, 1])  # X on two opposite corners, O centre and top
    assert sorted(threats_after(corner, 6)) == [3, 7]  # bottom-left makes two threats at once: a fork


def test_connect4_column_that_gives_the_win_away() -> None:
    # Yellow holds columns 5-7 on the second row while column 4 is empty: red dropping there lets yellow win on top.
    pos = Position.build("connect4", [4, 5, 6, 4, 0, 5, 0, 6])
    assert winning_moves(pos, "opponent") == [] and gives_away(pos) == [3]
    assert "gives_away" in fired(advise("connect4", [4, 5, 6, 4, 0, 5, 0, 6], human_first=True))
    bottom = Position.build("connect4", [0, 6, 1, 6, 2, 5])  # red has three on the bottom row
    assert winning_moves(bottom, "me") == [3]


def test_coach_rules_fire_on_the_right_positions() -> None:
    assert "win_now" in fired(r := advise("tictactoe", [0, 3, 1, 4], human_first=True)) and r["hint"] == 2
    assert "must_block" in fired(r := advise("tictactoe", [0, 4, 1], human_first=False)) and r["hint"] == 2
    fork = advise("tictactoe", [0, 4, 8, 2, 6], human_first=False)  # X threatens 3 and 7
    assert "fork_against" in fired(fork) and fork["outcome"]["verdict"] == "loss"
    win = advise("tictactoe", [0, 1], human_first=True)  # O answered on an edge: X can force a win
    assert "forced_win" in fired(win) and win["line"][0] == win["hint"]
    avoid = advise("tictactoe", [4, 0, 8], human_first=False)
    assert "avoid" in fired(avoid) and set(next(a for a in avoid["advice"] if a["rule"] == "avoid")["cells"]) <= {1, 3, 5, 7}
    blunder = advise("tictactoe", [0, 1, 4], human_first=False)  # O's reply on the top edge was a blunder
    assert "last_move" in fired(blunder)


def test_hint_is_always_legal_and_tool_calls_are_logged() -> None:
    rng = random.Random(3)
    for _ in range(40):
        moves: list[int] = []
        pos = Position.build("tictactoe", moves)
        for _ in range(rng.randrange(0, 8)):
            if pos.over():
                break
            m = rng.choice(pos.legal())
            moves.append(m)
            pos = pos.play(m)
        if pos.over():
            continue
        r = advise("tictactoe", moves, human_first=len(moves) % 2 == 0)
        assert r["hint"] in pos.legal()
        assert r["advice"] and r["steps"][0]["tool"] == "legal_moves"
    c4 = advise("connect4", [3, 3, 2], human_first=False)
    assert c4["hint"] in Position.build("connect4", [3, 3, 2]).legal() and c4["depth"] == 7


def test_coach_and_agents_endpoints() -> None:
    assert client.post("/coach", json={"game": "tictactoe", "moves": [4], "human_first": False}).status_code == 200
    assert client.post("/coach", json={"game": "tictactoe", "moves": [4], "human_first": True}).status_code == 422  # not your turn
    assert client.post("/coach", json={"game": "tictactoe", "moves": [4, 4]}).status_code == 422
    assert client.post("/coach", json={"game": "connect4", "moves": [0] * 7}).status_code == 422
    over = client.post("/coach", json={"game": "tictactoe", "moves": [0, 3, 1, 4, 2], "human_first": False})
    assert over.status_code == 422

    cat = client.get("/agents").json()
    assert set(cat["peas"]) == {"tictactoe", "connect4"} and len(cat["types"]) == 6
    learning = next(t for t in cat["types"] if t["id"] == "learning")
    assert [p["part"] for p in learning["parts"]] == ["Performance element", "Critic", "Learning element", "Problem generator"]

    ttt = client.post("/agents/trace", json={"game": "tictactoe", "moves": [4, 0]}).json()["agents"]
    assert [a["agent"] for a in ttt][0] == "Reflex AI" and all(a["move"] in {1, 2, 3, 5, 6, 7, 8} for a in ttt)
    c4 = client.post("/agents/trace", json={"game": "connect4", "moves": [3]}).json()["agents"]
    assert len(c4) == 4 and all(0 <= a["move"] <= 6 for a in c4)
