import random

from fastapi.testclient import TestClient

from app.domain.agents.connect4_search import C4Agent
from app.domain.games.connect4 import ConnectFour, from_moves
from app.main import app

client = TestClient(app)
game = ConnectFour()


def test_rules_detect_every_kind_of_four() -> None:
    assert from_moves([0, 1, 0, 1, 0, 1, 0]).won  # vertical
    assert from_moves([0, 0, 1, 1, 2, 2, 3]).won  # horizontal
    assert from_moves([0, 1, 1, 2, 3, 2, 2, 3, 3, 6, 3]).won  # diagonal
    assert not from_moves([0, 1, 0, 1, 0, 1]).won


def test_full_column_and_bad_moves_are_illegal() -> None:
    for bad in ([0] * 7, [7], [-1]):
        try:
            from_moves(bad)
        except ValueError:
            continue
        raise AssertionError(f"{bad} should be illegal")


def test_agent_takes_the_win_and_blocks() -> None:
    agent = C4Agent(depth=4)
    assert agent.choose_move(game, from_moves([0, 6, 1, 6, 2, 5])) == 3  # red completes 0-1-2-3
    assert agent.choose_move(game, from_moves([0, 6, 1, 6, 5, 6])) == 6  # yellow threatens column 6 vertically


def test_depth_limited_agent_beats_random_play() -> None:
    rng = random.Random(5)
    for side in (0, 1):
        for _ in range(6):
            agent, state = C4Agent(depth=4, rng=rng), game.initial_state()
            while not game.is_terminal(state):
                move = agent.choose_move(game, state) if game.to_play(state) == side else rng.choice(game.legal_moves(state))
                state = game.apply(state, move)
            assert game.utility(state, side) > 0


def test_api_move_and_validation() -> None:
    res = client.post("/games/connect4/move", json={"moves": [3, 3], "level": "easy"})
    assert res.status_code == 200 and 0 <= res.json()["move"] <= 6
    assert client.post("/games/connect4/move", json={"moves": [0] * 7}).status_code == 422


def test_connect4_games_are_recorded_after_replay() -> None:
    token = client.post("/auth/guest").json()["token"]
    h = {"Authorization": f"Bearer {token}"}
    cols = [0, 1, 0, 1, 0, 1, 0]  # red wins vertically; red = human here
    moves = [{"cell": c, "by": "human" if i % 2 == 0 else "ai"} for i, c in enumerate(cols)]
    body = {"agent": "search", "label": "Search AI · easy", "human_mark": 1, "moves": moves}
    saved = client.post("/history/connect4", json=body, headers=h).json()
    assert saved["game"] == "connect4" and saved["result"] == "win"
    moves[1]["by"] = "human"
    assert client.post("/history/connect4", json={**body, "moves": moves}, headers=h).status_code == 422
