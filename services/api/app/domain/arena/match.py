import random
import time
from typing import Any

from app.domain.arena.agents import roster
from app.domain.games.connect4 import ConnectFour
from app.domain.games.tictactoe import TicTacToe


def play_games(game_id: str, a_id: str, b_id: str, games: int, seed: int, offset: int, budget_s: float = 8.0) -> dict[str, Any]:
    """Play up to `games` games between agents A and B and report them from A's side.

    Game number `offset + k` decides who moves first (A on even numbers), so a long match splits fairly
    across requests. Both games open with random moves so that near-deterministic agents do not repeat themselves.
    Stops early if the time budget is spent; the caller continues from `offset + played`.
    """
    specs = {s.id: s for s in roster(game_id)}
    spec_a, spec_b = specs[a_id], specs[b_id]
    game = TicTacToe() if game_id == "tictactoe" else ConnectFour()
    opening = 1 if game_id == "tictactoe" else 2
    rng = random.Random(seed * 1_000_003 + offset)
    totals = {"a": [0, 0.0, 0], "b": [0, 0.0, 0]}  # moves, milliseconds, positions searched
    per_move: dict[str, dict[str, list[float]]] = {"a": {"ms": [], "nodes": []}, "b": {"ms": [], "nodes": []}}
    results: list[dict[str, Any]] = []
    start = time.perf_counter()
    for k in range(games):
        index = offset + k
        a_first = index % 2 == 0
        a, b = spec_a.build(rng), spec_b.build(rng)
        by_player = {0: ("a", a), 1: ("b", b)} if a_first else {0: ("b", b), 1: ("a", a)}
        state, plies, played = game.initial_state(), 0, []
        while not game.is_terminal(state):
            side, agent = by_player[game.to_play(state)]
            if plies < opening:
                move = rng.choice(game.legal_moves(state))
            else:
                move = agent.choose_move(game, state)
                totals[side][0] += 1
                totals[side][1] += getattr(agent, "elapsed_ms", 0.0)
                totals[side][2] += getattr(agent, "nodes", 0)
                per_move[side]["ms"].append(round(getattr(agent, "elapsed_ms", 0.0), 3))
                per_move[side]["nodes"].append(getattr(agent, "nodes", 0))
            played.append(move)
            state = game.apply(state, move)
            plies += 1
        utility = game.utility(state, 0 if a_first else 1)  # from A's point of view
        results.append({"index": index, "a_first": a_first, "score": 1.0 if utility > 0 else 0.0 if utility < 0 else 0.5, "plies": plies, "moves": played, "opening": opening})
        if time.perf_counter() - start > budget_s:
            break
    summary = lambda t: {"moves": t[0], "avg_ms": round(t[1] / t[0], 2) if t[0] else 0.0, "avg_nodes": round(t[2] / t[0]) if t[0] else 0}  # noqa: E731
    return {"played": len(results), "results": results, "a": {"label": spec_a.label, **summary(totals["a"]), "total_ms": totals["a"][1], "total_nodes": totals["a"][2], **per_move["a"]},
            "b": {"label": spec_b.label, **summary(totals["b"]), "total_ms": totals["b"][1], "total_nodes": totals["b"][2], **per_move["b"]}}
