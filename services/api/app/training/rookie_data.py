"""Make the sample training file for Rookie (see app/domain/agents/chess_rookie.py): positions from engine games,
each labelled with how its game ended.

Run from services/api:
    python -m app.training.rookie_data GAMES SEED OUT.csv [WORKERS]

The games are between two shallow engines that slip now and then (a random move 15% of the time), so material
is won and lost often and the results show what the pieces are worth. A few positions per game are kept (quiet ones:
not in check, not straight after a capture, past the first moves), in game order.
"""
import multiprocessing
import random
import sys

from app.domain.agents.chess_search import ChessAgent
from app.domain.games.chess import Position

MAX_PLIES = 160
PER_GAME = 12


def game(seed: int) -> list[str]:
    rng = random.Random(seed)
    p = Position.start()
    agents = [ChessAgent(depth=1, epsilon=0.15, jitter=30, rng=rng, prune=False) for _ in range(2)]
    fens: list[str] = []
    while p.outcome() is None and len(p._undo) < MAX_PLIES:
        last = p._undo[-1] if p._undo else None
        if len(p._undo) >= 10 and not p.in_check() and not (last and last[1]):
            fens.append(p.fen())
        p.make(agents[p.turn].best(p))
    out = p.outcome()
    result = "1/2-1/2" if out is None or out[1] is None else "1-0" if out[1] == 0 else "0-1"
    keep = sorted(rng.sample(range(len(fens)), min(PER_GAME, len(fens))))
    return [f"{fens[i]},{result}" for i in keep]


def main(games: int, seed: int, out: str, workers: int = 4) -> None:
    with multiprocessing.Pool(workers) as pool:
        rows = [r for g in pool.map(game, range(seed, seed + games)) for r in g]
    with open(out, "w", newline="\n") as f:
        f.write("fen,result\n" + "\n".join(rows) + "\n")
    print(f"{games} games, {len(rows)} positions -> {out}")


if __name__ == "__main__":
    main(int(sys.argv[1]), int(sys.argv[2]), sys.argv[3], int(sys.argv[4]) if len(sys.argv) > 4 else 4)
