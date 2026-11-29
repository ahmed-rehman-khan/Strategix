"""Benchmark every Tic-Tac-Toe agent. Run from services/api:  python -m app.training.benchmark_agents"""
import json
import random
from collections.abc import Callable
from typing import Any

from app.api.tictactoe import LEVELS, MODELS
from app.domain.agent import Agent
from app.domain.agents.minimax import MinimaxAgent
from app.domain.agents.qlearning import QAgent, load_model
from app.domain.agents.ttt_reflex import ReflexAgent
from app.domain.games.tictactoe import TicTacToe, TTTState
from app.training.tictactoe_qlearning import RandomAgent

Builder = Callable[[random.Random], Agent[TTTState, int]]


def run(game: TicTacToe, agent: Agent[TTTState, int], rival: Agent[TTTState, int], side: int, stats: dict[str, float]) -> float:
    agents = [agent, rival] if side == 0 else [rival, agent]
    state = game.initial_state()
    while not game.is_terminal(state):
        mover = agents[game.to_play(state)]
        move = mover.choose_move(game, state)
        if mover is agent:
            stats["moves"] += 1
            stats["nodes"] += getattr(agent, "nodes", 0)
            stats["ms"] += getattr(agent, "elapsed_ms", 0.0)
        state = game.apply(state, move)
    return game.utility(state, side)


def main(games: int = 250, perfect_games: int = 30) -> None:
    model = load_model()["versions"]
    entries: list[tuple[str, str, str, Builder]] = []
    for level, cfg in LEVELS.items():
        entries.append((f"search-{level}", f"Search AI · {level.title()}", "search",
                        lambda r, c=cfg: MinimaxAgent(depth=c["depth"], epsilon=float(c["epsilon"] or 0), rng=r)))  # type: ignore[misc]
    entries.append(("reflex", "Reflex AI", "reflex", lambda r: ReflexAgent(r)))
    for v, m in model.items():
        entries.append((f"learner-{v}", f"Learning AI · {v} ({m['episodes']:,} games)", "learner",
                        lambda r, q=m["q"]: QAgent(q, r)))
    game, rows = TicTacToe(), []
    for ident, label, family, build in entries:
        rng = random.Random(11)
        agent, rnd, perfect = build(rng), RandomAgent(rng), MinimaxAgent(rng=rng)
        stats = {"moves": 0.0, "nodes": 0.0, "ms": 0.0}
        tally = {"win": 0, "draw": 0, "loss": 0}
        for side in (0, 1):
            for _ in range(games):
                u = run(game, agent, rnd, side, stats)
                tally["win" if u > 0 else "loss" if u < 0 else "draw"] += 1
        lost = sum(run(game, agent, perfect, side, {"moves": 0.0, "nodes": 0.0, "ms": 0.0}) < 0 for side in (0, 1) for _ in range(perfect_games))
        n = 2 * games
        row: dict[str, Any] = {
            "id": ident, "label": label, "family": family,
            "win_vs_random": round(tally["win"] / n, 3), "draw_vs_random": round(tally["draw"] / n, 3),
            "loss_vs_random": round(tally["loss"] / n, 3), "loss_vs_perfect": round(lost / (2 * perfect_games), 3),
            "avg_nodes": round(stats["nodes"] / stats["moves"], 1), "avg_ms": round(stats["ms"] / stats["moves"], 3),
        }
        rows.append(row)
        print(label, row["win_vs_random"], row["loss_vs_perfect"], row["avg_nodes"])
    (MODELS / "tictactoe_benchmark.json").write_text(json.dumps(rows, separators=(",", ":")))


if __name__ == "__main__":
    main()
