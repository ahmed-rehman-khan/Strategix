"""Learn the chess evaluation's weights from game results ("Texel tuning"), then test them against the hand-set ones.

Run from services/api:
    python -m app.training.chess_tune gen GAMES SEED [WORKERS]   # self-play games -> data/chess_selfplay.npz (appends)
    python -m app.training.chess_tune fit                       # fit the weights, write app/models/chess_eval.json
    python -m app.training.chess_tune bench GAMES DEPTH SEED    # learned vs hand-set weights, head to head

The method: every position from a game is labelled with how that game ended for white (1 win, 0.5 draw, 0 loss).
The evaluation is linear in its weights (see chess_eval.py), so the predicted result is
    P(white wins) = sigmoid(k * eval / 400)
which is logistic regression with the feature counts as inputs. The constant k is first fitted with the hand-set
weights, then the weights are fitted by gradient descent with an L2 pull back towards the hand-set values (so
features that the games rarely show stay sensible). Games are split 80/20 into training and test sets by game, not
by position, because positions from one game are strongly related.
"""
import json
import multiprocessing
import random
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from app.domain.agents.chess_book import LINES
from app.domain.agents.chess_eval import FEATURES, HAND, LABELS, MODEL_PATH, Evaluator, features
from app.domain.agents.chess_search import ChessAgent
from app.domain.games.chess import Position, uci
from app.training.history import record

DATA = Path(__file__).resolve().parents[2] / "data" / "chess_selfplay.npz"
MAX_PLIES = 200
COLUMNS = [f"{f}_mg" for f in FEATURES] + [f"{f}_eg" for f in FEATURES]


def _row(p: Position) -> list[float]:
    count, phase, fixed = features(p)
    return [count[f] * phase / 24 for f in FEATURES] + [count[f] * (24 - phase) / 24 for f in FEATURES] + [fixed]


def selfplay(seed: int) -> tuple[list[list[float]], float]:
    """One varied game between two depth-2 engines with a few random moves. Returns (quiet positions, result for
    white). Positions in check, right after a capture, or in the first 8 plies are skipped: their evaluation is not
    a fair picture of who stands better."""
    rng = random.Random(seed)
    p = Position.start()
    for u in rng.choice(list(LINES.values())).split()[: rng.randint(2, 8)]:
        p.make({uci(m): m for m in p.legal_moves()}[u])
    agents = [ChessAgent(depth=2, epsilon=rng.uniform(0.02, 0.1), jitter=20, rng=rng) for _ in range(2)]
    rows: list[list[float]] = []
    while p.outcome() is None and len(p._undo) < MAX_PLIES:
        last = p._undo[-1] if p._undo else None
        if len(p._undo) >= 8 and not p.in_check() and not (last and last[1]):
            rows.append(_row(p))
        p.make(agents[p.turn].best(p))
    out = p.outcome()
    result = 0.5 if out is None or out[1] is None else 1.0 if out[1] == 0 else 0.0
    return rows, result


def gen(n: int, seed: int, workers: int) -> None:
    t0 = time.time()
    with multiprocessing.Pool(workers) as pool:
        games = pool.map(selfplay, [seed * 100_000 + i for i in range(n)])
    X, y, gid = [], [], []
    old = np.load(DATA) if DATA.exists() else None
    start = int(old["gid"].max()) + 1 if old is not None else 0
    for i, (rows, result) in enumerate(games):
        X.extend(rows)
        y.extend([result] * len(rows))
        gid.extend([start + i] * len(rows))
    X, y, gid = np.array(X, dtype=np.float32), np.array(y, dtype=np.float32), np.array(gid, dtype=np.int32)
    if old is not None:
        X, y, gid = np.vstack([old["X"], X]), np.concatenate([old["y"], y]), np.concatenate([old["gid"], gid])
    DATA.parent.mkdir(exist_ok=True)
    np.savez_compressed(DATA, X=X, y=y, gid=gid)
    results = [r for _, r in games]
    print(f"{n} games in {time.time() - t0:.0f} s: white {results.count(1.0)}, draws {results.count(0.5)}, black {results.count(0.0)}; "
          f"{len(y)} positions in total")


def _hand_vector() -> np.ndarray:
    return np.array([HAND[f][0] for f in FEATURES] + [HAND[f][1] for f in FEATURES], dtype=np.float64)


def _sigmoid(z: np.ndarray) -> np.ndarray:
    return 1 / (1 + np.exp(-np.clip(z, -40, 40)))


def _mse(w: np.ndarray, X: np.ndarray, fixed: np.ndarray, y: np.ndarray, k: float) -> float:
    return float(((_sigmoid(k * (X @ w + fixed) / 400) - y) ** 2).mean())


STEPS = 2000


def fit() -> None:
    d = np.load(DATA)
    X_all, y, gid = d["X"].astype(np.float64), d["y"].astype(np.float64), d["gid"]
    X, fixed = X_all[:, :-1], X_all[:, -1]
    games = np.unique(gid)
    rng = np.random.default_rng(42)
    test_games = set(rng.choice(games, size=max(1, len(games) // 5), replace=False).tolist())
    test = np.array([g in test_games for g in gid])
    tr, te = ~test, test
    hand = _hand_vector()

    # 1. the scale k that makes the hand-set evaluation the best predictor of results
    ks = np.linspace(0.2, 3.0, 57)
    k = float(ks[np.argmin([_mse(hand, X[tr], fixed[tr], y[tr], kk) for kk in ks])])

    # 2. the weights: Adam on the squared error of the predicted result, with an L2 pull towards the hand weights
    #    (the weights are in centipawns, so a step of about 1 is a sensible size; Adam scales each weight's step itself)
    w, lam, lr, b1, b2 = hand.copy(), 1e-7, 1.0, 0.9, 0.999
    m, v = np.zeros_like(w), np.zeros_like(w)
    Xt, ft, yt = X[tr], fixed[tr], y[tr]
    history = []
    for step in range(1, STEPS + 1):
        s = _sigmoid(k * (Xt @ w + ft) / 400)
        grad = (2 * (s - yt) * s * (1 - s) * k / 400) @ Xt / len(yt) + 2 * lam * (w - hand)
        m, v = b1 * m + (1 - b1) * grad, b2 * v + (1 - b2) * grad ** 2
        w -= lr * (m / (1 - b1 ** step)) / (np.sqrt(v / (1 - b2 ** step)) + 1e-12)
        if step == 1 or step % 250 == 0:
            history.append(round(_mse(w, Xt, ft, yt, k), 6))
    metrics = {
        "train_positions": int(tr.sum()), "test_positions": int(te.sum()), "games": int(len(games)), "k": round(k, 3),
        "hand_test_mse": round(_mse(hand, X[te], fixed[te], y[te], k), 6), "learned_test_mse": round(_mse(w, X[te], fixed[te], y[te], k), 6),
        "baseline_test_mse": round(float(((y[te].mean() - y[te]) ** 2).mean()), 6), "loss_curve": history,
    }
    decisive = y[te] != 0.5
    for name, vec in (("hand", hand), ("learned", w)):
        pred = X[te] @ vec + fixed[te]
        metrics[f"{name}_sign_accuracy"] = round(float(((pred[decisive] > 0) == (y[te][decisive] == 1)).mean()), 4)
    print(json.dumps(metrics, indent=1))
    n = len(FEATURES)
    weights = {f: [round(float(w[i]), 1), round(float(w[n + i]), 1)] for i, f in enumerate(FEATURES)}
    spec = {
        "version": 1, "created": datetime.now(timezone.utc).isoformat(timespec="seconds"), "use": False,
        "weights": weights, "hand": {f: list(v) for f, v in HAND.items()}, "labels": LABELS,
        "training": {"method": "Texel tuning: logistic model of game results, fitted by Adam with an L2 pull towards the hand weights",
                     "selfplay": "depth-2 engines, 2-10% random moves, book openings", **metrics},
        "benchmark": [],
    }
    MODEL_PATH.write_text(json.dumps(spec, indent=1), encoding="utf-8")
    record("chess-eval")


def _bench_game(args: tuple[int, int, int]) -> float:
    """One game, learned weights vs hand weights; returns the learned side's score (1, 0.5, 0)."""
    seed, depth, learned_side = args
    spec = json.loads(MODEL_PATH.read_text(encoding="utf-8"))
    learned = Evaluator({f: (v[0], v[1]) for f, v in spec["weights"].items()}, "learned")
    hand = Evaluator(dict(HAND), "hand")
    rng = random.Random(seed)
    p = Position.start()
    for u in rng.choice(list(LINES.values())).split()[: rng.randint(2, 8)]:
        p.make({uci(m): m for m in p.legal_moves()}[u])
    while p.outcome() is None and len(p._undo) < MAX_PLIES:
        ev = learned if p.turn == learned_side else hand
        p.make(ChessAgent(depth=depth, evaluator=ev, jitter=10, rng=rng).best(p))
    out = p.outcome()
    if out is None or out[1] is None:
        return 0.5
    return 1.0 if out[1] == learned_side else 0.0


def bench(games: int, depth: int, seed: int, workers: int = 4) -> None:
    jobs = [(seed * 1000 + i, depth, i % 2) for i in range(games)]
    with multiprocessing.Pool(workers) as pool:
        scores = pool.map(_bench_game, jobs)
    wins, draws, losses = scores.count(1.0), scores.count(0.5), scores.count(0.0)
    score = sum(scores) / len(scores)
    result = {"depth": depth, "games": games, "learned_wins": wins, "draws": draws, "hand_wins": losses, "learned_score": round(score, 3)}
    print(result)
    spec = json.loads(MODEL_PATH.read_text(encoding="utf-8"))
    spec["benchmark"] = [r for r in spec["benchmark"] if r["depth"] != depth] + [result]
    # Ship the learned weights only if they did at least as well as the hand-set ones in every benchmark.
    spec["use"] = all(r["learned_score"] >= 0.5 for r in spec["benchmark"])
    MODEL_PATH.write_text(json.dumps(spec, indent=1), encoding="utf-8")
    record("chess-eval")


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "gen":
        gen(int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]) if len(sys.argv) > 4 else 4)
    elif cmd == "fit":
        fit()
    else:
        bench(int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]))
