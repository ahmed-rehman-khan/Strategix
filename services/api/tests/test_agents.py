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
