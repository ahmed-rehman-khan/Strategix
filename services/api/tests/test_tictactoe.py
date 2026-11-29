import random

from fastapi.testclient import TestClient

from app.domain.agents.minimax import MinimaxAgent
from app.domain.games.tictactoe import TicTacToe
from app.main import app

client = TestClient(app)


def play(ai_first: bool, seed: int) -> float:
    rng = random.Random(seed)
    game = TicTacToe()
    state = game.initial_state()
    agent: MinimaxAgent = MinimaxAgent(rng=rng)
    ai = 0 if ai_first else 1
    while not game.is_terminal(state):
        if game.to_play(state) == ai:
            move = agent.choose_move(game, state)
        else:
            move = rng.choice(game.legal_moves(state))
        state = game.apply(state, move)
    return game.utility(state, ai)


def test_master_never_loses() -> None:
    for seed in range(25):
        assert play(True, seed) >= 0
        assert play(False, seed) >= 0


def test_alpha_beta_matches_minimax_with_fewer_nodes() -> None:
    game = TicTacToe()
    state = game.apply(game.initial_state(), 4)
    plain: MinimaxAgent = MinimaxAgent(alpha_beta=False)
    pruned: MinimaxAgent = MinimaxAgent(alpha_beta=True)
    plain.choose_move(game, state)
    pruned.choose_move(game, state)
    assert plain.value == pruned.value
    assert pruned.nodes < plain.nodes


def test_api_returns_legal_cell() -> None:
    board = [1, 0, 0, 0, 0, 0, 0, 0, 0]
    res = client.post("/games/tictactoe/move", json={"board": board, "level": "master"})
    assert res.status_code == 200
    assert board[res.json()["move"]] == 0


def test_api_rejects_bad_boards() -> None:
    url = "/games/tictactoe/move"
    assert client.post(url, json={"board": [2, 2, 2, 0, 0, 0, 0, 0, 0]}).status_code == 422
    assert client.post(url, json={"board": [1, 1, 1, 2, 2, 0, 0, 0, 0]}).status_code == 422
