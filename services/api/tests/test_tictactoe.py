import random

from fastapi.testclient import TestClient

from app.domain.agents.minimax import MinimaxAgent
from app.domain.games.tictactoe import TicTacToe, TTTState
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


def test_takes_the_win_and_blocks_threats() -> None:
    game, agent = TicTacToe(), MinimaxAgent()
    assert agent.choose_move(game, TTTState((1, 1, 0, 2, 2, 0, 0, 0, 0))) == 2
    assert agent.choose_move(game, TTTState((1, 1, 0, 2, 0, 0, 0, 0, 0))) == 2


def test_always_takes_an_immediate_win() -> None:
    rng = random.Random(7)
    game = TicTacToe()
    agent: MinimaxAgent = MinimaxAgent(rng=rng)
    checked = 0
    for _ in range(300):
        s = game.initial_state()
        for _ in range(rng.randint(0, 6)):
            if game.is_terminal(s):
                break
            s = game.apply(s, rng.choice(game.legal_moves(s)))
        if game.is_terminal(s):
            continue
        me = game.to_play(s)
        wins = [m for m in game.legal_moves(s) if game.utility(game.apply(s, m), me) > 0]
        if wins:
            assert agent.choose_move(game, s) in wins
            checked += 1
    assert checked > 20
