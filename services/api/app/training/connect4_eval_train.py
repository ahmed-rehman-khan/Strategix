"""Learn a Connect Four evaluation function from self-play, then test it against the hand-written one.

Run from services/api:
    python -m app.training.connect4_eval_train gen 1500 1    # play 1500 self-play games with seed 1 (repeatable, appends)
    python -m app.training.connect4_eval_train fit [WEIGHT]  # fit the weights (WEIGHT = how much the UCI labels count)
    python -m app.training.connect4_eval_train bench DEPTH GAMES SEED   # head-to-head games, appended to the model file
Everything is expressed from the FIRST player's point of view. Two sources of labels are combined:
  * the UCI Connect-4 positions (8 discs played, labelled with the perfect-play outcome), and
  * self-play positions from every stage of the game (labelled with how that game ended).
"""
import gzip
import json
import random
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from app.domain.agents.connect4_eval import FEATURE_NAMES, MODEL_PATH, HybridEval, LearnedEval, features
from app.domain.agents.connect4_search import C4Agent, evaluate
from app.domain.games.connect4 import ConnectFour
from app.training.history import record

DATA = Path(__file__).resolve().parents[2] / "data" / "connect4_selfplay.npz"
SEED = 7
FINDINGS = [
    "Predicting who wins a position is not the same as choosing good moves. Used on its own, the learned value is a much better predictor of the perfect-play outcome, yet it plays no better than the hand-written evaluation at the depths tested.",
    "Added as a 10% correction to the hand-written evaluation, it keeps the engine level with the hand-written version. Any difference in the benchmark is within the noise of the sample.",
    "An exact lookup of the UCI perfect-play labels for 8-disc positions was also tried during development. It gave no measurable gain at search depths up to 4, because searches that shallow rarely end exactly on a position with 8 discs, so it was not shipped.",
    "The confidence intervals assume independent games. The engines are nearly deterministic and only 2 or 3 opening moves are random, so many games repeat and the intervals are optimistic. Read 'no clear difference' as the safe conclusion.",
]
BLEND = 0.1  # weight of the learned correction, chosen on separate selection games (see the report)
game = ConnectFour()


def selfplay(rng: random.Random) -> tuple[list[tuple[int, int]], float]:
    """Play one varied game. Returns (positions as (mover discs, opponent discs), outcome for the first player)."""
    agents = [C4Agent(depth=3, epsilon=rng.uniform(0.02, 0.12), rng=rng) for _ in range(2)]
    state, positions, opening = game.initial_state(), [], rng.randint(2, 6)  # a random opening for variety
    while not game.is_terminal(state):
        positions.append((state.position, state.position ^ state.mask))
        if state.moves < opening:
            move = rng.choice(game.legal_moves(state))
        else:
            move = agents[state.moves % 2].choose_move(game, state)
        state = game.apply(state, move)
    first = game.utility(state, 0)
    return positions, first


def gen(n: int, seed: int) -> None:
    rng = random.Random(seed * 100_003)
    me, opp, y, gid = [], [], [], []
    t0 = time.time()
    base = int(np.load(DATA)["gid"].max()) + 1 if DATA.exists() else 0
    for g in range(n):
        positions, first = selfplay(rng)
        for ply, (a, b) in enumerate(positions):
            if ply >= 4:  # skip the randomised opening
                me.append(a)
                opp.append(b)
                gid.append(base + g)
                y.append(first if ply % 2 == 0 else -first)  # outcome for the side to move
    if DATA.exists():
        old = np.load(DATA)
        me, opp, y, gid = (np.concatenate([old[k], np.array(v)]) for k, v in (("me", me), ("opp", opp), ("y", y), ("gid", gid)))
    np.savez_compressed(DATA, me=np.array(me, dtype=np.int64), opp=np.array(opp, dtype=np.int64), y=np.array(y, dtype=np.int8), gid=np.array(gid, dtype=np.int32))
    print(f"{n} games in {time.time() - t0:.0f}s; dataset now {len(me)} positions from {len(set(gid))} games")


def ridge(X: np.ndarray, y: np.ndarray, alpha: float, sample_weight: np.ndarray | None = None) -> tuple[np.ndarray, float]:
    mu, sd = X.mean(0), X.std(0) + 1e-9
    Z = (X - mu) / sd
    s = np.ones(len(y)) if sample_weight is None else sample_weight
    r = np.sqrt(s)[:, None]
    yc = y - np.average(y, weights=s)
    w = np.linalg.solve((Z * r).T @ (Z * r) + alpha * np.eye(Z.shape[1]), (Z * r).T @ (yc * r[:, 0]))
    weights = w / sd
    return weights, float(np.average(y, weights=s) - mu @ weights)


def uci_positions() -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """UCI positions as bitboards (first player = x, who is to move) plus perfect-play outcome labels."""
    rows = [line.split(",") for line in gzip.open(DATA.parent / "connect-4.data.gz", "rt").read().split()]
    first, second, y = [], [], []
    for r in rows:
        a = b = 0
        for i, c in enumerate(r[:42]):
            col, row = divmod(i, 6)
            bit = 1 << (col * 7 + row)
            if c == "x":
                a |= bit
            elif c == "o":
                b |= bit
        first.append(a)
        second.append(b)
        y.append({"win": 1, "draw": 0, "loss": -1}[r[42]])
    return np.array(first, dtype=np.int64), np.array(second, dtype=np.int64), np.array(y, dtype=float)


def feature_matrix(first: np.ndarray, second: np.ndarray) -> np.ndarray:
    return np.array([features(int(a), int(b)) for a, b in zip(first, second)])


def selfplay_first_player() -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    d = np.load(DATA)
    me, opp, y = d["me"], d["opp"], d["y"].astype(float)
    mover_is_first = np.array([(int(a) | int(b)).bit_count() % 2 == 0 for a, b in zip(me, opp)])
    return np.where(mover_is_first, me, opp), np.where(mover_is_first, opp, me), np.where(mover_is_first, y, -y)


def sign_accuracy(pred: np.ndarray, y: np.ndarray) -> float:
    decided = y != 0
    return float((np.sign(pred[decided]) == y[decided]).mean())


def fit(uci_weight: float) -> None:
    """Fit the learned weights. The hand-written evaluation is not replaced: BLEND of the learned value is added to it."""
    from sklearn.model_selection import train_test_split

    ua, ub, uy = uci_positions()
    Xu = feature_matrix(ua, ub)
    tr, te = train_test_split(np.arange(len(uy)), test_size=0.2, stratify=uy, random_state=42)  # same split as the ML report
    sa, sb, sy = selfplay_first_player()
    Xs = feature_matrix(sa, sb)
    hand = np.array([evaluate(int(a), int(b)) for a, b in zip(ua[te], ub[te])], dtype=float)
    decided = uy[te] != 0

    X = np.vstack([Xu[tr], Xs])
    y = np.concatenate([uy[tr], sy])
    sw = np.concatenate([np.full(len(tr), uci_weight), np.ones(len(sy))])
    w, b = ridge(X, y, alpha=5.0, sample_weight=sw)
    pred = Xu[te] @ w + b
    metrics = {
        "uci_test_positions": int(len(te)),
        "uci_test_sign_accuracy": round(sign_accuracy(pred, uy[te]), 4),
        "uci_test_r2": round(float(1 - ((uy[te] - pred) ** 2).sum() / ((uy[te] - uy[te].mean()) ** 2).sum()), 4),
        "hand_written_sign_accuracy": round(sign_accuracy(hand, uy[te]), 4),
        "majority_baseline": round(float(max((uy[te][decided] > 0).mean(), (uy[te][decided] < 0).mean())), 4),
    }
    print(metrics)
    spec = {
        "version": 3, "blend": BLEND, "created": datetime.now(timezone.utc).isoformat(timespec="seconds"), "scale": 100.0, "bias": b,
        "weights": w.tolist(), "feature_names": FEATURE_NAMES, "perspective": "first player",
        "training": {
            "uci_positions": int(len(tr)), "selfplay_positions": int(len(sy)), "selfplay_games": int(len(np.unique(np.load(DATA)["gid"]))),
            "uci_weight": uci_weight, "model": "weighted ridge regression (alpha=5) on 28 features", "selfplay_players": "depth-3 alpha-beta, 2-12% random moves, random 2-6 move openings",
            "target": "outcome for the first player (+1 win, 0 draw, -1 loss)", **metrics,
        },
        "benchmark": [],
        "findings": FINDINGS,
    }
    MODEL_PATH.write_text(json.dumps(spec, separators=(",", ":")))
    record("connect4-eval")


def head_to_head(evaluator, depth: int, games: int, rng: random.Random) -> dict:
    tally = {"new_wins": 0, "draws": 0, "hand_wins": 0}
    for side in (0, 1):  # which colour the agent with the new evaluation plays
        for _ in range(games):
            agents = {side: C4Agent(depth=depth, rng=rng, evaluator=evaluator), 1 - side: C4Agent(depth=depth, rng=rng)}
            state, opening = game.initial_state(), rng.randint(2, 3)  # a few random plies so the games differ
            while not game.is_terminal(state):
                move = rng.choice(game.legal_moves(state)) if state.moves < opening else agents[state.moves % 2].choose_move(game, state)
                state = game.apply(state, move)
            u = game.utility(state, side)
            tally["new_wins" if u > 0 else "hand_wins" if u < 0 else "draws"] += 1
    return {"games": 2 * games, **tally}


def bench(depth: int, games: int, seed: int) -> None:
    spec = json.loads(MODEL_PATH.read_text())
    learned = LearnedEval(spec["weights"], spec["bias"], spec["scale"])
    result = {
        "depth": depth,
        "hybrid": head_to_head(HybridEval(learned, spec["blend"]), depth, games, random.Random(seed)),
        "learned_alone": head_to_head(learned, depth, games, random.Random(seed)),
    }
    print(result)
    spec["benchmark"] = sorted([r for r in spec["benchmark"] if r["depth"] != depth] + [result], key=lambda r: r["depth"])
    MODEL_PATH.write_text(json.dumps(spec, separators=(",", ":")))


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "gen":
        gen(int(sys.argv[2]), int(sys.argv[3]))
    elif cmd == "fit":
        fit(float(sys.argv[2]) if len(sys.argv) > 2 else 5.0)
    else:
        bench(int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]))
