"""Train Tic-Tac-Toe Q-learning agents by self-play.

Run from services/api:  python -m app.training.tictactoe_qlearning
Writes app/models/tictactoe_qlearning.json (three model versions plus a learning curve).
"""
import argparse
import json
import random
import time
from datetime import datetime, timezone

from app.domain.agent import Agent, SearchBudget
from app.domain.agents.minimax import MinimaxAgent
from app.domain.agents.qlearning import MODEL_PATH, QAgent, Table, encode
from app.domain.game import Game
from app.domain.games.tictactoe import TicTacToe, TTTState, winner
from app.training.history import record


class RandomAgent(Agent[TTTState, int]):
    name = "random"

    def __init__(self, rng: random.Random) -> None:
        self.rng = rng

    def choose_move(self, game: Game[TTTState, int], state: TTTState, budget: SearchBudget = SearchBudget()) -> int:
        return self.rng.choice(list(game.legal_moves(state)))


def self_play(table: Table, episodes: int, start: int, total: int, rng: random.Random, alpha: float = 0.3) -> None:
    """Both sides share one table; the update is negamax-style (the opponent's gain is my loss)."""
    for ep in range(start, start + episodes):
        eps = max(0.05, 1 - ep / (0.6 * total))
        board, mark = [0] * 9, 1
        while True:
            q = table.setdefault(encode(board, mark), [0.0] * 9)
            legal = [i for i, v in enumerate(board) if v == 0]
            if rng.random() < eps:
                a = rng.choice(legal)
            else:
                a = max(legal, key=lambda i: (q[i], rng.random()))
            board[a] = mark
            done = winner(tuple(board)) != 0 or 0 not in board
            if winner(tuple(board)):
                target = 1.0
            elif done:
                target = 0.0
            else:
                nxt = table.setdefault(encode(board, 3 - mark), [0.0] * 9)
                target = -max(nxt[i] for i, v in enumerate(board) if v == 0)
            q[a] += alpha * (target - q[a])
            if done:
                break
            mark = 3 - mark


def play(game: TicTacToe, agents: list[Agent[TTTState, int]]) -> float:
    state = game.initial_state()
    while not game.is_terminal(state):
        state = game.apply(state, agents[game.to_play(state)].choose_move(game, state))
    return game.utility(state, 0)


def evaluate(table: Table, rng: random.Random, games: int = 200, perfect_games: int = 30) -> dict[str, float]:
    game = TicTacToe()
    q: Agent[TTTState, int] = QAgent(table, rng)
    rival: Agent[TTTState, int] = RandomAgent(rng)
    perfect: Agent[TTTState, int] = MinimaxAgent(rng=rng)
    tally = {"win": 0, "draw": 0, "loss": 0}
    for side in (0, 1):
        for _ in range(games):
            u = play(game, [q, rival] if side == 0 else [rival, q]) * (1 if side == 0 else -1)
            tally["win" if u > 0 else "loss" if u < 0 else "draw"] += 1
    lost = 0
    for side in (0, 1):
        for _ in range(perfect_games):
            u = play(game, [q, perfect] if side == 0 else [perfect, q]) * (1 if side == 0 else -1)
            lost += u < 0
    n = 2 * games
    return {
        "win_vs_random": round(tally["win"] / n, 3),
        "draw_vs_random": round(tally["draw"] / n, 3),
        "loss_vs_random": round(tally["loss"] / n, 3),
        "loss_vs_perfect": round(lost / (2 * perfect_games), 3),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--versions", default="300,5000,100000", help="episodes at which v1, v2, v3 are saved")
    args = ap.parse_args()
    version_eps = [int(x) for x in args.versions.split(",")]
    total = max(version_eps)
    marks = sorted(set(version_eps) | {500, 1000, 1500, 2500, 4000, 7000, 10000, 15000, 20000, 30000, 40000, 55000, 70000, 85000})
    marks = [m for m in marks if m <= total]
    rng, table = random.Random(args.seed), {}
    curve, versions, done, t0 = [], {}, 0, time.time()
    for m in marks:
        self_play(table, m - done, done, total, rng)
        done = m
        metrics = evaluate(table, rng)
        curve.append({"episodes": m, **metrics})
        print(m, metrics, f"{time.time() - t0:.0f}s")
        if m in version_eps:
            name = f"v{version_eps.index(m) + 1}"
            versions[name] = {"episodes": m, **metrics, "q": {k: [round(x, 3) for x in v] for k, v in table.items() if any(v)}}
    created = datetime.now(timezone.utc).isoformat(timespec="seconds")
    MODEL_PATH.write_text(json.dumps({"created": created, "versions": versions, "curve": curve}, separators=(",", ":")))
    record("tictactoe-qlearning")


if __name__ == "__main__":
    main()
