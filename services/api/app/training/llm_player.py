"""Run the "language model as a player" experiment and store the result for the Arena page.

Run it where the model keys are set, which is the API container on the server:
    docker compose exec api python -m app.training.llm_player
    docker compose exec api python -m app.training.llm_player --ttt-games 2 --c4-games 1   (a quick, cheaper run)

It uses the same free quota as the coach, so the run is capped (--max-calls) and paced (--pace seconds between calls).
If the cap is reached, or the providers stay unavailable, the games played so far are still stored, marked as partial.
An engine baseline plays the same opponents at no cost, so the model's numbers have something to be compared with.
"""
import argparse
import os
import random
import time
from typing import Any

from app.domain.analysis.review import review
from app.domain.arena.agents import roster
from app.domain.arena.llm_player import MAX_TRIES, LLMPlayer, play_game, summarise
from app.domain.coach.llm_coach import Chat
from app.domain.coach.tools import GameKind, Position

KIND = "llm-player"
OPPONENTS: dict[GameKind, list[str]] = {"tictactoe": ["random", "search-hard"], "connect4": ["random", "search-easy"]}
BASELINE: dict[GameKind, str] = {"tictactoe": "search-medium", "connect4": "search-medium"}
CONDITIONS = ("board", "board+legal")
EXAMPLES_PER_CONDITION = 2  # rejected replies kept to show, per game kind and condition


class OutOfCalls(Exception):
    """The run's call cap was reached, or the providers stayed unavailable."""


def paced_chat(base: Chat, max_calls: int, pace: float, waits: int = 4) -> tuple[Chat, dict[str, int]]:
    from app.infrastructure.llm import LLMUnavailable
    used = {"calls": 0}

    def chat(messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None) -> dict[str, Any]:
        for attempt in range(waits + 1):
            if used["calls"] >= max_calls:
                raise OutOfCalls(f"the cap of {max_calls} calls was reached")
            time.sleep(pace)
            used["calls"] += 1
            try:
                return base(messages, tools)
            except LLMUnavailable as exc:
                if attempt == waits:
                    raise OutOfCalls(f"the providers stayed unavailable ({exc})") from exc
                time.sleep(30)  # a rate limit: wait for the provider to come back
        raise OutOfCalls("unreachable")
    return chat, used


def engine(kind: GameKind, agent_id: str, rng: random.Random) -> Any:
    spec = next(s for s in roster(kind) if s.id == agent_id)
    agent = spec.build(rng)

    def move(moves: list[int]) -> int:
        pos = Position.build(kind, moves)
        return int(agent.choose_move(pos.game, pos.state))
    return move, spec.label


def score(kind: GameKind, games: list[tuple[list[int], str, bool]]) -> dict[str, Any]:
    """Results plus the engine's verdict on the measured player's moves (the "human" side of the review)."""
    acc, counts = [], {"mistake": 0, "blunder": 0}
    for moves, _, first in games:
        r = review(kind, [("human" if (i % 2 == 0) == first else "ai", m) for i, m in enumerate(moves)])
        acc.append(r["summary"]["human"]["accuracy"])
        for label in counts:
            counts[label] += r["summary"]["human"]["counts"].get(label, 0)
    return {"games": len(games), "wins": sum(g[1] == "win" for g in games), "draws": sum(g[1] == "draw" for g in games),
            "losses": sum(g[1] == "loss" for g in games), "accuracy": round(sum(acc) / len(acc), 1) if acc else None, **counts}


def run(chat: Chat, sizes: dict[GameKind, int], seed: int = 7, log: Any = print) -> dict[str, Any]:
    """Play every game kind x condition x opponent, alternating who moves first. Stops cleanly at OutOfCalls."""
    rng = random.Random(seed)
    rows, examples, stopped = [], [], ""
    for kind, n in sizes.items():
        for condition in CONDITIONS:
            for opp_id in OPPONENTS[kind]:
                if stopped:
                    break
                player = LLMPlayer(kind, chat, condition, rng)  # type: ignore[arg-type]
                games: list[tuple[list[int], str, bool]] = []
                label = next(s.label for s in roster(kind) if s.id == opp_id)
                for g in range(n):
                    opponent, _ = engine(kind, opp_id, rng)
                    try:
                        moves, result = play_game(kind, player, opponent, llm_first=g % 2 == 0)
                    except OutOfCalls as exc:
                        stopped = str(exc)
                        break
                    games.append((moves, result, g % 2 == 0))
                    log(f"{kind} {condition} vs {label}: game {g + 1} {result}")
                if games:
                    rows.append({"game": kind, "condition": condition, "opponent": label, **score(kind, games), **summarise(player.log)})
                have = sum(e["game"] == kind and e["condition"] == condition for e in examples)
                examples += player.examples[: max(0, EXAMPLES_PER_CONDITION - have)]
    baseline = []
    for kind, n in sizes.items():
        for opp_id in OPPONENTS[kind]:
            games = []
            me, me_label = engine(kind, BASELINE[kind], rng)
            for g in range(max(n, 2) * 2):
                opponent, label = engine(kind, opp_id, rng)
                moves, result = _engine_game(kind, me, opponent, g % 2 == 0)
                games.append((moves, result, g % 2 == 0))
            baseline.append({"game": kind, "player": me_label, "opponent": label, **score(kind, games), "first_try_illegal_rate": 0.0})
    return {"rows": rows, "baseline": baseline, "examples": examples, "stopped_early": stopped}


def _engine_game(kind: GameKind, me: Any, opponent: Any, first: bool) -> tuple[list[int], str]:
    class Same:  # an engine in the LLM player's seat, so play_game decides the result the same way
        def choose(self, moves: list[int]) -> int:
            return int(me(moves))
    return play_game(kind, Same(), opponent, first)  # type: ignore[arg-type]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ttt-games", type=int, default=4, help="Tic-Tac-Toe games per opponent and condition")
    ap.add_argument("--c4-games", type=int, default=2, help="Connect Four games per opponent and condition")
    ap.add_argument("--max-calls", type=int, default=200)
    ap.add_argument("--pace", type=float, default=4.0, help="seconds between model calls")
    args = ap.parse_args()
    os.environ["LLM_DAILY_LIMIT"] = str(args.max_calls + 10)  # this process only; the API keeps its own budget

    from app.infrastructure import llm
    from app.infrastructure.db import SessionLocal, init_db
    from app.infrastructure.models import Experiment
    if not llm.configured():
        raise SystemExit("No language model is configured (GROQ_API_KEY / OPENROUTER_API_KEY). Run this inside the API container.")
    models = [{"provider": p.name, "model": p.model} for p in llm.configured()]
    chat, used = paced_chat(lambda m, t: llm.chat(m, t), args.max_calls, args.pace)
    t0 = time.time()
    data = run(chat, {"tictactoe": args.ttt_games, "connect4": args.c4_games})
    data.update({"models": models, "reasoning_effort": "low", "calls": used["calls"], "minutes": round((time.time() - t0) / 60, 1),
                 "sizes": {"tictactoe": args.ttt_games, "connect4": args.c4_games}, "max_tries": MAX_TRIES})
    init_db()
    with SessionLocal() as db:
        db.add(Experiment(kind=KIND, data=data))
        db.commit()
    print(f"Stored. {used['calls']} calls in {data['minutes']} min." + (f" Stopped early: {data['stopped_early']}." if data["stopped_early"] else ""))


if __name__ == "__main__":
    main()
