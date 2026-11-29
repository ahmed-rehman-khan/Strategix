import random

from fastapi.testclient import TestClient

from app.domain.agents.qlearning import QAgent, load_model
from app.domain.agents.ttt_reflex import ReflexAgent
from app.domain.games.tictactoe import TicTacToe, TTTState
from app.main import app

client = TestClient(app)
URL = "/games/tictactoe/move"


def test_reflex_wins_then_blocks() -> None:
    game, agent = TicTacToe(), ReflexAgent()
    assert agent.choose_move(game, TTTState((1, 1, 0, 2, 2, 0, 0, 0, 0))) == 2
    assert agent.reason == "win"
    assert agent.choose_move(game, TTTState((1, 1, 0, 2, 0, 0, 0, 0, 0))) == 2
    assert agent.reason == "block"


def test_trained_learner_improves_and_never_loses_to_perfect_play() -> None:
    versions = load_model()["versions"]
    assert versions["v1"]["win_vs_random"] < versions["v3"]["win_vs_random"]
    assert versions["v3"]["loss_vs_perfect"] == 0
    game = TicTacToe()
    agent = QAgent(versions["v3"]["q"], random.Random(3))
    rival = random.Random(4)
    for side in (0, 1):
        for _ in range(40):
            state = game.initial_state()
            while not game.is_terminal(state):
                move = agent.choose_move(game, state) if game.to_play(state) == side else rival.choice(game.legal_moves(state))
                state = game.apply(state, move)
            assert game.utility(state, side) >= 0


def test_api_serves_every_agent_type() -> None:
    board = [1, 0, 0, 0, 0, 0, 0, 0, 0]
    for body in ({"agent": "reflex"}, {"agent": "learner", "version": "v2"}, {"agent": "search", "level": "easy"}):
        res = client.post(URL, json={"board": board, **body})
        assert res.status_code == 200
        assert board[res.json()["move"]] == 0


def test_models_endpoint_reports_training() -> None:
    data = client.get("/games/tictactoe/models").json()
    assert [v["id"] for v in data["versions"]] == ["v1", "v2", "v3"]
    assert len(data["curve"]) >= 5


def test_regression_endpoint_reports_fit_and_overfitting_table() -> None:
    data = client.get("/games/tictactoe/models/regression?degree=3").json()
    assert 0 <= data["r2"] <= 1 and len(data["fit"]) > 10 and len(data["table"]) == 5
    r2s = [r["r2"] for r in data["table"]]
    assert all(b >= a - 1e-6 for a, b in zip(r2s, r2s[1:]))  # more terms never fit the training points worse


def test_compare_shows_pruning_and_same_value() -> None:
    res = client.post("/games/tictactoe/compare", json={"board": [0, 0, 0, 0, 1, 0, 0, 0, 0]}).json()
    assert res["same_value"] and res["alphabeta"]["nodes"] < res["minimax"]["nodes"]
    assert client.post("/games/tictactoe/compare", json={"board": [0] * 9}).status_code == 422


def test_benchmark_lists_every_agent() -> None:
    rows = client.get("/games/tictactoe/benchmark").json()
    assert len(rows) == 7
    by_id = {r["id"]: r for r in rows}
    assert by_id["search-easy"]["win_vs_random"] < by_id["search-hard"]["win_vs_random"]
    assert by_id["search-hard"]["loss_vs_perfect"] == 0
